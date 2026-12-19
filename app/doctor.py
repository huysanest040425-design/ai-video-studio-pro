"""Kiểm tra môi trường máy (G0). Không cài đặt, không đổi cấu hình."""
import json
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from . import ffmpeg as ff
from .paths import data_home
from .textimg import find_font


def _run(cmd):
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=20, encoding="utf-8", errors="replace")
        return p.stdout.strip()
    except Exception:
        return ""


def ram_gb():
    try:
        if os.name == "nt":
            import ctypes

            class M(ctypes.Structure):
                _fields_ = [("l", ctypes.c_ulong), ("m", ctypes.c_ulong), ("t", ctypes.c_ulonglong),
                            ("a", ctypes.c_ulonglong), ("tp", ctypes.c_ulonglong), ("ap", ctypes.c_ulonglong),
                            ("tv", ctypes.c_ulonglong), ("av", ctypes.c_ulonglong), ("e", ctypes.c_ulonglong)]
            m = M()
            m.l = ctypes.sizeof(M)
            ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m))
            return round(m.t / 2**30, 1)
        return round(os.sysconf("SC_PAGE_SIZE") * os.sysconf("SC_PHYS_PAGES") / 2**30, 1)
    except Exception:
        return None


def gpu():
    out = _run(["nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader"])
    if out:
        return out
    if os.name == "nt":
        return _run(["powershell", "-NoProfile", "-Command",
                     "(Get-CimInstance Win32_VideoController | Select-Object -ExpandProperty Name) -join '; '"]) or None
    return None


def check():
    home = data_home()
    r = {"os": f"{platform.system()} {platform.release()} ({platform.version()})", "machine": platform.machine(),
         "cpu": platform.processor() or _run(["uname", "-p"]), "cpu_cores": os.cpu_count(), "ram_gb": ram_gb(),
         "python": sys.version.split()[0], "data_dir": str(home), "gpu": gpu()}
    du = shutil.disk_usage(home)
    r["disk_free_gb"] = round(du.free / 2**30, 1)
    try:
        r["ffmpeg"] = ff.version()
        r["ffprobe"] = ff.ffprobe_bin()
    except ff.FFmpegMissing as e:
        r["ffmpeg"] = None
        r["ffmpeg_hint"] = str(e) + " Gợi ý: winget install Gyan.FFmpeg (anh tự chạy nếu đồng ý)."
    try:
        import PySide6
        r["pyside6"] = PySide6.__version__
    except Exception:
        r["pyside6"] = None
    r["font"] = find_font()
    try:
        d = Path(tempfile.mkdtemp(prefix="thử nghiệm có dấu ", dir=home / "cache"))
        (d / "kiểm tra.txt").write_text("ổn", encoding="utf-8")
        r["unicode_path_ok"] = (d / "kiểm tra.txt").read_text(encoding="utf-8") == "ổn"
        shutil.rmtree(d)
    except Exception as e:
        r["unicode_path_ok"] = False
        r["unicode_path_error"] = str(e)
    tier = "MVP dựng cơ bản (CPU)"
    if r["gpu"] and "NVIDIA" in str(r["gpu"]).upper():
        tier = "Có GPU NVIDIA: thử được mô hình AI cục bộ (cần đo VRAM thực tế)"
    r["recommendation"] = tier
    problems = []
    if not r["ffmpeg"]:
        problems.append("Thiếu FFmpeg")
    if r["disk_free_gb"] < 20:
        problems.append("Ổ đĩa trống dưới 20 GB")
    if not r["font"]:
        problems.append("Không thấy font hỗ trợ tiếng Việt")
    if not r["unicode_path_ok"]:
        problems.append("Không ghi được đường dẫn có dấu")
    r["problems"] = problems
    r["ready"] = not problems
    return r


if __name__ == "__main__":
    print(json.dumps(check(), ensure_ascii=False, indent=2))
