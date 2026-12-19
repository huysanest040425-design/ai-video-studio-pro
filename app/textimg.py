"""Vẽ chữ tiếng Việt bằng Pillow (tránh lỗi font/escape của drawtext)."""
import os
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

VN_SAMPLE = "ẠẶẬỆỘỢỰữỹđĐơư"


def _candidates():
    win = os.environ.get("WINDIR") or os.environ.get("SystemRoot") or r"C:\Windows"
    wf = Path(win) / "Fonts"
    return [wf / "segoeuib.ttf", wf / "segoeui.ttf", wf / "arialbd.ttf", wf / "arial.ttf", wf / "tahoma.ttf",
            Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"),
            Path("/System/Library/Fonts/Supplemental/Arial Bold.ttf")]


def has_vietnamese(font_path) -> bool:
    """Font có đủ glyph tiếng Việt không (so với ký tự chắc chắn thiếu)."""
    try:
        f = ImageFont.truetype(str(font_path), 40)
    except Exception:
        return False
    missing = f.getmask("\U0010FFFD").getbbox()
    for ch in VN_SAMPLE:
        if f.getmask(ch).getbbox() == missing:
            return False
    return True


_cache = {}


def find_font(override=None):
    key = override or ""
    if key in _cache:
        return _cache[key]
    for p in ([override] if override else []) + [os.environ.get("AIVSP_FONT")] + _candidates():
        if p and Path(p).is_file() and has_vietnamese(p):
            _cache[key] = str(p)
            return str(p)
    _cache[key] = None
    return None


def _font(size, path=None):
    fp = find_font(path)
    if not fp:
        raise RuntimeError("Không có font hỗ trợ tiếng Việt; đặt biến AIVSP_FONT tới tệp .ttf")
    return ImageFont.truetype(fp, size)


class CaptionTooLong(ValueError):
    pass


def wrap(text, font, max_w, draw):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def caption_overlay(text, w, h, out_path, font_path=None, position="bottom", max_lines=4):
    """PNG trong suốt w x h, chữ trong vùng an toàn. Tự thu nhỏ chữ; không bao giờ cắt bớt nội dung."""
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if not text:
        img.save(out_path)
        return out_path
    d = ImageDraw.Draw(img)
    max_w = int(w * 0.84)
    size = max(28, int(min(w, h) * 0.055))
    min_size = max(20, int(min(w, h) * 0.03))
    while True:
        font = _font(size, font_path)
        lines = wrap(text, font, max_w, d)
        too_wide = any(d.textlength(l, font=font) > max_w for l in lines)
        if len(lines) <= max_lines and not too_wide:
            break
        if size <= min_size:
            raise CaptionTooLong(f"Phụ đề quá dài để hiển thị trọn vẹn ({len(text)} ký tự): '{text[:40]}…'")
        size -= 2
    lh = int(size * 1.3)
    box_h = lh * len(lines) + size
    y0 = int(h * 0.70) - box_h // 2 if position == "bottom" else int(h * 0.12)
    y0 = max(int(h * 0.06), min(y0, int(h * 0.86) - box_h))
    pad = size // 2
    widest = max(d.textlength(l, font=font) for l in lines)
    x0 = (w - widest) / 2 - pad
    d.rounded_rectangle([x0, y0, x0 + widest + 2 * pad, y0 + box_h], radius=size // 3, fill=(0, 0, 0, 150))
    y = y0 + pad
    for l in lines:
        lw = d.textlength(l, font=font)
        d.text(((w - lw) / 2, y), l, font=font, fill=(255, 255, 255, 255),
               stroke_width=max(1, size // 18), stroke_fill=(0, 0, 0, 255))
        y += lh
    img.save(out_path)
    return out_path


def demo_image(path, w, h, label, c1=(122, 14, 24), c2=(232, 186, 96)):
    """Ảnh nền tự tạo (không bản quyền) có chữ DEMO."""
    img = Image.new("RGB", (w, h), c1)
    d = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        d.line([(0, y), (w, y)], fill=tuple(int(c1[i] * (1 - t) + c2[i] * t) for i in range(3)))
    for i in range(0, w + h, max(40, w // 12)):
        d.line([(i, 0), (i - h, h)], fill=(255, 255, 255), width=2)
    f = _font(int(min(w, h) * 0.08))
    tw = d.textlength(label, font=f)
    d.text(((w - tw) / 2, h * 0.3), label, font=f, fill=(255, 250, 235), stroke_width=3, stroke_fill=(60, 10, 10))
    img.save(path)
    return path


def thumbnail(frame_path, title, out_path, font_path=None):
    """Ảnh bìa: tiêu đề tự thu nhỏ để hiển thị trọn vẹn; quá dài thì báo lỗi, không cắt chữ."""
    img = Image.open(frame_path).convert("RGB")
    w, h = img.size
    scale = 1280 / max(w, h)
    img = img.resize((int(w * scale) // 2 * 2, int(h * scale) // 2 * 2))
    w, h = img.size
    d = ImageDraw.Draw(img, "RGBA")
    if not title:
        img.save(out_path)
        return out_path
    max_w = int(w * 0.9)
    size = int(min(w, h) * 0.09)
    min_size = max(18, int(min(w, h) * 0.04))
    while True:
        font = _font(size, font_path)
        lines = wrap(title.upper(), font, max_w, d)
        if len(lines) <= 4 and all(d.textlength(l, font=font) <= max_w for l in lines):
            break
        if size <= min_size:
            raise CaptionTooLong(f"Tiêu đề quá dài cho ảnh bìa ({len(title)} ký tự)")
        size -= 2
    lh = int(size * 1.2)
    y = h - lh * len(lines) - int(h * 0.06)
    d.rectangle([0, y - size // 3, w, h], fill=(0, 0, 0, 140))
    for l in lines:
        lw = d.textlength(l, font=font)
        d.text(((w - lw) / 2, y), l, font=font, fill=(255, 214, 110), stroke_width=max(2, size // 14), stroke_fill=(0, 0, 0))
        y += lh
    img.save(out_path)
    return out_path
