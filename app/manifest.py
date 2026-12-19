"""Hợp đồng dữ liệu kế hoạch dựng (manifest JSON) và kiểm tra hợp lệ chặt."""
import hashlib
import json
import re

FORMATS = {"9:16": (1080, 1920), "16:9": (1920, 1080), "4:5": (1080, 1350), "1:1": (1080, 1080)}
FPS_ALLOWED = (24, 25, 30)
MAX_SCENES = 60
MAX_SCENE_MS = 60_000
MAX_TOTAL_MS = 10 * 60_000
MAX_CAPTION = 220
MAX_TEXT = 1000
ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$")
COLOR_RE = re.compile(r"^(?:0x|#)?([0-9A-Fa-f]{6})$")
WIN_RESERVED = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}
MOTIONS = ("none", "zoom_in", "zoom_out", "pan_left", "pan_right")
ALLOWED_TOP = {"schema", "project_id", "pipeline", "title", "format", "scenes", "music_asset_id", "music_volume",
               "post_caption", "cta", "hashtags", "budget_vnd", "ai_disclosure", "approved_claims"}
ALLOWED_SCENE = {"id", "duration_ms", "visual_asset_id", "voice_asset_id", "caption", "motion", "background"}


class ManifestError(ValueError):
    pass


def safe_id(value, what="id"):
    if not isinstance(value, str) or not ID_RE.fullmatch(value):
        raise ManifestError(f"{what} '{value}' chỉ được gồm chữ không dấu, số, '-' hoặc '_', tối đa 48 ký tự")
    if value.upper().split(".")[0] in WIN_RESERVED:
        raise ManifestError(f"{what} '{value}' trùng tên thiết bị Windows")
    return value


def color(value):
    m = COLOR_RE.fullmatch(value) if isinstance(value, str) else None
    if not m:
        raise ManifestError(f"màu nền '{value}' phải là mã hex 6 ký tự, ví dụ 0x7a0e18")
    return "0x" + m.group(1).lower()


def resolve_format(m):
    fmt = m.get("format", {})
    if not isinstance(fmt, dict):
        raise ManifestError("format phải là đối tượng")
    if set(fmt) - {"aspect", "fps"}:
        raise ManifestError("format chỉ nhận aspect và fps")
    aspect = fmt.get("aspect", "9:16")
    if not isinstance(aspect, str) or aspect not in FORMATS:
        raise ManifestError(f"Tỷ lệ không hỗ trợ: {aspect}")
    w, h = FORMATS[aspect]
    fps = fmt.get("fps", 30)
    if type(fps) is not int or fps not in FPS_ALLOWED:
        raise ManifestError("fps phải là 24, 25 hoặc 30")
    return w, h, fps


def _int_id(v):
    return isinstance(v, int) and not isinstance(v, bool) and v > 0


def validate(m, asset_exists=lambda _id: True):
    errs = []
    if not isinstance(m, dict):
        raise ManifestError("manifest phải là đối tượng JSON")
    extra = set(m) - ALLOWED_TOP
    if extra:
        errs.append(f"khóa không hỗ trợ: {', '.join(sorted(extra))}")
    if type(m.get("schema")) is not int or m.get("schema") != 1:
        errs.append("schema phải bằng 1")
    try:
        safe_id(m.get("project_id"), "project_id")
    except ManifestError as e:
        errs.append(str(e))
    if "ai_disclosure" in m and type(m["ai_disclosure"]) is not bool:
        errs.append("ai_disclosure phải là true/false")
    if "approved_claims" in m and not isinstance(m["approved_claims"], list):
        errs.append("approved_claims phải là danh sách (và sẽ bị bỏ qua)")
    for k in ("title", "post_caption", "cta"):
        if k in m and (not isinstance(m[k], str) or len(m[k]) > MAX_TEXT or any(ord(ch) < 32 and ch not in "\n" for ch in m[k])):
            errs.append(f"{k} phải là chuỗi tối đa {MAX_TEXT} ký tự")
    tags = m.get("hashtags", [])
    if not isinstance(tags, list) or len(tags) > 10 or not all(isinstance(t, str) and re.fullmatch(r"#?[^\W_][\w]{0,39}", t) for t in tags):
        errs.append("hashtags tối đa 10, mỗi tag là chữ/số không khoảng trắng")
    try:
        resolve_format(m)
    except ManifestError as e:
        errs.append(str(e))
    scenes = m.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        errs.append("cần ít nhất 1 cảnh")
        scenes = []
    if len(scenes) > MAX_SCENES:
        errs.append(f"tối đa {MAX_SCENES} cảnh")
    ids, total = set(), 0
    for i, s in enumerate(scenes, 1):
        if not isinstance(s, dict):
            errs.append(f"cảnh #{i} không hợp lệ")
            continue
        extra = set(s) - ALLOWED_SCENE
        if extra:
            errs.append(f"cảnh #{i}: khóa không hỗ trợ {', '.join(sorted(extra))}")
        sid = s.get("id")
        try:
            safe_id(sid, f"id cảnh #{i}")
        except ManifestError as e:
            errs.append(str(e))
        key = sid.lower() if isinstance(sid, str) else repr(sid)
        if key in ids:
            errs.append(f"cảnh {sid} trùng id (không phân biệt hoa thường)")
        ids.add(key)
        d = s.get("duration_ms")
        if not (isinstance(d, int) and not isinstance(d, bool)) or d < 200 or d > MAX_SCENE_MS:
            errs.append(f"cảnh {sid}: duration_ms phải là số nguyên 200..{MAX_SCENE_MS}")
        else:
            total += d
        cap = s.get("caption", "")
        if not isinstance(cap, str) or len(cap) > MAX_CAPTION or any(ord(ch) < 32 for ch in cap):
            errs.append(f"cảnh {sid}: caption là một dòng, tối đa {MAX_CAPTION} ký tự")
        for key in ("visual_asset_id", "voice_asset_id"):
            if s.get(key) is not None and (not _int_id(s[key]) or not asset_exists(s[key])):
                errs.append(f"cảnh {sid}: {key}={s[key]} không tồn tại trong kho")
        if s.get("motion", "none") not in MOTIONS:
            errs.append(f"cảnh {sid}: motion không hỗ trợ")
        if "background" in s:
            try:
                color(s["background"])
            except ManifestError as e:
                errs.append(f"cảnh {sid}: {e}")
    if total > MAX_TOTAL_MS:
        errs.append("tổng thời lượng vượt 10 phút")
    if m.get("music_asset_id") is not None and (not _int_id(m["music_asset_id"]) or not asset_exists(m["music_asset_id"])):
        errs.append("music_asset_id không tồn tại")
    mv = m.get("music_volume", 0.18)
    if not isinstance(mv, (int, float)) or isinstance(mv, bool) or not 0 <= mv <= 1:
        errs.append("music_volume phải trong khoảng 0..1")
    if type(m.get("budget_vnd", 0)) is not int or m.get("budget_vnd", 0) != 0:
        errs.append("budget_vnd khác 0 cần anh Huy duyệt (bản này chỉ chạy offline miễn phí)")
    if errs:
        raise ManifestError("; ".join(errs))
    return True


def total_ms(m):
    return sum(s["duration_ms"] for s in m["scenes"])


def canonical(m) -> str:
    return json.dumps(m, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def content_hash(m, asset_hashes=()) -> str:
    h = hashlib.sha256(canonical(m).encode("utf-8"))
    for a in sorted(asset_hashes):
        h.update(a.encode())
    return h.hexdigest()
