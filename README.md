# P&ID Reviewer

Screens P&ID PDFs for common design gaps and drawing inconsistencies. It runs on your own computer.

- Relief on vessels and tanks
- Control loop completeness
- Valve fail positions
- Isolation for maintenance
- Consistency with a line list and PFD (both optional)

## Install

**Windows:** download `PIDReviewer.exe` from [Releases](https://github.com/anuptiwari2001/pid-reviewer/releases) and double-click it. It opens in your browser. The file is not code-signed, so Windows may ask you to confirm.

**Python 3.10+:**

```bash
pip install pid-reviewer
pid-reviewer
```

Without the browser:

```bash
pid-reviewer check ./pids --line-list lines.xlsx --pfd pfd.pdf --out ./review
```

## Limits

A screening aid, not an engineering approval. It needs vector PDFs with selectable text, does not trace piping end to end, and does not check sizing or set pressures. It was developed against one drafting style, so verify its results on yours.

## Your files

Uploads and reports are stored in `%LOCALAPPDATA%\PIDReviewer` on Windows, or `~/.local/share/PIDReviewer` elsewhere. Delete that folder to remove them. Reading notes with [Ollama](https://ollama.com) is optional and off by default.

## Licence

AGPL-3.0-or-later. Uses PyMuPDF (AGPL or commercial licence from Artifex).
