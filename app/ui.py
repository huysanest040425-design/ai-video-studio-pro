"""Giao diện Windows (PySide6). Tác vụ nặng chạy ở luồng nền, tiến độ là tiến độ thật của job."""
import json
import os
import re
import sys
import unicodedata
from pathlib import Path

from PySide6.QtCore import Qt, QThread, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (QApplication, QComboBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QInputDialog, QListWidget, QMainWindow, QMessageBox, QPlainTextEdit, QProgressBar, QPushButton,
                               QStackedWidget, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget, QSpinBox)

from . import APP_NAME, __version__, doctor, jobs
from .assets import import_asset
from .demo import make_demo_assets, demo_manifest
from .paths import data_home
from .storage import DB

STYLE = """
QWidget { background:#14151b; color:#eee8dc; font-size:14px; }
QListWidget { background:#0e0f14; border:none; font-size:15px; }
QListWidget::item { padding:12px 16px; }
QListWidget::item:selected { background:#2a2417; color:#e9c46a; }
QPushButton { background:#262833; border:1px solid #3a3d4a; padding:8px 14px; border-radius:6px; }
QPushButton#primary { background:#e9c46a; color:#1a1206; font-weight:bold; font-size:16px; padding:12px; }
QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QTableWidget { background:#1c1e27; border:1px solid #333645; border-radius:4px; }
QProgressBar { border:1px solid #333645; border-radius:4px; text-align:center; }
QProgressBar::chunk { background:#e9c46a; }
"""


class Worker(QThread):
    progress = Signal(float, str)
    finished_ok = Signal(str)
    failed = Signal(str)

    def __init__(self, db_path, home, jid):
        super().__init__()
        self.db_path, self.home, self.jid, self._cancel = db_path, home, jid, False

    def cancel(self):
        self._cancel = True

    def run(self):
        db = DB(self.db_path)  # kết nối riêng cho luồng nền
        try:
            out = jobs.run_job(db, self.home, self.jid, lambda p, m: self.progress.emit(p, m), lambda: self._cancel)
            self.finished_ok.emit(out)
        except jobs.NotClaimed:
            row = db.one("SELECT status, output_dir FROM jobs WHERE id=?", (self.jid,))
            if row["status"] in ("waiting_review", "succeeded"):
                self.finished_ok.emit(row["output_dir"])
            else:
                self.failed.emit(f"Việc này đang ở trạng thái {row['status']}")
        except jobs.Cancelled:
            self.failed.emit("Đã hủy theo yêu cầu.")
        except Exception as e:
            self.failed.emit(str(e)[:500])
        finally:
            db.close()


class Main(QMainWindow):
    def __init__(self):
        super().__init__()
        self.home = data_home()
        self.db_path = self.home / "db" / "studio.sqlite3"
        self.db = DB(self.db_path)
        n = jobs.recover_stale(self.db)
        self.setWindowTitle(f"{APP_NAME} {__version__}")
        self.resize(1200, 760)
        root = QWidget()
        lay = QHBoxLayout(root)
        lay.setContentsMargins(0, 0, 0, 0)
        self.nav = QListWidget()
        self.nav.setFixedWidth(210)
        for t in ("Tổng quan", "Studio", "Kho tài sản", "Hàng đợi", "Cài đặt & kiểm tra máy"):
            self.nav.addItem(t)
        self.pages = QStackedWidget()
        self.pages.addWidget(self._overview(n))
        self.pages.addWidget(self._studio())
        self.pages.addWidget(self._assets())
        self.pages.addWidget(self._queue())
        self.pages.addWidget(self._doctor())
        self.nav.currentRowChanged.connect(self._go)
        lay.addWidget(self.nav)
        lay.addWidget(self.pages, 1)
        self.setCentralWidget(root)
        self.nav.setCurrentRow(0)
        self.worker = None

    def _go(self, i):
        self.pages.setCurrentIndex(i)
        if i == 0:
            self._refresh_overview()
        if i == 2:
            self._refresh_assets()
        if i == 3:
            self._refresh_queue()

    # --- Tổng quan
    def _overview(self, recovered):
        w = QWidget()
        v = QVBoxLayout(w)
        title = QLabel(f"{APP_NAME}")
        title.setFont(QFont("Segoe UI", 22, QFont.Bold))
        title.setStyleSheet("color:#e9c46a")
        v.addWidget(title)
        v.addWidget(QLabel("Bản lõi G1: dựng video offline, không cần API, không tốn phí."))
        if recovered:
            v.addWidget(QLabel(f"Đã khôi phục {recovered} việc bị dừng giữa chừng; vào Hàng đợi để chạy tiếp."))
        self.ov_stats = QLabel()
        v.addWidget(self.ov_stats)
        b = QPushButton("Tạo video mẫu 15 giây (DEMO)")
        b.clicked.connect(self._run_demo)
        v.addWidget(b)
        v.addStretch(1)
        return w

    def _refresh_overview(self):
        c = {r["status"]: r["n"] for r in self.db.q("SELECT status, COUNT(*) n FROM jobs GROUP BY status")}
        a = self.db.one("SELECT COUNT(*) n FROM assets")["n"]
        self.ov_stats.setText(f"Tài sản: {a} · Chờ duyệt: {c.get('waiting_review', 0)} · Đã duyệt: {c.get('succeeded', 0)}"
                              f" · Lỗi: {c.get('failed', 0)} · Đang chờ chạy: {c.get('pending', 0)}")

    def _run_demo(self):
        ids = make_demo_assets(self.db, self.home)
        jid, _ = jobs.enqueue(self.db, self.home, demo_manifest(ids))
        self.nav.setCurrentRow(1)
        self._start(jid)

    # --- Studio
    def _studio(self):
        w = QWidget()
        v = QVBoxLayout(w)
        f = QFormLayout()
        self.st_title = QLineEdit("Video mới")
        self.st_aspect = QComboBox()
        self.st_aspect.addItems(["9:16", "16:9", "4:5", "1:1"])
        self.st_sec = QSpinBox()
        self.st_sec.setRange(1, 30)
        self.st_sec.setValue(4)
        self.st_lines = QPlainTextEdit()
        self.st_lines.setPlaceholderText("Mỗi dòng là một cảnh (phụ đề của cảnh đó)")
        self.st_imgs = []
        pick = QPushButton("Chọn ảnh/video cho các cảnh…")
        pick.clicked.connect(self._pick)
        self.st_imgs_lbl = QLabel("Chưa chọn: dùng nền màu")
        self.st_music = None
        pm = QPushButton("Chọn nhạc nền (có quyền sử dụng)…")
        pm.clicked.connect(self._pick_music)
        self.st_tags = QLineEdit("YenSaoKhanhHoa")
        f.addRow("Tiêu đề", self.st_title)
        f.addRow("Tỷ lệ khung hình", self.st_aspect)
        f.addRow("Giây mỗi cảnh", self.st_sec)
        f.addRow("Kịch bản", self.st_lines)
        f.addRow(pick, self.st_imgs_lbl)
        f.addRow(pm, QLabel(""))
        f.addRow("Hashtag (cách nhau dấu phẩy)", self.st_tags)
        v.addLayout(f)
        self.go = QPushButton("BẮT ĐẦU SẢN XUẤT")
        self.go.setObjectName("primary")
        self.go.clicked.connect(self._produce)
        self.cancel_btn = QPushButton("Hủy")
        self.cancel_btn.setEnabled(False)
        self.cancel_btn.clicked.connect(lambda: self.worker and self.worker.cancel())
        h = QHBoxLayout()
        h.addWidget(self.go, 1)
        h.addWidget(self.cancel_btn)
        v.addLayout(h)
        self.bar = QProgressBar()
        self.msg = QLabel("")
        v.addWidget(self.bar)
        v.addWidget(self.msg)
        return w

    def _pick(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Chọn ảnh/video", "", "Ảnh/Video (*.png *.jpg *.jpeg *.webp *.mp4 *.mov)")
        self.st_imgs = files
        self.st_imgs_lbl.setText(f"{len(files)} tệp" if files else "Chưa chọn: dùng nền màu")

    def _pick_music(self):
        f, _ = QFileDialog.getOpenFileName(self, "Chọn nhạc nền", "", "Âm thanh (*.mp3 *.wav *.m4a)")
        self.st_music = f or None

    def closeEvent(self, ev):
        """Đóng an toàn: hủy việc đang dựng, chờ luồng nền dừng (tối đa 10 s)."""
        if self.worker and self.worker.isRunning():
            if QMessageBox.question(self, APP_NAME, "Đang dựng video. Hủy và thoát?") != QMessageBox.Yes:
                ev.ignore()
                return
            self.worker.cancel()
            if not self.worker.wait(10000):
                QMessageBox.warning(self, APP_NAME, "Việc dựng chưa dừng hẳn; thử đóng lại sau vài giây.")
                ev.ignore()
                return
        self.db.close()
        ev.accept()

    def _produce(self):
        lines = [l.strip() for l in self.st_lines.toPlainText().splitlines() if l.strip()]
        if not lines:
            QMessageBox.warning(self, APP_NAME, "Anh nhập ít nhất một dòng kịch bản.")
            return
        try:
            ids = [import_asset(self.db, self.home, p)[0] for p in self.st_imgs]
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, f"Không nhập được tệp: {e}")
            return
        scenes = []
        for i, line in enumerate(lines):
            s = {"id": f"s{i + 1}", "duration_ms": self.st_sec.value() * 1000, "caption": line,
                 "motion": ["zoom_in", "pan_right", "zoom_out", "pan_left"][i % 4]}
            if ids:
                s["visual_asset_id"] = ids[i % len(ids)]
            scenes.append(s)
        slug = re.sub(r"[^a-z0-9]+", "-", unicodedata.normalize("NFKD", self.st_title.text().replace("đ", "d").replace("Đ", "D"))
                      .encode("ascii", "ignore").decode().lower()).strip("-")[:40] or "video"
        m = {"schema": 1, "project_id": slug, "title": self.st_title.text(),
             "format": {"aspect": self.st_aspect.currentText(), "fps": 30}, "scenes": scenes, "budget_vnd": 0,
             "hashtags": [t.strip() for t in self.st_tags.text().split(",") if t.strip()]}
        if self.st_music:
            m["music_asset_id"] = import_asset(self.db, self.home, self.st_music)[0]
        try:
            jid, _ = jobs.enqueue(self.db, self.home, m)
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, str(e))
            return
        self._start(jid)

    def _start(self, jid):
        if self.worker and self.worker.isRunning():
            QMessageBox.information(self, APP_NAME, "Đang có video đang dựng.")
            return
        self.go.setEnabled(False)
        self.cancel_btn.setEnabled(True)
        self.bar.setValue(0)
        self.worker = Worker(self.db_path, self.home, jid)
        self.worker.progress.connect(lambda p, m: (self.bar.setValue(int(p * 100)), self.msg.setText(m)))
        self.worker.finished_ok.connect(self._done)
        self.worker.failed.connect(self._fail)
        self.worker.start()

    def _done(self, out):
        self.go.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        rep = json.loads((Path(out) / "qa_report.json").read_text(encoding="utf-8"))
        fails = [c["name"] for c in rep["checks"] if c["status"] != "PASS"]
        self.msg.setText(f"{rep['verdict']}{(' (' + ', '.join(fails) + ')') if fails else ''}. Thư mục: {out}")
        if os.name == "nt":
            os.startfile(out)

    def _fail(self, err):
        self.go.setEnabled(True)
        self.cancel_btn.setEnabled(False)
        self.msg.setText("Lỗi: " + err)

    # --- Kho tài sản
    def _assets(self):
        w = QWidget()
        v = QVBoxLayout(w)
        b = QPushButton("Nhập tệp vào kho…")
        b.clicked.connect(self._import)
        v.addWidget(b)
        self.at = QTableWidget(0, 5)
        self.at.setHorizontalHeaderLabels(["ID", "Tên gốc", "Loại", "Quyền", "SHA256"])
        v.addWidget(self.at)
        return w

    def _import(self):
        files, _ = QFileDialog.getOpenFileNames(self, "Nhập tệp")
        for p in files:
            try:
                import_asset(self.db, self.home, p)
            except Exception as e:
                QMessageBox.warning(self, APP_NAME, f"{Path(p).name}: {e}")
        self._refresh_assets()

    def _refresh_assets(self):
        rows = self.db.q("SELECT a.id, a.original_name, a.kind, r.status, a.sha256 FROM assets a LEFT JOIN rights r ON r.id=a.rights_id ORDER BY a.id DESC")
        self.at.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for j, val in enumerate([r[0], r[1], r[2], r[3], r[4][:16]]):
                self.at.setItem(i, j, QTableWidgetItem(str(val)))

    # --- Hàng đợi
    def _queue(self):
        w = QWidget()
        v = QVBoxLayout(w)
        h = QHBoxLayout()
        for text, fn in (("Làm mới", self._refresh_queue), ("Chạy tiếp việc đang chờ", self._resume), ("Duyệt video đã chọn", self._approve)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            h.addWidget(b)
        v.addLayout(h)
        self.qt = QTableWidget(0, 5)
        self.qt.setHorizontalHeaderLabels(["Job", "Dự án", "Trạng thái", "Tiến độ", "Lỗi / thư mục"])
        v.addWidget(self.qt)
        return w

    def _refresh_queue(self):
        rows = self.db.q("SELECT id, project_id, status, progress, COALESCE(error, output_dir) info FROM jobs ORDER BY id DESC")
        self.qt.setRowCount(len(rows))
        for i, r in enumerate(rows):
            for j, val in enumerate([r[0], r[1], r[2], f"{(r[3] or 0) * 100:.0f}%", r[4]]):
                self.qt.setItem(i, j, QTableWidgetItem(str(val)))

    def _resume(self):
        row = self.db.one("SELECT id FROM jobs WHERE status='pending' ORDER BY id LIMIT 1")
        if row:
            self.nav.setCurrentRow(1)
            self._start(row["id"])

    def _approve(self):
        r = self.qt.currentRow()
        if r < 0:
            return
        jid = int(self.qt.item(r, 0).text())
        name, ok = QInputDialog.getText(self, "Duyệt nội bộ", f"Duyệt kỹ thuật video job {jid}.\nNhập tên người duyệt:")
        if not ok or not name.strip():
            return
        if QMessageBox.question(self, APP_NAME, f"Xác nhận {name} duyệt kỹ thuật job {jid}?\n"
                                "Duyệt thương mại (đăng/bán) làm riêng sau khi đủ quyền sử dụng.") != QMessageBox.Yes:
            return
        try:
            jobs.approve(self.db, jid, name, "technical", confirm=True)
        except Exception as e:
            QMessageBox.warning(self, APP_NAME, str(e))
        self._refresh_queue()

    # --- Doctor
    def _doctor(self):
        w = QWidget()
        v = QVBoxLayout(w)
        self.doc_txt = QPlainTextEdit()
        self.doc_txt.setReadOnly(True)
        b = QPushButton("Kiểm tra máy")
        b.clicked.connect(lambda: self.doc_txt.setPlainText(json.dumps(doctor.check(), ensure_ascii=False, indent=2)))
        v.addWidget(b)
        v.addWidget(self.doc_txt)
        return w


def main():
    app = QApplication(sys.argv)
    app.setStyleSheet(STYLE)
    w = Main()
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
