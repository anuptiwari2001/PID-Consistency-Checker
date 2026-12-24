from __future__ import annotations

import re
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import List

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel
from starlette.middleware.trustedhost import TrustedHostMiddleware

from . import __version__, config, llm_notes
from .pipeline import analyze
from .report import write_html, write_json, write_xlsx

app = FastAPI(title="P&ID Reviewer", version=__version__)
# refuse requests addressed to any other host name, so a web page cannot reach the app by DNS rebinding
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost"])

JOBS: dict[str, dict] = {}
POOL = ThreadPoolExecutor(max_workers=1)  # one batch at a time: protects the 4 GB GPU
LOCK = threading.Lock()


def _run(job_id: str, paths: list[Path], use_llm: bool, review: bool = True,
         line_list: Path | None = None, pfd_paths: list[Path] | None = None):
    job = JOBS[job_id]
    job["status"] = "running"

    def progress(done, total, msg):
        job.update(done=done, total=total, message=msg)

    try:
        result = analyze(paths, use_llm=use_llm, progress=progress, review=review,
                         line_list=line_list, pfd_paths=pfd_paths)
        out = config.DATA_DIR / "jobs" / job_id
        out.mkdir(parents=True, exist_ok=True)
        write_json(result, out / "report.json")
        write_xlsx(result, out / "report.xlsx")
        write_html(result, out / "report.html")
        job.update(status="done", done=len(paths), total=len(paths), message="Finished",
                   summary={s: sum(1 for f in result["findings"] if f["severity"] == s)
                            for s in ("High", "Medium", "Low", "Review")},
                   findings=result["findings"], review=result["review"], llm_note=result["llm_note"], errors=result["errors"])
    except Exception as e:
        job.update(status="failed", message=str(e))


def _start(job_id: str, paths: list[Path], *args) -> str:
    JOBS[job_id] = {"id": job_id, "status": "queued", "done": 0, "total": len(paths), "message": "Queued"}
    POOL.submit(_run, job_id, paths, *args)
    return job_id


async def _save(upload: UploadFile, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    dest = folder / re.sub(r"[^\w.\- ]", "_", Path(upload.filename).name)
    with open(dest, "wb") as fh:
        while chunk := await upload.read(1 << 20):
            fh.write(chunk)
    return dest


@app.get("/health")
def health():
    return {"api": "ok", "ollama": llm_notes.status()}


SUPPORTED_EXTS = (".pdf", ".dxf", ".dwg")


@app.post("/api/batches")
async def create_batch(files: List[UploadFile] = File(...), use_llm: bool = Form(True),
                       review: bool = Form(True), line_list: UploadFile | None = File(None),
                       pfd: List[UploadFile] = File(default=[])):
    valid = [f for f in files if f.filename and f.filename.lower().endswith(SUPPORTED_EXTS)]
    if not valid:
        raise HTTPException(400, "Upload at least one .pdf or AutoCAD 2D (.dxf, .dwg) file. DEXPI and Plant 3D files are not supported.")
    pfd = [f for f in pfd if f.filename]
    if any(not f.filename.lower().endswith(".pdf") for f in pfd):
        raise HTTPException(400, "The PFD must be a PDF.")
    if line_list and line_list.filename and not line_list.filename.lower().endswith((".xlsx", ".csv")):
        raise HTTPException(400, "The line list must be .xlsx or .csv.")
    job_id = uuid.uuid4().hex[:10]
    job_dir = config.DATA_DIR / "jobs" / job_id
    paths = [await _save(f, job_dir / "input") for f in valid]
    # kept apart so a PFD with the same file name cannot overwrite a P&ID
    pfd_paths = [await _save(f, job_dir / "pfd") for f in pfd]
    listed = await _save(line_list, job_dir / "line_list") if line_list and line_list.filename else None
    _start(job_id, paths, use_llm, review, listed, pfd_paths)
    return {"job_id": job_id, "files": len(paths)}


class FolderReq(BaseModel):
    folder: str
    use_llm: bool = True
    review: bool = True
    line_list: str | None = None
    pfd: str | None = None


@app.post("/api/batches/from-folder")
def from_folder(req: FolderReq):
    """Point the API at a folder on the machine running it (no upload needed)."""
    folder = Path(req.folder)
    if not folder.is_dir():
        raise HTTPException(400, f"Folder not found: {folder}")
    paths = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in SUPPORTED_EXTS)
    if not paths:
        raise HTTPException(400, "No .pdf or AutoCAD 2D (.dxf, .dwg) files in that folder")
    extras = [Path(x) if x else None for x in (req.line_list, req.pfd)]
    for x in extras:
        if x and not x.is_file():
            raise HTTPException(400, f"File not found: {x}")
    job_id = _start(uuid.uuid4().hex[:10], paths, req.use_llm, req.review, extras[0],
                    [extras[1]] if extras[1] else None)
    return {"job_id": job_id, "files": len(paths)}


@app.get("/api/batches/{job_id}")
def get_batch(job_id: str):
    job = JOBS.get(job_id)
    if not job:
        raise HTTPException(404, "Unknown job")
    return {k: v for k, v in job.items() if k not in ("findings", "review")}


@app.get("/api/batches/{job_id}/findings")
def get_findings(job_id: str, severity: str | None = None):
    job = JOBS.get(job_id)
    if not job or job["status"] != "done":
        raise HTTPException(404, "Job not finished")
    fs = job["findings"]
    if severity:
        fs = [f for f in fs if f["severity"].lower() == severity.lower()]
    return fs


@app.get("/api/batches/{job_id}/review")
def get_review(job_id: str):
    job = JOBS.get(job_id)
    if not job or job["status"] != "done":
        raise HTTPException(404, "Job not finished")
    return job["review"]


@app.get("/api/batches/{job_id}/report.{ext}")
def get_report(job_id: str, ext: str):
    if ext not in ("xlsx", "html", "json"):
        raise HTTPException(404)
    p = config.DATA_DIR / "jobs" / job_id / f"report.{ext}"
    if not p.exists():
        raise HTTPException(404, "Report not ready")
    return FileResponse(p, filename=f"pid_reviewer_{job_id}.{ext}")


PAGE = Path(__file__).parent / "web" / "index.html"


@app.get("/", response_class=HTMLResponse)
def home():
    return PAGE.read_text(encoding="utf-8")
