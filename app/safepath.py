"""Đường dẫn an toàn trong thư mục dữ liệu: mọi thành phần dưới gốc phải là thư mục thật, không phải symlink,
junction hay reparse point (Windows). Kiểm trước khi ghi và kiểm lại ngay trước khi công bố."""
import os
import stat
from pathlib import Path

_REPARSE = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x400)


class UnsafePath(ValueError):
    pass


def is_link(p) -> bool:
    """True nếu p là symlink, junction hoặc reparse point. Không đi theo liên kết."""
    try:
        st = os.lstat(p)
    except FileNotFoundError:
        return False
    if stat.S_ISLNK(st.st_mode):
        return True
    if getattr(st, "st_file_attributes", 0) & _REPARSE:
        return True
    try:
        return Path(p).is_junction()  # Python 3.12+
    except (AttributeError, OSError):
        return False


def _segments(parts):
    segs = []
    for part in parts:
        for seg in Path(part).parts:
            if seg in ("", ".", "..") or "/" in seg or "\\" in seg or ":" in seg:
                raise UnsafePath(f"Thành phần đường dẫn không hợp lệ: {seg!r}")
            segs.append(seg)
    return segs


def base_of(home) -> Path:
    """Gốc dữ liệu thật (anh chọn ở đâu thì dùng đó); chỉ các thư mục bên dưới mới bị kiểm liên kết."""
    b = Path(os.path.realpath(home))
    b.mkdir(parents=True, exist_ok=True)
    return b


def safe_dir(base, *parts, create=True) -> Path:
    """Trả base/parts sau khi bảo đảm từng thành phần là thư mục thật nằm dưới base."""
    base = Path(os.path.realpath(base))
    segs = _segments(parts)
    cur = base
    for seg in segs:
        cur = cur / seg
        if is_link(cur):
            raise UnsafePath(f"Thư mục dữ liệu có liên kết lạ (symlink/junction): {cur}")
        if not os.path.lexists(cur):
            if not create:
                raise UnsafePath(f"Thiếu thư mục: {cur}")
            try:
                os.mkdir(cur)
            except FileExistsError:
                pass
            if is_link(cur):
                raise UnsafePath(f"Thư mục dữ liệu có liên kết lạ (symlink/junction): {cur}")
        if not stat.S_ISDIR(os.lstat(cur).st_mode):
            raise UnsafePath(f"Không phải thư mục: {cur}")
    if os.path.normcase(os.path.realpath(cur)) != os.path.normcase(str(base.joinpath(*segs))):
        raise UnsafePath(f"Thư mục trỏ ra ngoài vùng dữ liệu: {cur}")
    return cur


def check_file_inside(base, path) -> Path:
    """Tệp phải là tệp thường, nằm dưới base, không thành phần nào là liên kết."""
    base = Path(os.path.realpath(base))
    p = Path(path)
    try:
        rel = p.relative_to(base) if p.is_absolute() else p
    except ValueError:
        raise UnsafePath(f"Tệp nằm ngoài vùng dữ liệu: {p}")
    segs = _segments([rel])
    if not segs:
        raise UnsafePath(f"Tệp không hợp lệ: {p}")
    safe_dir(base, *segs[:-1], create=False)
    f = base.joinpath(*segs)
    if is_link(f) or not os.path.lexists(f) or not stat.S_ISREG(os.lstat(f).st_mode):
        raise UnsafePath(f"Tệp bị thay bằng liên kết hoặc không còn: {f}")
    return f


def open_append(path):
    """Mở tệp nhật ký để ghi nối mà KHÔNG đi theo liên kết: từ chối nếu tệp là symlink/junction/reparse point
    hoặc không phải tệp thường; trên POSIX dùng thêm O_NOFOLLOW để chặn cả lúc mở."""
    p = Path(path)
    if is_link(p):
        raise UnsafePath(f"Tệp nhật ký là liên kết: {p}")
    if is_link(p.parent):
        raise UnsafePath(f"Thư mục nhật ký là liên kết: {p.parent}")
    flags = os.O_WRONLY | os.O_APPEND | os.O_CREAT | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    fd = os.open(p, flags, 0o644)
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode) or is_link(p):
            raise UnsafePath(f"Tệp nhật ký không phải tệp thường: {p}")
        if st.st_nlink > 1:
            raise UnsafePath(f"Tệp nhật ký có liên kết cứng (hard link): {p}")
    except Exception:
        os.close(fd)
        raise
    return os.fdopen(fd, "a", encoding="utf-8", errors="replace")


def write_text_replace(folder, name, text):
    """Ghi tệp bằng tệp tạm tên độc quyền rồi os.replace: nếu tên đích đang là liên kết thì chính liên kết bị thay,
    tệp đích của liên kết không bị đụng tới. folder phải là thư mục thật (không phải liên kết)."""
    folder = Path(folder)
    if is_link(folder) or not folder.is_dir():
        raise UnsafePath(f"Thư mục ghi không hợp lệ: {folder}")
    if not name or "/" in name or "\\" in name or name in (".", ".."):
        raise UnsafePath(f"Tên tệp không hợp lệ: {name!r}")
    import tempfile
    fd, tmp = tempfile.mkstemp(prefix=".ghi-", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, folder / name)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return folder / name


def check_db_files(path):
    """CSDL SQLite và các tệp đi kèm (-wal, -shm, -journal) không được là liên kết; thư mục chứa cũng vậy."""
    p = Path(path)
    if is_link(p.parent):
        raise UnsafePath(f"Thư mục CSDL là liên kết: {p.parent}")
    for q in (p, Path(str(p) + "-wal"), Path(str(p) + "-shm"), Path(str(p) + "-journal")):
        if is_link(q):
            raise UnsafePath(f"Tệp CSDL là liên kết: {q}")
        if os.path.lexists(q):
            st = os.lstat(q)
            if not stat.S_ISREG(st.st_mode):
                raise UnsafePath(f"Tệp CSDL không phải tệp thường: {q}")
            if st.st_nlink > 1:  # liên kết cứng: ghi vào đây là ghi vào một tệp khác ngoài vùng dữ liệu
                raise UnsafePath(f"Tệp CSDL có liên kết cứng (hard link): {q}")
