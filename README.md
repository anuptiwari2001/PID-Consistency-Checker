# P&ID Reviewer

Rule-based P&ID consistency checker and design reviewer. Ingests **AutoCAD 2D (`.dxf`, `.dwg`), or PDFs**, builds a connectivity graph, and flags unconnected nozzles, incomplete lines, orphaned instruments, and project-rule violations. Findings link back to tags, pages, and evidence. Optional local LLM (Llama/Qwen via Ollama) for note extraction. No paid APIs.

> **Supported inputs:** Only **PDF** and **AutoCAD 2D (`.dxf`, `.dwg`)** files are accepted as input. This project does **not** connect to DEXPI and does **not** accept Plant 3D files.

## Design review

Alongside the consistency checks, the reviewer checks the design and marks each item **Finding**, **Verify** or **OK**.

| Check | What it does |
|---|---|
| Relief | Every vessel / tank needs a relief device on its sheet. Presence is **Verify**: the connection is not traced. |
| Control loops | Matches transmitter, controller and control valve by unit and loop number. |
| Fail position | Every actuated valve needs FC / FO / FL beside it. |
| Isolation | Block valves both sides of control valves; CSO / LO on valves near relief devices; pumps, compressors and exchangers are listed for manual check. |
| Line list | Optional `.xlsx` / `.csv`. Compares line numbers, size and spec both ways. |
| PFD | Optional PDF. Compares equipment tags and instrument loops. |

The line list needs one full line number per row (for example `12"-P-241062-DAE`). Columns headed `Size` and `Spec` or `Class` are used if present.

```bash
python run.py check ./pids --line-list lines.xlsx --pfd pfd.pdf --out ./output
```

Limits: the review reads text and linework from vector PDFs. It does not trace piping from end to end, does not check sizing or set pressures, and cannot read DXF / DWG or scanned drawings.

## Requirements

- Python
- Optional: [Ollama](https://ollama.com/) for local LLM-assisted notes

## Setup

```bash
python -m venv .venv
```

Activate the virtual environment, then install dependencies:

```bash
python -m pip install -r requirements.txt
```

## Run

Start the web app and API at <http://127.0.0.1:8000>:

```bash
python run.py
```

Batch-check PDFs in a folder without starting the web server:

```bash
python run.py check ./path/to/pdfs --out ./output
```

Add `--no-llm` to disable LLM assistance for a batch run. To enable local LLM-assisted notes, install and start Ollama, then run `ollama pull qwen2.5:3b`. Set `OLLAMA_MODEL` to use a different model.

## Tests

```bash
python -m pip install pytest
python -m pytest
```

## Configuration and data

- Edit `rules.yaml` to configure project rules.
- `samples/` contains example inputs used by the tests.
- Uploaded drawings and generated job reports are stored under `data/`; generated reports may contain sensitive project information. This folder is excluded from Git.

Before publishing, verify that every sample file and any other tracked content is appropriate to share publicly.

## License

Copyright (c) 2026 Anupam Tiwari. All rights reserved to the copyright notice below.

This project is licensed under the [MIT License](LICENSE). Any redistribution, modification, or commercial use of this software must retain the original copyright notice and permission notice included in the `LICENSE` file.

> **Disclaimer:** This software is provided "as is", without warranty of any kind. Always verify P&ID findings with a qualified engineer before making design or operational decisions.

