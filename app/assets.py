"""Kho tài sản: nhập file, kiểm tra đúng là media, băm SHA256, lưu bản gốc, chống trùng, kiểm tra toàn vẹn."""
import hashlib
import mimetypes
import shutil
import stat
from pathlib import Path

from . import ffmpeg as ff
from .storage import now, RIGHTS

IMG = {".png", ".jpg", ".jpeg", ".webp", ".bmp"}
VID = {".mp4", ".mov", ".webm", ".mkv", ".avi"}
AUD = {".wav", ".mp3", ".m4a", ".aac", ".flac", ".ogg"}
OK_COMMERCIAL = {"owned", "licensed"}
MAX_BYTES = 4 * 1024**3


class AssetError(ValueError):
    pass


def sha256_file(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def kind_of(path) -> str:
    ext = Path(path).suffix.lower()
    return "image" if ext in IMG else "video" if ext in VID else "audio" if ext in AUD else "other"


def sniff(path):
    """Nhận dạng định dạng bằng chữ ký đầu tệp, trước khi giao cho FFmpeg/Pillow."""
    with open(path, "rb") as f:
        b = f.read(64)
    if b[4:8] == b"ftyp":
        return "video_or_audio"
    if b[:4] == b"\x1a\x45\xdf\xa3":
        return "video_or_audio"  # Matroska/WebM
    if b[:4] == b"RIFF" and b[8:12] in (b"AVI ", b"WAVE"):
        return "video_or_audio"
    if b[:3] == b"ID3" or (len(b) > 1 and b[0] == 0xFF and (b[1] & 0xE0) == 0xE0):
        return "audio"  # MP3/AAC ADTS
    if b[:4] in (b"fLaC", b"OggS"):
        return "audio"
    if b[:8] == b"\x89PNG\r\n\x1a\n" or b[:3] == b"\xff\xd8\xff" or b[:2] == b"BM" or (b[:4] == b"RIFF" and b[8:12] == b"WEBP"):
        return "image"
    return None


def _inspect(path, kind):
    """Xác minh file đúng loại và đọc kích thước/thời lượng. Không tin phần mở rộng."""
    if kind == "image":
        if sniff(path) != "image":
            raise AssetError(f"{Path(path).name}: nội dung không phải ảnh PNG/JPEG/WebP/BMP")
        from PIL import Image
        try:
            with Image.open(path) as im:
                im.verify()
            with Image.open(path) as im:
                return im.width, im.height, None
        except Exception as e:
            raise AssetError(f"{Path(path).name} không phải ảnh hợp lệ: {e}")
    if kind in ("video", "audio"):
        sig = sniff(path)
        if sig not in ("video_or_audio", "audio") or (kind == "video" and sig == "audio"):
            raise AssetError(f"{Path(path).name}: nội dung không phải tệp {kind} hợp lệ (chữ ký đầu tệp không khớp)")
        try:
            info = ff.probe(path)
        except ff.FFmpegError as e:
            raise AssetError(str(e))
        fmts = set((info.get("format", {}).get("format_name") or "").split(","))
        if not fmts & ff.ALLOWED_FORMATS[kind]:
            raise AssetError(f"{Path(path).name}: định dạng chứa '{','.join(sorted(fmts))}' không được phép")
        want = "video" if kind == "video" else "audio"
        st = [s for s in info.get("streams", []) if s.get("codec_type") == want]
        if not st:
            raise AssetError(f"{Path(path).name} không có luồng {want}")
        dur = info.get("format", {}).get("duration")
        if not dur or float(dur) <= 0:
            raise AssetError(f"{Path(path).name}: không đọc được thời lượng")
        return st[0].get("width"), st[0].get("height"), int(float(dur) * 1000)
    raise AssetError(f"Định dạng không hỗ trợ: {Path(path).suffix}")


def import_asset(db, home, src, tags="", rights_status="unknown", holder=None, evidence=None):
    """Trả về (asset_id, is_new). Không bao giờ sửa file nguồn."""
    if rights_status not in RIGHTS:
        raise AssetError(f"Trạng thái quyền không hợp lệ: {rights_status}")
    if rights_status in OK_COMMERCIAL and not (holder and evidence):
        raise AssetError("Quyền thương mại cần ghi chủ sở hữu và chứng từ")
    src = Path(src)
    if not src.is_file():
        raise FileNotFoundError(f"Không thấy file: {src}")
    if src.stat().st_size > MAX_BYTES or src.stat().st_size == 0:
        raise AssetError(f"{src.name}: dung lượng không hợp lệ (0 hoặc > 4 GB)")
    kind = kind_of(src)
    if kind == "other":
        raise AssetError(f"Định dạng không hỗ trợ: {src.suffix}")
    digest = sha256_file(src)
    row = db.one("SELECT id, stored_path FROM assets WHERE sha256=?", (digest,))
    if row and Path(row["stored_path"]).is_file() and sha256_file(row["stored_path"]) == digest:
        return row["id"], False
    store = (Path(home) / "assets" / "original").resolve()
    dest = store / digest[:2] / (digest + src.suffix.lower())
    dest.parent.mkdir(parents=True, exist_ok=True)
    # sao vào vùng nhập riêng trong kho rồi mới kiểm tra (tệp tham chiếu cạnh tệp nguồn không đi theo)
    staging = store / ".nhap"
    staging.mkdir(exist_ok=True)
    tmp = staging / (digest + src.suffix.lower())
    if tmp.exists():
        tmp.chmod(stat.S_IWRITE | stat.S_IREAD)
        tmp.unlink()
    shutil.copyfile(src, tmp)
    try:
        if sha256_file(tmp) != digest:
            raise IOError("Sao chép lỗi: hash không khớp")
        w, h, dur = _inspect(tmp, kind)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
    if dest.exists():  # bản lưu cũ hỏng: thay bằng bản vừa kiểm
        dest.chmod(stat.S_IWRITE | stat.S_IREAD)
        dest.unlink()
    tmp.replace(dest)
    dest.chmod(stat.S_IREAD)
    if row:
        db.x("UPDATE assets SET stored_path=? WHERE id=?", (str(dest), row["id"]))
        return row["id"], False
    rid = db.x("INSERT INTO rights(holder, category, status, evidence_path) VALUES(?,?,?,?)",
               (holder, rights_status, rights_status, evidence))
    aid = db.x("INSERT INTO assets(sha256, stored_path, original_name, mime, kind, width, height, duration_ms, tags, rights_id, created_at)"
               " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
               (digest, str(dest), src.name, mimetypes.guess_type(src.name)[0], kind, w, h, dur, tags, rid, now()))
    return aid, True


def set_rights(db, asset_id, status, holder=None, evidence=None):
    if status not in RIGHTS:
        raise AssetError(f"Trạng thái quyền không hợp lệ: {status}")
    if status in OK_COMMERCIAL and not (holder and evidence):
        raise AssetError("Quyền thương mại cần ghi chủ sở hữu và chứng từ")
    rid = db.one("SELECT rights_id FROM assets WHERE id=?", (asset_id,))["rights_id"]
    db.x("UPDATE rights SET status=?, category=?, holder=?, evidence_path=? WHERE id=?", (status, status, holder, evidence, rid))


def asset_path(db, asset_id) -> Path:
    row = db.one("SELECT stored_path FROM assets WHERE id=?", (asset_id,))
    if not row:
        raise KeyError(f"Không có tài sản {asset_id}")
    return Path(row["stored_path"])


def verify_asset(db, asset_id) -> Path:
    """Kiểm tra bản lưu còn nguyên vẹn trước khi dựng/duyệt."""
    row = db.one("SELECT stored_path, sha256 FROM assets WHERE id=?", (asset_id,))
    if not row:
        raise KeyError(f"Không có tài sản {asset_id}")
    p = Path(row["stored_path"])
    from .paths import data_home
    store = (data_home() / "assets" / "original").resolve()
    try:
        p.resolve().relative_to(store)
    except ValueError:
        raise AssetError(f"Tài sản {asset_id} nằm ngoài kho")
    if p.is_symlink() or not p.is_file() or sha256_file(p) != row["sha256"]:
        raise AssetError(f"Tài sản {asset_id} bị mất hoặc bị sửa; nhập lại từ bản gốc")
    return p


def asset_sha(db, asset_id) -> str:
    return db.one("SELECT sha256 FROM assets WHERE id=?", (asset_id,))["sha256"]


def rights_status(db, asset_id) -> str:
    row = db.one("SELECT r.status FROM assets a LEFT JOIN rights r ON r.id=a.rights_id WHERE a.id=?", (asset_id,))
    return (row["status"] if row and row["status"] else "unknown")
