"""Thư mục dữ liệu runtime (ngoài repo)."""
import os
from pathlib import Path


def data_home() -> Path:
    env = os.environ.get("AIVSP_HOME")
    if env:
        base = Path(env)
    elif os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "AIVideoStudioPro"
    else:
        base = Path.home() / ".aivideostudiopro"
    for sub in ("db", "assets/original", "assets/derived", "projects", "exports", "logs", "cache", "backups"):
        (base / sub).mkdir(parents=True, exist_ok=True)
    return base
