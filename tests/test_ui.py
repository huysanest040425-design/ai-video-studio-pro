"""Khởi động giao diện ở chế độ không màn hình, chạy DEMO qua luồng nền tới khi xong."""
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import PySide6  # noqa: F401  (không được skip: thiếu PySide6 là lỗi)


def test_ui_demo_end_to_end(env):
    from PySide6.QtWidgets import QApplication
    from app.ui import Main
    app = QApplication.instance() or QApplication([])
    w = Main()
    w.show()
    for i in range(5):
        w.nav.setCurrentRow(i)
    w._run_demo()
    t0 = time.time()
    while w.worker.isRunning() and time.time() - t0 < 180:
        app.processEvents()
        time.sleep(0.05)
    app.processEvents()
    assert "ĐẠT" in w.msg.text(), w.msg.text()
    assert w.bar.value() == 100
    w.nav.setCurrentRow(3)
    assert w.qt.rowCount() == 1
    w.close()
