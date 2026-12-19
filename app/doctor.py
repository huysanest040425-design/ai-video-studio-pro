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


def _mini_render(folder):
    """Dựng thử 1 giây trong thư mục có dấu, khoảng trắng và dấu nháy đơn, rồi kiểm tra bằng ffprobe."""
    from .storage import DB
    from . import jobs
    _bk = os.environ.get("AIVSP_HOME")
    os.environ["AIVSP_HOME"] = str(folder / "dữ liệu")
    try:
        h = data_home()
        db = DB(h / "db" / "thu.sqlite3")
        m = {"schema": 1, "project_id": "doctor", "title": "Kiểm tra", "format": {"aspect": "1:1"},
             "scenes": [{"id": "s1", "duration_ms": 1000, "caption": "Thử tiếng Việt: ữ ặ ộ đ"}], "budget_vnd": 0}
        jid, _ = jobs.enqueue(db, h, m)
        out = Path(jobs.run_job(db, h, jid))
        db.close()
        rep = json.loads((out / "qa_report.json").read_text(encoding="utf-8"))
        missing = [f for f in jobs.EXPORT_FILES if not (out / f).is_file()]
        if missing or not rep["technical_pass"]:
            return False, f"thiếu {missing}; QA: {rep['verdict']}"
        info = ff.probe(out / "video.mp4")
        v = [s for s in info["streams"] if s["codec_type"] == "video"][0]
        return True, f"{v['width']}x{v['height']}, đủ 6 tệp, QA đạt"
    finally:
        if _bk is None:
            os.environ.pop("AIVSP_HOME", None)
        else:
            os.environ["AIVSP_HOME"] = _bk


def check():
    home = data_home()
    r = {"run_id": os.environ.get("AIVSP_RUN_ID", ""), "os": f"{platform.system()} {platform.release()} ({platform.version()})", "machine": platform.machine(),
         "cpu": platform.processor() or _run(["uname", "-p"]), "cpu_cores": os.cpu_count(), "ram_gb": ram_gb(),
         "python": sys.version.split()[0], "data_dir": str(home), "gpu": gpu()}
    du = shutil.disk_usage(home)
    r["disk_free_gb"] = round(du.free / 2**30, 1)
    r["python_ok"] = sys.version_info[:2] in ((3, 11), (3, 12), (3, 13)) and sys.maxsize > 2**32
    try:
        r["ffmpeg"] = ff.version()
        r["ffprobe"] = ff.ffprobe_bin()
        r.update(ff.capabilities())
    except ff.FFmpegMissing as e:
        r["ffmpeg"] = None
        r["ffmpeg_hint"] = str(e) + " Gợi ý: winget install Gyan.FFmpeg (anh tự chạy nếu đồng ý)."
    try:
        import PySide6
        r["pyside6"] = PySide6.__version__
    except Exception:
        r["pyside6"] = None
    r["font"] = find_font()
    d = Path(tempfile.mkdtemp(prefix="thử nghiệm O'Brien có dấu ", dir=home / "cache"))
    try:
        (d / "kiểm tra.txt").write_text("ổn", encoding="utf-8")
        r["unicode_path_ok"] = (d / "kiểm tra.txt").read_text(encoding="utf-8") == "ổn"
        r["mini_render_ok"], r["mini_render_detail"] = (_mini_render(d) if r.get("ffmpeg") and r["font"] else (False, "thiếu FFmpeg hoặc font"))
    except Exception as e:
        r["unicode_path_ok"] = r.get("unicode_path_ok", False)
        r["mini_render_ok"] = False
        r["mini_render_detail"] = f"{type(e).__name__}: {e}"[:300]
    finally:
        shutil.rmtree(d, ignore_errors=True)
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
    if not r["python_ok"]:
        problems.append("Cần Python 64-bit bản 3.11, 3.12 hoặc 3.13")
    if not r["pyside6"]:
        problems.append("Thiếu PySide6 (giao diện)")
    if r.get("encoders_missing") or r.get("filters_missing"):
        problems.append(f"FFmpeg thiếu: {r.get('encoders_missing', []) + r.get('filters_missing', [])}")
    if not r.get("mini_render_ok"):
        problems.append("Dựng thử 1 giây thất bại")
    r["problems"] = problems
    r["ready"] = not problems
    return r


if __name__ == "__main__":
    print(json.dumps(check(), ensure_ascii=False, indent=2))
