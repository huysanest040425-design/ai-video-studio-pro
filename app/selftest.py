"""Chạy toàn bộ kiểm thử, ghi log UTF-8 + báo cáo JSON; exit 0 chỉ khi không có bài lỗi hoặc bị bỏ qua."""
import contextlib
import io
import json
import platform
import sys
import time
from pathlib import Path

from .safepath import write_text_replace


class _Count:
    def __init__(self):
        self.c = {"passed": 0, "failed": 0, "skipped": 0, "error": 0}
        self.failed_names = []
        self.passed_ids = set()

    def pytest_runtest_logreport(self, report):
        if report.when == "call" or (report.when == "setup" and report.outcome != "passed"):
            key = {"passed": "passed", "failed": "failed" if report.when == "call" else "error", "skipped": "skipped"}[report.outcome]
            self.c[key] += 1
            if report.outcome != "passed":
                self.failed_names.append(report.nodeid)
            elif report.when == "call":
                self.passed_ids.add(report.nodeid)
        if report.when == "teardown" and report.outcome != "passed":
            self.c["error"] += 1
            self.failed_names.append(report.nodeid + " (teardown)")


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
        code = pytest.main(["-q", "-p", "no:cacheprovider", "--rootdir", str(root), str(root / "tests")], plugins=[cnt])
    write_text_replace(out, "TEST_RUN.txt", buf.getvalue())
    try:
        import PySide6
        qt = PySide6.__version__
    except Exception:
        qt = None
    try:
        ffv = ff.version()
    except Exception as e:
        ffv = f"LỖI: {e}"
    exp_file = root / "tests" / "expected_tests.txt"
    expected = {l.strip() for l in exp_file.read_text(encoding="utf-8").splitlines() if l.strip()} if exp_file.is_file() else set()
    missing = sorted(e for e in expected if e not in cnt.passed_ids)
    ok = (int(code) == 0 and cnt.c["failed"] == 0 and cnt.c["error"] == 0 and cnt.c["skipped"] == 0
          and expected and not missing)
    import os
    rep = {"run_id": os.environ.get("AIVSP_RUN_ID", ""), "app_version": __version__, "result": "ĐẠT" if ok else "CHƯA ĐẠT", "pytest_exit_code": int(code), **cnt.c,
           "expected": len(expected), "missing_expected": missing,
           "not_passed": cnt.failed_names, "seconds": round(time.time() - t0, 1),
           "os": f"{platform.system()} {platform.release()} {platform.version()}", "python": sys.version.split()[0],
           "python_bits": 64 if sys.maxsize > 2**32 else 32, "ffmpeg": ffv, "pyside6": qt}
    write_text_replace(out, "TEST_REPORT.json", json.dumps(rep, ensure_ascii=False, indent=2))
    print(json.dumps(rep, ensure_ascii=False, indent=2))
    return 0 if ok else 1
