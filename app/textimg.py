"""Vẽ chữ tiếng Việt bằng Pillow (tránh lỗi font/escape của drawtext)."""
import os
import textwrap
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

CANDIDATES = [
    r"C:\Windows\Fonts\segoeuib.ttf", r"C:\Windows\Fonts\arialbd.ttf", r"C:\Windows\Fonts\arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/System/Library/Fonts/Supplemental/Arial Bold.ttf",
]


def find_font(override=None):
    for p in ([override] if override else []) + [os.environ.get("AIVSP_FONT")] + CANDIDATES:
        if p and Path(p).is_file():
            return p
    return None


def _font(size, path=None):
    fp = find_font(path)
    return ImageFont.truetype(fp, size) if fp else ImageFont.load_default()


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


def caption_overlay(text, w, h, out_path, font_path=None, position="bottom"):
    """PNG trong suốt kích thước w x h, chữ trong vùng an toàn."""
    img = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    if not text:
        img.save(out_path)
        return out_path
    d = ImageDraw.Draw(img)
    size = max(28, int(min(w, h) * 0.055))
    font = _font(size, font_path)
    max_w = int(w * 0.84)
    lines = wrap(text, font, max_w, d)[:4]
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
    img = Image.open(frame_path).convert("RGB")
    w, h = img.size
    scale = 1280 / max(w, h)
    img = img.resize((int(w * scale) // 2 * 2, int(h * scale) // 2 * 2))
    w, h = img.size
    d = ImageDraw.Draw(img, "RGBA")
    size = int(min(w, h) * 0.09)
    font = _font(size, font_path)
    lines = wrap(title.upper(), font, int(w * 0.9), d)[:3]
    lh = int(size * 1.2)
    y = h - lh * len(lines) - int(h * 0.06)
    d.rectangle([0, y - size // 3, w, h], fill=(0, 0, 0, 140))
    for l in lines:
        lw = d.textlength(l, font=font)
        d.text(((w - lw) / 2, y), l, font=font, fill=(255, 214, 110), stroke_width=max(2, size // 14), stroke_fill=(0, 0, 0))
        y += lh
    img.save(out_path)
    return out_path
