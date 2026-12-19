"""Thư mục dữ liệu runtime (ngoài repo). Mọi thư mục con được tạo/kiểm qua safe_dir: không đi xuyên liên kết."""
import os
from pathlib import Path

from .safepath import base_of, safe_dir

SUBDIRS = ("db", "assets/original", "assets/derived", "projects", "exports", "logs", "cache", "backups")


def data_home() -> Path:
    env = os.environ.get("AIVSP_HOME")
    if env:
        base = Path(env)
    elif os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local")) / "AIVideoStudioPro"
    else:
        base = Path.home() / ".aivideostudiopro"
    base = base_of(base)
    for sub in SUBDIRS:
        safe_dir(base, sub)  # thư mục con là liên kết -> UnsafePath, không tạo gì ngoài gốc dữ liệu
    return base
