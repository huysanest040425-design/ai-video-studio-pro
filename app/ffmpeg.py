"""Gọi FFmpeg/ffprobe bằng danh sách tham số (không qua shell)."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path


class FFmpegMissing(RuntimeError):
    pass


def _find(name: str) -> str:
    exe = name + (".exe" if os.name == "nt" else "")
    # 1) thư mục tools/ffmpeg/bin cạnh ứng dụng, 2) PATH
    here = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    local = here / "tools" / "ffmpeg" / "bin" / exe
    if local.exists():
        return str(local)
    found = shutil.which(name)
    if not found:
        raise FFmpegMissing(f"Không tìm thấy {name}. Cài FFmpeg rồi chạy lại doctor.")
    return found


def ffmpeg_bin() -> str:
    return _find("ffmpeg")


def ffprobe_bin() -> str:
    return _find("ffprobe")


def run(args, log_path=None, timeout=None):
    cmd = [ffmpeg_bin(), "-hide_banner", "-nostdin", "-y", *map(str, args)]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout)
    if log_path:
        Path(log_path).parent.mkdir(parents=True, exist_ok=True)
        with open(log_path, "a", encoding="utf-8") as f:
            f.write("$ " + " ".join(cmd) + "\n" + p.stderr[-8000:] + f"\n[exit {p.returncode}]\n")
    if p.returncode != 0:
        raise RuntimeError(f"FFmpeg lỗi (exit {p.returncode}): {p.stderr[-600:]}")
    return p


def probe(path) -> dict:
    cmd = [ffprobe_bin(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError(f"ffprobe không đọc được {path}: {p.stderr[-300:]}")
    return json.loads(p.stdout)


def version() -> str:
    p = subprocess.run([ffmpeg_bin(), "-version"], capture_output=True, text=True)
    return p.stdout.splitlines()[0] if p.stdout else "?"
