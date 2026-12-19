"""Gọi FFmpeg/ffprobe bằng danh sách tham số (không qua shell), có hủy, timeout và nhịp tim."""
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path


class FFmpegMissing(RuntimeError):
    pass


class FFmpegError(RuntimeError):
    pass


class FFmpegTimeout(TimeoutError):
    pass


class FFmpegCancelled(RuntimeError):
    pass


def _find(name: str) -> str:
    exe = name + (".exe" if os.name == "nt" else "")
    here = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
    local = here / "tools" / "ffmpeg" / "bin" / exe
    if local.is_file():
        return str(local)
    found = shutil.which(name)
    if not found:
        raise FFmpegMissing(f"Không tìm thấy {name}. Cài FFmpeg rồi chạy lại doctor.")
    return found


def ffmpeg_bin() -> str:
    return _find("ffmpeg")


def ffprobe_bin() -> str:
    return _find("ffprobe")


_NOWIN = {"creationflags": 0x08000000} if os.name == "nt" else {}  # không bật cửa sổ console


def run(args, log_path=None, timeout=600, should_cancel=lambda: False, heartbeat=lambda: None, cwd=None):
    """Chạy ffmpeg; kiểm tra hủy mỗi 0,25 s, gọi heartbeat mỗi 10 s, dừng tiến trình khi hủy/timeout."""
    cmd = [ffmpeg_bin(), "-hide_banner", "-nostdin", "-y", *map(str, args)]
    errf = open(os.devnull, "w") if not log_path else None
    log = Path(log_path) if log_path else None
    if log:
        log.parent.mkdir(parents=True, exist_ok=True)
    tmp_err = (log.with_suffix(".stderr.tmp") if log else None)
    with open(tmp_err, "w", encoding="utf-8", errors="replace") if tmp_err else errf as ef:
        p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=ef, stdin=subprocess.DEVNULL, cwd=cwd, **_NOWIN)
        t0 = last_hb = time.monotonic()
        reason = None
        while p.poll() is None:
            time.sleep(0.25)
            now = time.monotonic()
            if should_cancel():
                reason = "cancel"
            elif timeout and now - t0 > timeout:
                reason = "timeout"
            if reason:
                p.kill()
                p.wait(10)
                break
            if now - last_hb >= 10:
                heartbeat()
                last_hb = now
    err = tmp_err.read_text(encoding="utf-8", errors="replace") if tmp_err else ""
    if log:
        with open(log, "a", encoding="utf-8") as f:
            f.write("$ " + " ".join(cmd) + "\n" + err[-8000:] + f"\n[exit {p.returncode}]\n")
        tmp_err.unlink(missing_ok=True)
    if reason == "cancel":
        raise FFmpegCancelled("Đã hủy")
    if reason == "timeout":
        raise FFmpegTimeout(f"FFmpeg quá thời gian {timeout}s")
    if p.returncode != 0:
        raise FFmpegError(f"FFmpeg lỗi (exit {p.returncode}): {err[-600:]}")
    return err


def analyze(args, timeout=600):
    """Chạy ffmpeg chỉ để đo (blackdetect, ebur128...). Trả stderr; lỗi nếu exit khác 0."""
    cmd = [ffmpeg_bin(), "-hide_banner", "-nostdin", *map(str, args)]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, **_NOWIN)
    if p.returncode != 0:
        raise FFmpegError(f"FFmpeg phân tích lỗi (exit {p.returncode}): {p.stderr[-300:]}")
    return p.stderr


def probe(path, timeout=60) -> dict:
    cmd = [ffprobe_bin(), "-v", "error", "-print_format", "json", "-show_format", "-show_streams", str(path)]
    p = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=timeout, **_NOWIN)
    if p.returncode != 0:
        raise FFmpegError(f"ffprobe không đọc được {Path(path).name}: {p.stderr[-300:]}")
    return json.loads(p.stdout)


def version() -> str:
    p = subprocess.run([ffmpeg_bin(), "-version"], capture_output=True, text=True, **_NOWIN)
    return p.stdout.splitlines()[0] if p.stdout else "?"


def capabilities() -> dict:
    enc = subprocess.run([ffmpeg_bin(), "-hide_banner", "-encoders"], capture_output=True, text=True, **_NOWIN).stdout
    flt = subprocess.run([ffmpeg_bin(), "-hide_banner", "-filters"], capture_output=True, text=True, **_NOWIN).stdout
    need_enc = ["libx264", "aac"]
    need_flt = ["overlay", "loudnorm", "ebur128", "blackdetect", "volumedetect", "amix", "scale", "crop", "concat"]
    return {"encoders_missing": [e for e in need_enc if f" {e} " not in enc],
            "filters_missing": [f for f in need_flt if f" {f} " not in flt]}
