"""Entry point.
  python run.py                      -> start the API + web page on http://127.0.0.1:8000
  python run.py check <folder>       -> check every PDF / AutoCAD 2D file in a folder, write reports, no server
"""
import argparse
import sys
from pathlib import Path


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd")
    s = sub.add_parser("serve")
    s.add_argument("--host", default="127.0.0.1")
    s.add_argument("--port", type=int, default=8000)
    c = sub.add_parser("check")
    c.add_argument("folder")
    c.add_argument("--no-llm", action="store_true")
    c.add_argument("--out", default="output")
    c.add_argument("--line-list", help="line list (.xlsx or .csv) to compare against")
    c.add_argument("--pfd", nargs="*", default=[], help="PFD PDF(s) to compare against")
    c.add_argument("--no-review", action="store_true", help="skip the design review")
    args = ap.parse_args()

    if args.cmd == "check":
        from app.pipeline import analyze
        from app.report import write_html, write_json, write_xlsx
        folder = Path(args.folder)
        allowed = {".pdf", ".dxf", ".dwg"}
        inputs = sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in allowed)
        if not inputs:
            sys.exit(f"No PDF or AutoCAD 2D (.dxf, .dwg) files in {folder}")
        out = Path(args.out)
        out.mkdir(parents=True, exist_ok=True)
        res = analyze(inputs, use_llm=not args.no_llm, review=not args.no_review,
                      line_list=Path(args.line_list) if args.line_list else None,
                      pfd_paths=[Path(p) for p in args.pfd],
                      progress=lambda d, t, m: print(f"[{d}/{t}] {m}"))
        write_json(res, out / "report.json")
        write_xlsx(res, out / "report.xlsx")
        write_html(res, out / "report.html")
        if res["review"]:
            from collections import Counter
            c = Counter(i["status"] for i in res["review"]["items"])
            print(f"\nDesign review: {c['Finding']} findings, {c['Verify']} to verify, {c['OK']} OK")
        print(f"{len(res['findings'])} consistency findings -> {out.resolve()}")
        return

    import uvicorn
    host = getattr(args, "host", "127.0.0.1")
    port = getattr(args, "port", 8000)
    print(f"Open http://{host}:{port}  (API docs: /docs)")
    uvicorn.run("app.main:app", host=host, port=port)


if __name__ == "__main__":
    main()
