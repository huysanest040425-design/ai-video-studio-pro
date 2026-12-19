"""Hợp đồng dữ liệu kế hoạch dựng (manifest JSON) và kiểm tra hợp lệ."""
FORMATS = {"9:16": (1080, 1920), "16:9": (1920, 1080), "4:5": (1080, 1350), "1:1": (1080, 1080)}
MAX_SCENE_MS = 60_000
MAX_TOTAL_MS = 10 * 60_000


class ManifestError(ValueError):
    pass


def resolve_format(m):
    fmt = m.get("format", {})
    if "aspect" in fmt:
        if fmt["aspect"] not in FORMATS:
            raise ManifestError(f"Tỷ lệ không hỗ trợ: {fmt['aspect']}")
        w, h = FORMATS[fmt["aspect"]]
    else:
        w, h = int(fmt.get("width", 1080)), int(fmt.get("height", 1920))
    fps = int(fmt.get("fps", 30))
    return w, h, fps


def validate(m, asset_exists=lambda _id: True):
    errs = []
    if m.get("schema") != 1:
        errs.append("schema phải bằng 1")
    if not m.get("project_id"):
        errs.append("thiếu project_id")
    try:
        w, h, fps = resolve_format(m)
        if w % 2 or h % 2 or not (240 <= w <= 3840 and 240 <= h <= 3840):
            errs.append("kích thước khung hình không hợp lệ")
        if fps not in (24, 25, 30, 50, 60):
            errs.append("fps phải là 24/25/30/50/60")
    except (ManifestError, ValueError, TypeError) as e:
        errs.append(str(e))
    scenes = m.get("scenes") or []
    if not scenes:
        errs.append("cần ít nhất 1 cảnh")
    ids, total = set(), 0
    for i, s in enumerate(scenes, 1):
        sid = s.get("id") or f"#{i}"
        if sid in ids:
            errs.append(f"cảnh {sid} trùng id")
        ids.add(sid)
        d = s.get("duration_ms")
        if not isinstance(d, int) or d <= 0 or d > MAX_SCENE_MS:
            errs.append(f"cảnh {sid}: duration_ms phải là số nguyên 1..{MAX_SCENE_MS}")
        else:
            total += d
        for key in ("visual_asset_id", "voice_asset_id"):
            if s.get(key) is not None and not asset_exists(s[key]):
                errs.append(f"cảnh {sid}: {key}={s[key]} không tồn tại trong kho")
        if s.get("motion", "none") not in ("none", "zoom_in", "zoom_out", "pan_left", "pan_right"):
            errs.append(f"cảnh {sid}: motion không hỗ trợ")
    if total > MAX_TOTAL_MS:
        errs.append("tổng thời lượng vượt 10 phút")
    if m.get("music_asset_id") is not None and not asset_exists(m["music_asset_id"]):
        errs.append("music_asset_id không tồn tại")
    if int(m.get("budget_vnd", 0)) != 0:
        errs.append("budget_vnd khác 0 cần anh Huy duyệt (bản này chỉ chạy offline miễn phí)")
    if errs:
        raise ManifestError("; ".join(errs))
    return True


def total_ms(m):
    return sum(s["duration_ms"] for s in m["scenes"])
