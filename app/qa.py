"""Kiểm định kỹ thuật tự động. Mặt/giọng/khẩu hình/thông tin sản phẩm vẫn cần người duyệt."""
import re
import subprocess
from fractions import Fraction
from pathlib import Path

from . import ffmpeg as ff
from .assets import rights_status

FORBIDDEN = [
    (r"\d[\d\.,]*\s*(đ|₫|vnđ|vnd|k\b|nghìn|triệu)", "giá tiền"),
    (r"\d+\s*%", "phần trăm/ưu đãi"),
    (r"\b(giảm giá|voucher|khuyến mãi|sale)\b", "ưu đãi"),
    (r"(chữa|trị)\s*(khỏi|bệnh|dứt)", "công dụng chữa bệnh"),
    (r"tăng (sức )?đề kháng", "công dụng sức khỏe"),
    (r"cam kết|100\s*%|tốt nhất", "cam kết tuyệt đối"),
]
OK_RIGHTS = {"owned", "licensed"}


def scan_claims(texts, allowed=()):
    hits = []
    for t in texts:
        low = (t or "").lower()
        for pat, label in FORBIDDEN:
            for mt in re.finditer(pat, low):
                frag = mt.group(0)
                if not any(a.lower() in low and frag in a.lower() for a in allowed):
                    hits.append({"label": label, "text": frag, "in": t})
    return hits


def check_srt(path, duration_ms):
    txt = Path(path).read_text(encoding="utf-8")
    prev_end, errs = -1, []
    for m in re.finditer(r"(\d\d):(\d\d):(\d\d),(\d{3}) --> (\d\d):(\d\d):(\d\d),(\d{3})", txt):
        g = list(map(int, m.groups()))
        a = ((g[0] * 60 + g[1]) * 60 + g[2]) * 1000 + g[3]
        b = ((g[4] * 60 + g[5]) * 60 + g[6]) * 1000 + g[7]
        if b <= a or a < prev_end or b > duration_ms + 1:
            errs.append(f"mốc phụ đề sai: {m.group(0)}")
        prev_end = b
    return errs


def run_qa(db, manifest, video, srt, expect_w, expect_h, fps):
    res = {"checks": [], "needs_human_review": [
        "Nhận diện nhân vật/khuôn mặt", "Giọng nói và khẩu hình", "Logo, bao bì, thông tin sản phẩm",
        "Chính tả tiếng Việt", "Tính nguyên bản và quyền sử dụng tư liệu"]}

    def add(name, ok, detail=""):
        res["checks"].append({"name": name, "status": "PASS" if ok else "FAIL", "detail": detail})

    info = ff.probe(video)
    v = [s for s in info["streams"] if s["codec_type"] == "video"]
    a = [s for s in info["streams"] if s["codec_type"] == "audio"]
    add("Có luồng hình H.264", bool(v) and v[0]["codec_name"] == "h264", v[0]["codec_name"] if v else "không có")
    add("Có luồng tiếng AAC", bool(a) and a[0]["codec_name"] == "aac", a[0]["codec_name"] if a else "không có")
    if v:
        add("Kích thước", (v[0]["width"], v[0]["height"]) == (expect_w, expect_h), f"{v[0]['width']}x{v[0]['height']}")
        rate = Fraction(v[0].get("avg_frame_rate", "0/1") or "0/1")
        add("FPS", abs(float(rate) - fps) < 0.01, f"{float(rate):.2f}")
        add("Pixel format yuv420p", v[0].get("pix_fmt") == "yuv420p", v[0].get("pix_fmt", ""))
    want = sum(s["duration_ms"] for s in manifest["scenes"])
    got = float(info["format"]["duration"]) * 1000
    tol = 1000 / fps + 100
    add("Thời lượng khớp kịch bản", abs(got - want) <= tol, f"{got:.0f} ms / kịch bản {want} ms (±{tol:.0f})")
    if v and a:
        vd, ad = float(v[0].get("duration", got / 1000)), float(a[0].get("duration", got / 1000))
        add("Lệch hình-tiếng ≤ 100 ms", abs(vd - ad) * 1000 <= 100, f"{abs(vd - ad) * 1000:.0f} ms")
    p = subprocess.run([ff.ffmpeg_bin(), "-v", "error", "-i", str(video), "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    add("Giải mã toàn bộ không lỗi", p.returncode == 0 and not p.stderr.strip(), p.stderr.strip()[:200])
    p = subprocess.run([ff.ffmpeg_bin(), "-hide_banner", "-i", str(video), "-vf", "blackdetect=d=0.5:pix_th=0.05",
                        "-an", "-f", "null", "-"], capture_output=True, text=True, encoding="utf-8", errors="replace")
    blacks = re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", p.stderr)
    add("Không có đoạn đen ≥ 0,5 s", not blacks, "; ".join(f"{s}-{e}s" for s, e in blacks))
    p = subprocess.run([ff.ffmpeg_bin(), "-hide_banner", "-i", str(video), "-af", "volumedetect", "-vn", "-f", "null", "-"],
                       capture_output=True, text=True, encoding="utf-8", errors="replace")
    mx = re.search(r"max_volume: ([-\d.]+) dB", p.stderr)
    add("Âm thanh không bị vỡ (đỉnh < 0 dB)", bool(mx) and float(mx.group(1)) < 0, f"max {mx.group(1) if mx else '?'} dB")
    srt_errs = check_srt(srt, want)
    add("Phụ đề hợp lệ", not srt_errs, "; ".join(srt_errs))
    texts = [s.get("caption", "") for s in manifest["scenes"]] + [manifest.get("title", ""), manifest.get("post_caption", ""), manifest.get("cta", "")]
    claims = scan_claims(texts, manifest.get("approved_claims", []))
    add("Không có giá/ưu đãi/công dụng chưa duyệt", not claims, "; ".join(f"{c['label']}: '{c['text']}'" for c in claims))
    ids = {s.get(k) for s in manifest["scenes"] for k in ("visual_asset_id", "voice_asset_id")} | {manifest.get("music_asset_id")}
    bad = {i: rights_status(db, i) for i in ids if i is not None and rights_status(db, i) not in OK_RIGHTS}
    res["commercial_ok"] = not bad
    res["rights_issues"] = [f"tài sản {i}: quyền '{s}'" for i, s in bad.items()]
    res["technical_pass"] = all(c["status"] == "PASS" for c in res["checks"])
    res["verdict"] = ("ĐẠT kỹ thuật" if res["technical_pass"] else "CHƯA ĐẠT") + \
        ("" if res["commercial_ok"] else " · chưa đủ quyền dùng thương mại")
    return res
