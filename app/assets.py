"""Kho tài sản: nhập file, băm SHA256, lưu bản gốc bất biến, chống trùng."""
import hashlib
import mimetypes
import shutil
from pathlib import Path

from .storage import now

IMG = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
VID = {".mp4", ".mov", ".webm", ".mkv", ".avi"}
AUD = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"}


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def kind_of(path) -> str:
    ext = Path(path).suffix.lower()
    return "image" if ext in IMG else "video" if ext in VID else "audio" if ext in AUD else "other"


def import_asset(db, home, src, tags="", rights_status="unknown", holder=None):
    """Trả về (asset_id, is_new). Không bao giờ sửa file nguồn."""
    src = Path(src)
    if not src.is_file():
        raise FileNotFoundError(f"Không thấy file: {src}")
    digest = sha256_file(src)
    row = db.one("SELECT id FROM assets WHERE sha256=?", (digest,))
    if row:
        return row["id"], False
    dest = Path(home) / "assets" / "original" / digest[:2] / (digest + src.suffix.lower())
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    shutil.copy2(src, tmp)
    if sha256_file(tmp) != digest:
        tmp.unlink(missing_ok=True)
        raise IOError("Sao chép lỗi: hash không khớp")
    tmp.replace(dest)
    dest.chmod(0o444)
    rid = db.x("INSERT INTO rights(holder, category, status) VALUES(?,?,?)",
               (holder, "owned" if rights_status == "owned" else "unknown", rights_status))
    aid = db.x("INSERT INTO assets(sha256, stored_path, original_name, mime, kind, tags, rights_id, created_at)"
               " VALUES(?,?,?,?,?,?,?,?)",
               (digest, str(dest), src.name, mimetypes.guess_type(src.name)[0], kind_of(src), tags, rid, now()))
    return aid, True


def asset_path(db, asset_id) -> Path:
    row = db.one("SELECT stored_path FROM assets WHERE id=?", (asset_id,))
    if not row:
        raise KeyError(f"Không có tài sản {asset_id}")
    return Path(row["stored_path"])


def rights_status(db, asset_id) -> str:
    row = db.one("SELECT r.status FROM assets a LEFT JOIN rights r ON r.id=a.rights_id WHERE a.id=?", (asset_id,))
    return (row["status"] if row and row["status"] else "unknown")
