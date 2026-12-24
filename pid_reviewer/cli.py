"""pid-reviewer                 open the app in your browser
pid-reviewer check <folder>  review every PDF in a folder and write reports"""
import argparse
import socket
import sys
import threading
import webbrowser
from collections import Counter
from pathlib import Path

from . import __version__


def _free_port(preferred: int) -> int:
    for port in (preferred, 0):
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return s.getsockname()[1]
            except OSError:
                continue
    raise OSError("No free port")


def serve(port: int, open_browser: bool):
    import uvicorn
    from .main import app

    url = f"http://127.0.0.1:{_free_port(port)}"
    print(f"P&ID Reviewer {__version__} is running at {url}\nKeep this window open. Close it to quit.")
    if open_browser:
        threading.Timer(1.5, webbrowser.open, args=(url,)).start()
    uvicorn.run(app, host="127.0.0.1", port=int(url.rsplit(":", 1)[1]), log_level="warning")


def check(args):
    from .pipeline import analyze
    from .report import write_html, write_json, write_xlsx

    folder = Path(args.folder)
    if not folder.is_dir():
        sys.exit(f"Not a folder: {folder}")
    inputs = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() == ".pdf")
    if not inputs:
        sys.exit(f"No PDF files in {folder}")
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    res = analyze(inputs, use_llm=args.llm, line_list=Path(args.line_list) if args.line_list else None,
                  pfd_paths=[Path(p) for p in args.pfd],
                  progress=lambda d, t, m: print(f"[{d}/{t}] {m}"))
    write_json(res, out / "report.json")
    write_xlsx(res, out / "report.xlsx")
    write_html(res, out / "report.html")
    c = Counter(i["status"] for i in res["review"]["items"])
    print(f"\nDesign review: {c['Finding']} findings, {c['Verify']} to verify, {c['OK']} OK")
    print(f"{len(res['findings'])} consistency findings. Reports in {out.resolve()}")


def main(argv=None):
    ap = argparse.ArgumentParser(prog="pid-reviewer", description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--version", action="version", version=__version__)
    ap.add_argument("--port", type=int, default=8000)
    ap.add_argument("--no-browser", action="store_true")
    sub = ap.add_subparsers(dest="cmd")
    c = sub.add_parser("check")
    c.add_argument("folder")
    c.add_argument("--out", default="pid-review")
    c.add_argument("--line-list", help="line list (.xlsx or .csv)")
    c.add_argument("--pfd", nargs="*", default=[], help="PFD PDF(s)")
    c.add_argument("--llm", action="store_true", help="read notes with a local Ollama model")
    args = ap.parse_args(argv)
    if args.cmd == "check":
        check(args)
    else:
        serve(args.port, not args.no_browser)
