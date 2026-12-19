"""Kho tài sản: nhập file, kiểm tra đúng là media, băm SHA256, lưu bản gốc, chống trùng, kiểm tra toàn vẹn."""
import hashlib
import mimetypes
import os
import re
import shutil
import stat
import tempfile
from pathlib import Path

from . import ffmpeg as ff
from .storage import now, RIGHTS
from .safepath import base_of, safe_dir, check_file_inside, is_link, UnsafePath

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
    evidence = store_evidence(home, evidence)  # kiểm/lưu chứng từ TRƯỚC khi đụng tới kho tài sản
    src = Path(src)
    if not src.is_file():
        raise FileNotFoundError(f"Không thấy file: {src}")
    if src.stat().st_size > MAX_BYTES or src.stat().st_size == 0:
        raise AssetError(f"{src.name}: dung lượng không hợp lệ (0 hoặc > 4 GB)")
    kind = kind_of(src)
    if kind == "other":
        raise AssetError(f"Định dạng không hỗ trợ: {src.suffix}")
    digest = sha256_file(src)
    base = base_of(home)
    try:
        store = safe_dir(base, "assets", "original")
    except UnsafePath as e:
        raise AssetError(str(e))
    row = db.one("SELECT id, stored_path FROM assets WHERE sha256=?", (digest,))
    if row:
        try:
            if sha256_file(check_file_inside(store, row["stored_path"])) == digest:
                return row["id"], False
        except (UnsafePath, OSError):
            pass  # bản lưu mất/hỏng/bị thay bằng liên kết: nhập lại bên dưới
    try:
        staging = safe_dir(store, ".nhap")      # vùng nhập riêng: tệp tham chiếu cạnh tệp nguồn không đi theo
        safe_dir(store, digest[:2])
    except UnsafePath as e:
        raise AssetError(str(e))
    dest = store / digest[:2] / (digest + src.suffix.lower())
    # tên tạm độc quyền (O_EXCL): không ghi đè, không đi theo liên kết có sẵn
    fd, tmp_name = tempfile.mkstemp(prefix=digest[:16] + "-", suffix=src.suffix.lower(), dir=staging)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as out, open(src, "rb") as inp:
            shutil.copyfileobj(inp, out, 1 << 20)
        if sha256_file(tmp) != digest:
            raise IOError("Sao chép lỗi: hash không khớp")
        w, h, dur = _inspect(tmp, kind)
        # kiểm lại ngay trước khi đưa vào kho
        safe_dir(base, "assets", "original", digest[:2], create=False)
        if is_link(dest):
            raise AssetError(f"Kho có liên kết lạ tại {dest.name}; không ghi")
        if os.path.lexists(dest):  # bản lưu cũ hỏng: thay bằng bản vừa kiểm
            if os.lstat(dest).st_nlink > 1:  # liên kết cứng: không đổi quyền của tệp dùng chung inode
                raise AssetError(f"Kho có tệp liên kết cứng lạ tại {dest.name}; không ghi")
            os.chmod(dest, stat.S_IWRITE | stat.S_IREAD)
        os.replace(tmp, dest)
        check_file_inside(store, dest)
        if sha256_file(dest) != digest:
            raise AssetError("Bản lưu trong kho không khớp hash sau khi ghi")
        os.chmod(dest, stat.S_IREAD)
    except UnsafePath as e:
        tmp.unlink(missing_ok=True)
        raise AssetError(str(e))
    except Exception:
        tmp.unlink(missing_ok=True)
        raise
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
    from .paths import data_home
    evidence = store_evidence(data_home(), evidence)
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
    from .paths import data_home
    try:
        store = safe_dir(base_of(data_home()), "assets", "original", create=False)
        p = check_file_inside(store, row["stored_path"])
    except UnsafePath as e:
        raise AssetError(f"Tài sản {asset_id}: {e}")
    if sha256_file(p) != row["sha256"]:
        raise AssetError(f"Tài sản {asset_id} bị mất hoặc bị sửa; nhập lại từ bản gốc")
    return p


def asset_sha(db, asset_id) -> str:
    return db.one("SELECT sha256 FROM assets WHERE id=?", (asset_id,))["sha256"]


def rights_status(db, asset_id) -> str:
    row = db.one("SELECT r.status FROM assets a LEFT JOIN rights r ON r.id=a.rights_id WHERE a.id=?", (asset_id,))
    return (row["status"] if row and row["status"] else "unknown")


def rights_record(db, asset_id) -> dict:
    """Bản chụp đầy đủ quyền sử dụng (trạng thái, chủ sở hữu, chứng từ, giấy phép) để neo vào bản duyệt."""
    row = db.one("SELECT r.status, r.category, r.holder, r.evidence_path, r.license_url FROM assets a "
                 "LEFT JOIN rights r ON r.id=a.rights_id WHERE a.id=?", (asset_id,))
    if not row:
        return {"status": "missing"}
    return {k: row[k] for k in ("status", "category", "holder", "evidence_path", "license_url")}


def commercial_rights_issue(rec, home=None) -> str:
    """Rỗng nếu đủ điều kiện thương mại; ngược lại là lý do. Chứng từ dạng tệp phải còn nguyên trong kho."""
    if rec.get("status") not in OK_COMMERCIAL:
        return f"quyền '{rec.get('status') or 'unknown'}'"
    if not (rec.get("holder") or "").strip():
        return "thiếu chủ sở hữu"
    if not (rec.get("evidence_path") or "").strip():
        return "thiếu chứng từ quyền sử dụng"
    ev = rec.get("evidence_path").strip()
    if not (ev.startswith(EVIDENCE_FILE) or ev.startswith(REF_PREFIXES)):
        return "chứng từ dạng cũ chưa phân loại (không phải tệp đã lưu, cũng không phải 'ref:'); nhập lại chứng từ"
    if ev.startswith(REF_PREFIXES) and not ev.split(":", 1)[1].strip():
        return "mã tham chiếu chứng từ đang trống; nhập lại chứng từ"
    if home is None:
        from .paths import data_home
        home = data_home()
    return evidence_issue(home, ev)


EVIDENCE_FILE = "file:"


REF_PREFIXES = ("ref:", "generated:")


def store_evidence(home, evidence):
    """Phân loại chứng từ rõ ràng:
    - 'ref:<mã>' hoặc 'generated:<nguồn>' = mã tham chiếu (phần mềm chỉ kiểm có ghi);
    - đường dẫn tuyệt đối = tệp chứng từ, PHẢI tồn tại; được sao vào kho chứng từ chỉ đọc, lưu 'file:<sha256><đuôi>'.
    Mọi dạng khác (tên tệp tương đối, đường dẫn thiếu tệp, chuỗi tự do) bị từ chối để không nhầm tệp thiếu thành mã."""
    if evidence is None or (isinstance(evidence, str) and not evidence.strip()):
        return None
    if not isinstance(evidence, str):
        raise AssetError("Chứng từ phải là chuỗi")
    ev = evidence.strip()
    if ev.startswith(EVIDENCE_FILE):
        raise AssetError("Không nhập trực tiếp mã 'file:'; hãy chọn tệp chứng từ")
    if ev.startswith(REF_PREFIXES):
        if len(ev.split(":", 1)[1].strip()) == 0:
            raise AssetError("Mã tham chiếu chứng từ đang trống")
        return ev
    src = Path(ev)
    if not (src.is_absolute() or re.match(r"^[A-Za-z]:[\\/]|^\\\\", ev)):
        raise AssetError("Chứng từ phải là đường dẫn đầy đủ tới tệp có thật, hoặc mã tham chiếu bắt đầu bằng 'ref:'")
    if not src.is_file():
        raise AssetError(f"Không thấy tệp chứng từ: {src.name}")
    if src.stat().st_size == 0 or src.stat().st_size > 200 * 1024**2:
        raise AssetError("Tệp chứng từ rỗng hoặc quá 200 MB")
    digest = sha256_file(src)
    ext = "".join(ch for ch in src.suffix.lower() if ch.isalnum() or ch == ".")[:10]
    try:
        base = base_of(home)
        folder = safe_dir(base, "evidence", digest[:2])
    except UnsafePath as e:
        raise AssetError(str(e))
    dest = folder / (digest + ext)
    try:
        if os.path.lexists(dest):
            if sha256_file(check_file_inside(base, dest)) == digest:
                return EVIDENCE_FILE + digest + ext
            if os.lstat(dest).st_nlink > 1:  # liên kết cứng: không đổi quyền của tệp dùng chung inode
                raise AssetError(f"Kho có tệp liên kết cứng lạ tại {dest.name}; không ghi")
            os.chmod(dest, stat.S_IWRITE | stat.S_IREAD)
        fd, tmp_name = tempfile.mkstemp(prefix=digest[:16] + "-", suffix=".tmp", dir=folder)
        tmp = Path(tmp_name)
        try:
            with os.fdopen(fd, "wb") as out, open(src, "rb") as inp:
                shutil.copyfileobj(inp, out, 1 << 20)
            if sha256_file(tmp) != digest:
                raise IOError("Sao chép chứng từ lỗi")
            safe_dir(base, "evidence", digest[:2], create=False)
            if is_link(dest):
                raise AssetError("Kho chứng từ có liên kết lạ; không ghi")
            os.replace(tmp, dest)
        except Exception:
            tmp.unlink(missing_ok=True)
            raise
        check_file_inside(base, dest)
        os.chmod(dest, stat.S_IREAD)
    except UnsafePath as e:
        raise AssetError(str(e))
    return EVIDENCE_FILE + digest + ext


def evidence_issue(home, evidence) -> str:
    """Rỗng nếu chứng từ dạng tệp còn nguyên (đúng hash) hoặc là mã tham chiếu; ngược lại là lý do."""
    if not isinstance(evidence, str) or not evidence.startswith(EVIDENCE_FILE):
        return ""
    name = evidence[len(EVIDENCE_FILE):]
    digest = name[:64]
    if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
        return "mã chứng từ tệp không hợp lệ"
    try:
        base = base_of(home)
        f = check_file_inside(base, base / "evidence" / digest[:2] / name)
        if sha256_file(f) != digest:
            return "tệp chứng từ bị sửa"
    except (UnsafePath, OSError):
        return "tệp chứng từ bị mất hoặc nằm sau liên kết"
    return ""


def evidence_kind(evidence) -> str:
    if isinstance(evidence, str) and evidence.startswith(EVIDENCE_FILE):
        return "tệp chứng từ trong kho, đã kiểm hash"
    return "mã tham chiếu: phần mềm chỉ kiểm có ghi, người duyệt tự kiểm chứng từ thật"
