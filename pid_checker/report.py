"""Report builders for pid_checker (JSON, Excel, HTML)."""
from __future__ import annotations

import datetime as dt
import html
import json
import os
from collections import Counter

from .model import Document, Finding, SEVERITY_ORDER


def build_report(doc: Document, findings: list[Finding], inv: dict, ex) -> dict:
    """Build the serializable report dict matching findings.json schema."""
    open_counts = Counter(f.severity for f in findings if f.status == "open")
    accepted_count = sum(1 for f in findings if f.status == "accepted")
    ordered_open = {s: open_counts[s] for s in SEVERITY_ORDER if open_counts[s]}
    for s, c in open_counts.items():
        if s not in ordered_open:
            ordered_open[s] = c

    llm_label = f"Ollama ({ex.model})" if getattr(ex, "use_llm", False) else "heuristics only"

    return {
        "generated": dt.datetime.now().isoformat(timespec="seconds"),
        "input": {
            "file": doc.file,
            "format": doc.fmt,
            "version": doc.version,
            "parser": doc.parser,
            "drawing": doc.drawing,
            "warnings": list(doc.warnings),
            "llm": llm_label,
        },
        "inventory": inv,
        "summary": {
            "open": ordered_open,
            "accepted": accepted_count,
            "total": len(findings),
        },
        "findings": [f.to_dict() for f in findings],
    }


def write_json(rep: dict, path: str) -> None:
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(rep, fh, indent=2, default=str)


def write_xlsx(rep: dict, path: str) -> None:
    from openpyxl import Workbook

    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)

    wb = Workbook()
    ws = wb.active
    ws.title = "Findings"
    headers = [
        "Rule ID",
        "Rule Type",
        "Severity",
        "Status",
        "Title",
        "Message",
        "Tags",
        "Object IDs",
        "Certainty",
        "Decision Needed",
        "Hint",
        "Explanation",
        "Accepted Reason",
        "Reviewer",
    ]
    ws.append(headers)
    for f in rep.get("findings", []):
        ws.append([
            f.get("rule_id", ""),
            f.get("rule_type", ""),
            f.get("severity", ""),
            f.get("status", ""),
            f.get("title", ""),
            f.get("message", ""),
            ", ".join(str(x) for x in f.get("tags", [])),
            ", ".join(str(x) for x in f.get("object_ids", [])),
            f.get("certainty", ""),
            f.get("decision_needed", ""),
            f.get("hint", ""),
            f.get("explanation", ""),
            f.get("accepted_reason", ""),
            f.get("reviewer", ""),
        ])

    ws_sum = wb.create_sheet("Summary")
    inp = rep.get("input", {})
    summ = rep.get("summary", {})
    ws_sum.append(["Field", "Value"])
    ws_sum.append(["Generated", rep.get("generated", "")])
    ws_sum.append(["File", inp.get("file", "")])
    ws_sum.append(["Format", inp.get("format", "")])
    ws_sum.append(["Drawing", inp.get("drawing", "")])
    ws_sum.append(["LLM", inp.get("llm", "")])
    ws_sum.append(["Total findings", summ.get("total", 0)])
    ws_sum.append(["Accepted", summ.get("accepted", 0)])
    for sev, cnt in summ.get("open", {}).items():
        ws_sum.append([f"Open ({sev})", cnt])

    wb.save(path)


def write_html(rep: dict, path: str) -> None:
    parent = os.path.dirname(path)
    if parent:
        os.makedirs(parent, exist_ok=True)

    inp = rep.get("input", {})
    summ = rep.get("summary", {})
    open_text = ", ".join(f"{k}: {v}" for k, v in summ.get("open", {}).items()) or "none"

    rows = []
    for f in rep.get("findings", []):
        sev = html.escape(str(f.get("severity", "")))
        tags = html.escape(", ".join(str(x) for x in f.get("tags", [])))
        rows.append(
            "<tr>"
            f"<td>{html.escape(str(f.get('rule_id', '')))}</td>"
            f"<td class='sev-{sev.lower()}'>{sev}</td>"
            f"<td>{html.escape(str(f.get('status', '')))}</td>"
            f"<td>{tags}</td>"
            f"<td>{html.escape(str(f.get('title', '')))}</td>"
            f"<td>{html.escape(str(f.get('message', '')))}</td>"
            f"<td>{html.escape(str(f.get('certainty', '')))}</td>"
            "</tr>"
        )

    doc_html = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>P&amp;ID Consistency Report — {html.escape(str(inp.get('file', '')))}</title>
<style>
  body {{ font-family: Segoe UI, Arial, sans-serif; margin: 24px; color: #1f2937; }}
  table {{ border-collapse: collapse; width: 100%; margin-top: 16px; font-size: 14px; }}
  th, td {{ border: 1px solid #d1d5db; padding: 8px; text-align: left; vertical-align: top; }}
  th {{ background: #f3f4f6; }}
  .meta {{ background: #f9fafb; border: 1px solid #e5e7eb; padding: 12px 16px; border-radius: 6px; }}
  .sev-error {{ color: #b91c1c; font-weight: 600; }}
  .sev-warning {{ color: #b45309; font-weight: 600; }}
  .sev-review {{ color: #1d4ed8; font-weight: 600; }}
</style>
</head>
<body>
<h1>P&amp;ID Consistency Report</h1>
<div class="meta">
  <strong>File:</strong> {html.escape(str(inp.get('file', '')))} &nbsp;|&nbsp;
  <strong>Drawing:</strong> {html.escape(str(inp.get('drawing', '') or '-'))} &nbsp;|&nbsp;
  <strong>Generated:</strong> {html.escape(str(rep.get('generated', '')))} &nbsp;|&nbsp;
  <strong>LLM:</strong> {html.escape(str(inp.get('llm', '')))}<br>
  <strong>Open:</strong> {html.escape(open_text)} &nbsp;|&nbsp;
  <strong>Accepted:</strong> {html.escape(str(summ.get('accepted', 0)))} &nbsp;|&nbsp;
  <strong>Total:</strong> {html.escape(str(summ.get('total', 0)))}
</div>
<table>
  <thead>
    <tr>
      <th>Rule ID</th><th>Severity</th><th>Status</th><th>Tags</th><th>Title</th><th>Message</th><th>Certainty</th>
    </tr>
  </thead>
  <tbody>
    {''.join(rows)}
  </tbody>
</table>
</body>
</html>
"""
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(doc_html)
