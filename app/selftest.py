"""Chạy toàn bộ kiểm thử, ghi log UTF-8 + báo cáo JSON; exit 0 chỉ khi không có bài lỗi hoặc bị bỏ qua."""
import contextlib
import io
import json
import platform
import sys
import time
from pathlib import Path


class _Count:
    def __init__(self):
        self.c = {"passed": 0, "failed": 0, "skipped": 0, "error": 0}
        self.failed_names = []

    def pytest_runtest_logreport(self, report):
        if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
            key = {"passed": "passed", "failed": "failed" if report.when == "call" else "error", "skipped": "skipped"}[report.outcome]
            self.c[key] += 1
            if report.outcome != "passed":
                self.failed_names.append(report.nodeid)


def main(out_dir):
    import pytest
    from . import __version__, ffmpeg as ff
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    root = Path(__file__).resolve().parent.parent
    buf = io.StringIO()
    cnt = _Count()
    t0 = time.time()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(buf):
        code = pytest.main(["-q", "-p", "no:cacheprovider", str(root / "tests")], plugins=[cnt])
    (out / "TEST_RUN.txt").write_text(buf.getvalue(), encoding="utf-8")
    try:
        import PySide6
        qt = PySide6.__version__
    except Exception:
        qt = None
    try:
        ffv = ff.version()
    except Exception as e:
        ffv = f"LỖI: {e}"
    ok = int(code) == 0 and cnt.c["failed"] == 0 and cnt.c["error"] == 0 and cnt.c["skipped"] == 0 and cnt.c["passed"] > 0
    rep = {"app_version": __version__, "result": "ĐẠT" if ok else "CHƯA ĐẠT", "pytest_exit_code": int(code), **cnt.c,
           "not_passed": cnt.failed_names, "seconds": round(time.time() - t0, 1),
           "os": f"{platform.system()} {platform.release()} {platform.version()}", "python": sys.version.split()[0],
           "python_bits": 64 if sys.maxsize > 2**32 else 32, "ffmpeg": ffv, "pyside6": qt}
    (out / "TEST_REPORT.json").write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if ok else 1
