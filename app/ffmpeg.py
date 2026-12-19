"""Gọi FFmpeg/ffprobe bằng danh sách tham số (không qua shell), có hủy, timeout và nhịp tim."""
import json
import os
import shutil
import subprocess
import tempfile
import sys
import time
from pathlib import Path

from .safepath import is_link, open_append, UnsafePath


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


def _kill_tree(p):
    """Dừng tiến trình và mọi tiến trình con. Trên Windows, ffmpeg có thể là tệp shim (vd. cài qua Chocolatey)
    tự chạy ffmpeg thật ở tiến trình con; chỉ kill tiến trình cha sẽ để lại tiến trình con giữ tệp nhật ký."""
    if os.name == "nt":
        try:
            subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], stdout=subprocess.DEVNULL,
                           stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL, timeout=15, **_NOWIN)
        except Exception:
            pass
    if p.poll() is None:
        p.kill()
    try:
        p.wait(10)
    except subprocess.TimeoutExpired:
        pass


def _unlink_retry(path, tries=40):
    """Windows giữ khóa tệp thêm một lúc sau khi tiến trình con thoát: thử xóa lại, không làm hỏng kết quả nếu vẫn kẹt."""
    for _ in range(tries):
        try:
            Path(path).unlink(missing_ok=True)
            return True
        except PermissionError:
            time.sleep(0.25)
    return False


def run(args, log_path=None, timeout=600, should_cancel=lambda: False, heartbeat=lambda: None, cwd=None):
    """Chạy ffmpeg; kiểm tra hủy mỗi 0,25 s, gọi heartbeat mỗi 10 s, dừng tiến trình khi hủy/timeout."""
    cmd = [ffmpeg_bin(), "-hide_banner", "-nostdin", "-y", *map(str, args)]
    log = Path(log_path) if log_path else None
    if log:  # thư mục nhật ký do nơi gọi tạo và kiểm; tệp tạm tên độc quyền, không đi theo liên kết
        if is_link(log.parent) or not log.parent.is_dir():
            raise UnsafePath(f"Thư mục nhật ký không hợp lệ: {log.parent}")
        fd, tmp_name = tempfile.mkstemp(prefix=log.stem + "-", suffix=".stderr.tmp", dir=log.parent)
        tmp_err = Path(tmp_name)
        ef_ctx = os.fdopen(fd, "w", encoding="utf-8", errors="replace")
    else:
        tmp_err = None
        ef_ctx = open(os.devnull, "w")
    with ef_ctx as ef:
        p = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=ef, stdin=subprocess.DEVNULL, cwd=cwd, **_NOWIN)
        t0 = last_hb = time.monotonic()
        reason = None
        try:
            while p.poll() is None:
                time.sleep(0.25)
                now = time.monotonic()
                if should_cancel():
                    reason = "cancel"
                elif timeout and now - t0 > timeout:
                    reason = "timeout"
                if reason:
                    break
                if now - last_hb >= 10:
                    heartbeat()
                    last_hb = now
        finally:
            if p.poll() is None:
                _kill_tree(p)
    err = tmp_err.read_text(encoding="utf-8", errors="replace") if tmp_err else ""
    if log:
        _unlink_retry(tmp_err)
        with open_append(log) as f:
            f.write("$ " + " ".join(cmd) + "\n" + err[-8000:] + f"\n[exit {p.returncode}]\n")
    if reason == "cancel":
        raise FFmpegCancelled("Đã hủy")
    if reason == "timeout":
        raise FFmpegTimeout(f"FFmpeg quá thời gian {timeout}s")
    if p.returncode != 0:
        raise FFmpegError(f"FFmpeg lỗi (exit {p.returncode}): {err[-600:]}")
    return err


SAFE_PROTO = ["-protocol_whitelist", "file"]
# Demuxer được phép đọc tài sản (chặn concat/hls/playlist/tham chiếu ngay từ bước dò)
MEDIA_DEMUXERS = "mov,mp4,m4a,3gp,3g2,mj2,matroska,webm,avi,wav,mp3,flac,ogg,aac"
IMAGE_DEMUXERS = "image2,png_pipe,jpeg_pipe,webp_pipe,bmp_pipe"


def safe_input(path, demuxers=MEDIA_DEMUXERS):
    """Tham số đầu vào an toàn cho một tệp tài sản: chỉ giao thức file + danh sách demuxer."""
    return [*SAFE_PROTO, "-format_whitelist", demuxers, "-i", str(path)]
ALLOWED_FORMATS = {
    "video": {"mov", "mp4", "m4a", "3gp", "3g2", "mj2", "matroska", "webm", "avi"},
    "audio": {"wav", "mp3", "mov", "mp4", "m4a", "3gp", "3g2", "mj2", "flac", "ogg", "aac", "matroska", "webm"},
}


def _capture(cmd, timeout, should_cancel=lambda: False):
    """Chạy lệnh đo/kiểm tra với timeout + hủy; trả (exit, stdout, stderr). Luôn dọn tiến trình."""
    import tempfile
    with tempfile.TemporaryFile() as out, tempfile.TemporaryFile() as err:
        p = subprocess.Popen(cmd, stdout=out, stderr=err, stdin=subprocess.DEVNULL, **_NOWIN)
        t0 = time.monotonic()
        try:
            while p.poll() is None:
                time.sleep(0.1)
                if should_cancel():
                    raise FFmpegCancelled("Đã hủy")
                if time.monotonic() - t0 > timeout:
                    raise FFmpegTimeout(f"{Path(cmd[0]).name} quá thời gian {timeout}s")
        finally:
            if p.poll() is None:
                _kill_tree(p)
        out.seek(0)
        err.seek(0)
        return p.returncode, out.read().decode("utf-8", "replace"), err.read().decode("utf-8", "replace")


def analyze(args, timeout=600, should_cancel=lambda: False):
    """Chạy ffmpeg chỉ để đo (blackdetect, ebur128...). Đầu vào chỉ được là tệp cục bộ. Lỗi nếu exit khác 0."""
    cmd = [ffmpeg_bin(), "-hide_banner", "-nostdin", *SAFE_PROTO, *map(str, args)]
    code, _, err = _capture(cmd, timeout, should_cancel)
    if code != 0:
        raise FFmpegError(f"FFmpeg phân tích lỗi (exit {code}): {err[-300:]}")
    return err


def probe(path, timeout=60, should_cancel=lambda: False, demuxers=MEDIA_DEMUXERS) -> dict:
    cmd = [ffprobe_bin(), "-v", "error", *SAFE_PROTO, "-format_whitelist", demuxers,
           "-print_format", "json", "-show_format", "-show_streams", str(path)]
    code, out, err = _capture(cmd, timeout, should_cancel)
    if code != 0:
        raise FFmpegError(f"ffprobe không đọc được {Path(path).name}: {err[-300:]}")
    return json.loads(out)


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
