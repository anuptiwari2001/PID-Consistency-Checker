import os
import sys
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent


def _user_data() -> Path:
    """A folder the user can write to: the installed program folder often is not."""
    if sys.platform == "win32":
        base = Path(os.getenv("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
    else:
        base = Path(os.getenv("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / "PIDReviewer"


DATA_DIR = Path(os.getenv("PID_DATA_DIR") or _user_data())
RULES_FILE = Path(os.getenv("PID_RULES") or PACKAGE_DIR / "rules.yaml")

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://127.0.0.1:11434")
# Preferred model. If it is not installed, the first installed qwen2.5* model is used.
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
OLLAMA_TIMEOUT = float(os.getenv("OLLAMA_TIMEOUT", "300"))
OLLAMA_NUM_CTX = int(os.getenv("OLLAMA_NUM_CTX", "4096"))  # keep small for 4 GB VRAM
