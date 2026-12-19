"""Kiểm định kỹ thuật tự động. Mặt/giọng/khẩu hình/thông tin sản phẩm vẫn cần người duyệt."""
import json
import re
import unicodedata
from fractions import Fraction
from pathlib import Path

from . import ffmpeg as ff
from .assets import rights_status, OK_COMMERCIAL

FORBIDDEN = [
    (r"\d[\d\.,]*\s*(đ|₫|vnđ|vnd|nghìn|ngàn|triệu)\b", "giá tiền"),
    (r"\d[\d\.,]*\s*k\b", "giá tiền"),
    (r"\d+\s*%", "phần trăm/ưu đãi"),
    (r"\b(giảm giá|voucher|khuyến mãi|sale|freeship|miễn phí vận chuyển|quà tặng kèm)\b", "ưu đãi"),
    (r"(chữa|trị)\s*(khỏi|bệnh|dứt)|hỗ trợ điều trị|phòng (ngừa|chống) bệnh|thần dược", "công dụng chữa bệnh"),
    (r"tăng (cường )?(sức )?đề kháng|bồi bổ|tốt cho sức khỏe|đẹp da|trẻ hóa|sống lâu|bổ phổi|tăng cường sinh lực", "công dụng sức khỏe"),
    (r"cam kết|100\s*%|tốt nhất|số 1|duy nhất|hiệu quả ngay", "cam kết tuyệt đối"),
]
SRT_TIME = re.compile(r"(\d\d):([0-5]\d):([0-5]\d),(\d{3}) --> (\d\d):([0-5]\d):([0-5]\d),(\d{3})")
RULES_VERSION = "qa-rules-4"


def _norm(t):
    return unicodedata.normalize("NFC", (t or "").lower())


def _unaccent(t):
    t = unicodedata.normalize("NFD", t).replace("đ", "d").replace("Đ", "D")
    return unicodedata.normalize("NFC", "".join(ch for ch in t if unicodedata.category(ch) != "Mn"))


FORBIDDEN_PLAIN = [(_unaccent(p), label) for p, label in FORBIDDEN]


# Cụm cấm viết liền (không dấu, không cách, không phân biệt hoa thường) trong một từ/hashtag: #tangdekhang, GIAMGIA50.
# Chỉ áp cho từng từ đơn lẻ, vì tiếng Việt viết thường luôn cách âm tiết nên một từ chứa cả cụm gần như chắc là viết liền.
FORBIDDEN_COMPACT = [
    (r"\d+(k|d|vnd|dong|nghin|ngan|trieu)(?![a-z])", "giá tiền"),
    (r"giamgia|khuyenmai|voucher|freeship|mienphivanchuyen|quatangkem|flashsale|bigsale|sieusale|megasale|(^|\d)sale(\d|$)|^sale(tet|soc|lon|off|khung|sap)|giam\d+", "ưu đãi"),
    (r"chuakhoi|chuabenh|chuadut|trikhoi|tribenh|tridut|hotrodieutri|phongnguabenh|phongchongbenh|thanduoc", "công dụng chữa bệnh"),
    (r"tang(cuong)?(suc)?dekhang|boibo|totchosuckhoe|depda(?!ng)|trehoa|songlau|bophoi|tangcuongsinhluc", "công dụng sức khỏe"),
    (r"camket|100phantram|totnhat|(^|[a-z])so1($|[^0-9])|duynhat|hieuquangay", "cam kết tuyệt đối"),
]
WORD = re.compile(r"#?[0-9a-z_]+")


def parse_approved_claims(raw: bytes):
    """Câu được anh Huy duyệt: mỗi mục có text, approved_by, approved_on, evidence. Tệp hỏng -> từ chối (ValueError)."""
    try:
        items = json.loads(raw.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as e:
        raise ValueError(f"approved_claims.json không đọc được: {e}")
    if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
        raise ValueError("approved_claims.json phải là danh sách các mục")
    return [_norm(i["text"]) for i in items
            if all(isinstance(i.get(k), str) and i.get(k).strip() for k in ("text", "approved_by", "approved_on", "evidence"))]


def claims_snapshot(home):
    """Đọc tệp câu duyệt MỘT lần: (bytes, danh sách). Hash quy tắc và lần quét dùng đúng cùng dữ liệu này."""
    p = Path(home) / "config" / "approved_claims.json"
    if not p.is_file():
        return b"-", []
    raw = p.read_bytes()
    return raw, parse_approved_claims(raw)


def load_approved_claims(home):
    return claims_snapshot(home)[1]


def scan_claims(texts, approved=()):
    """Bắt cụm từ cấm trên cả bản có dấu và bản bỏ dấu. Một cụm chỉ được miễn khi nằm trọn trong một câu đã duyệt
    xuất hiện đúng tại vị trí đó."""
    hits, seen = [], set()
    for t in texts:
        for variant, rules, appr in ((_norm(t), FORBIDDEN, list(approved)),
                                     (_unaccent(_norm(t)), FORBIDDEN_PLAIN, [_unaccent(a) for a in approved])):
            ok_spans = []
            for a in appr:
                start = variant.find(a)
                while a and start != -1:
                    ok_spans.append((start, start + len(a)))
                    start = variant.find(a, start + 1)
            found = []
            for pat, label in rules:
                for mt in re.finditer(pat, variant):
                    if any(a0 <= mt.start() and mt.end() <= a1 for a0, a1 in ok_spans):
                        continue
                    found.append((mt.start(), mt.end()))
                    key = (t, label, mt.start())
                    if key not in seen:
                        seen.add(key)
                        hits.append({"label": label, "text": mt.group(0), "in": t})
            if rules is FORBIDDEN_PLAIN:  # từ/hashtag viết liền
                for w in WORD.finditer(variant):
                    if any(a0 <= w.start() and w.end() <= a1 for a0, a1 in ok_spans):
                        continue
                    if any(f0 < w.end() and w.start() < f1 for f0, f1 in found):
                        continue  # đã báo bởi luật cụm từ thường
                    compact = w.group(0).lstrip("#").replace("_", "")
                    for pat, label in FORBIDDEN_COMPACT:
                        if re.search(pat, compact):
                            key = (t, label, w.start())
                            if key not in seen:
                                seen.add(key)
                                hits.append({"label": label, "text": w.group(0), "in": t})
    return hits


def hashtag_words(tag):
    """'#TangDeKhang' / 'tang_de_khang' / 'GiảmGiá50' -> 'tang de khang' ... để quét như câu thường."""
    t = unicodedata.normalize("NFC", tag.lstrip("#").replace("_", " "))
    out = []
    for i, ch in enumerate(t):
        prev = t[i - 1] if i else ""
        if prev and prev != " " and ((ch.isupper() and not prev.isupper()) or (ch.isdigit() != prev.isdigit())):
            out.append(" ")
        out.append(ch)
    return "".join(out)


def content_texts(manifest, caption_file=None):
    """Mọi chữ sẽ xuất hiện với người xem: phụ đề, tiêu đề, mô tả, CTA, hashtag và caption.txt thành phẩm."""
    texts = [s.get("caption", "") for s in manifest["scenes"]]
    texts += [manifest.get("title", ""), manifest.get("post_caption", ""), manifest.get("cta", "")]
    texts += [hashtag_words(t) for t in manifest.get("hashtags", [])]
    if caption_file and Path(caption_file).is_file():
        texts.append(Path(caption_file).read_text(encoding="utf-8"))
    return texts


def parse_srt(path):
    """Phân tích toàn bộ SRT. Trả (cues, lỗi)."""
    raw = Path(path).read_text(encoding="utf-8").replace("\r\n", "\n").strip()
    if not raw:
        return [], []
    cues, errs = [], []
    for i, block in enumerate(re.split(r"\n\s*\n", raw), 1):
        lines = block.split("\n")
        if len(lines) < 3:
            errs.append(f"cue {i}: thiếu dòng")
            continue
        if lines[0].strip() != str(i):
            errs.append(f"cue {i}: số thứ tự '{lines[0]}' sai")
        m = SRT_TIME.fullmatch(lines[1].strip())
        if not m:
            errs.append(f"cue {i}: mốc thời gian sai định dạng")
            continue
        g = list(map(int, m.groups()))
        a = ((g[0] * 60 + g[1]) * 60 + g[2]) * 1000 + g[3]
        b = ((g[4] * 60 + g[5]) * 60 + g[6]) * 1000 + g[7]
        text = "\n".join(lines[2:]).strip()
        if not text:
            errs.append(f"cue {i}: không có chữ")
        cues.append((a, b, text))
    return cues, errs


def check_srt(path, manifest):
    cues, errs = parse_srt(path)
    expected, t = [], 0
    for s in manifest["scenes"]:
        if s.get("caption"):
            expected.append((t, t + s["duration_ms"], s["caption"]))
        t += s["duration_ms"]
    if len(cues) != len(expected):
        errs.append(f"có {len(cues)} cue, cần {len(expected)}")
    prev = -1
    for (a, b, text), (ea, eb, etext) in zip(cues, expected):
        if b <= a or a < prev or b > t + 1:
            errs.append(f"cue {text[:20]}: thời gian chồng/ngược/vượt video")
        if abs(a - ea) > 1 or abs(b - eb) > 2 or text != etext:
            errs.append(f"cue '{text[:20]}' không khớp cảnh")
        prev = b
    return errs


class MeasureError(RuntimeError):
    pass


def loudness(video, should_cancel=lambda: False):
    err = ff.analyze([*ff.safe_input(video)[2:], "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"], should_cancel=should_cancel)
    if "Summary:" not in err:
        raise MeasureError("Không đọc được kết quả đo độ to")
    tail = err[err.rfind("Summary:"):]
    i = re.search(r"I:\s+(-?[\d.]+|-inf) LUFS", tail)
    tp = re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", tail)
    if not i or not tp:
        raise MeasureError("Thiếu chỉ số I hoặc Peak trong kết quả đo")
    f = lambda m: float("-inf") if m.group(1) == "-inf" else float(m.group(1))
    return f(i), f(tp)


def run_qa(db, manifest, video, srt, expect_w, expect_h, fps, home=None, caption_file=None, should_cancel=lambda: False,
           approved=None):
    res = {"checks": [], "warnings": [], "needs_human_review": [
        "Nhận diện nhân vật/khuôn mặt", "Giọng nói và khẩu hình", "Logo, bao bì, thông tin sản phẩm",
        "Chính tả tiếng Việt và chữ trong hình", "Tính nguyên bản và quyền sử dụng tư liệu"]}

    def add(name, ok, detail=""):
        res["checks"].append({"name": name, "status": "PASS" if ok else "FAIL", "detail": detail})

    info = ff.probe(video, should_cancel=should_cancel)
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
    try:
        e = ff.analyze(["-v", "error", *ff.safe_input(video)[2:], "-f", "null", "-"], should_cancel=should_cancel)
        add("Giải mã toàn bộ không lỗi", not e.strip(), e.strip()[:200])
    except ff.FFmpegError as ex:
        add("Giải mã toàn bộ không lỗi", False, str(ex)[:200])
    try:
        e = ff.analyze([*ff.safe_input(video)[2:], "-vf", "blackdetect=d=0.5:pix_th=0.05", "-an", "-f", "null", "-"], should_cancel=should_cancel)
        blacks = re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", e)
        add("Không có đoạn đen ≥ 0,5 s", not blacks, "; ".join(f"{s}-{t}s" for s, t in blacks))
    except ff.FFmpegError as ex:
        add("Không có đoạn đen ≥ 0,5 s", False, str(ex)[:200])
    has_sound = manifest.get("music_asset_id") is not None or any(s.get("voice_asset_id") is not None for s in manifest["scenes"])
    try:
        integ, tp = loudness(video, should_cancel)
        if has_sound:
            add("Độ to −14 LUFS ±2", -16 <= integ <= -12, f"{integ:.1f} LUFS")
            add("Đỉnh thật ≤ −1 dBTP", tp <= -1.0, f"{tp:.1f} dBTP")
        else:
            add("Video không tiếng: đo được và không có tín hiệu lọt", tp == float("-inf") or tp < -60, f"đỉnh {tp} dBTP")
            res["warnings"].append("Video chưa có giọng đọc hoặc nhạc nền")
    except (ff.FFmpegError, MeasureError) as ex:
        add("Đo độ to (EBU R128)", False, str(ex)[:200])
    srt_errs = check_srt(srt, manifest)
    add("Phụ đề hợp lệ, khớp từng cảnh", not srt_errs, "; ".join(srt_errs[:5]))
    texts = content_texts(manifest, caption_file)
    if approved is None:
        approved = load_approved_claims(home) if home else []
    if manifest.get("approved_claims"):
        res["warnings"].append("approved_claims trong manifest bị bỏ qua; chỉ dùng danh sách có chứng từ duyệt")
    claims = scan_claims(texts, approved)
    add("Không có giá/ưu đãi/công dụng chưa duyệt (phụ đề, tiêu đề, hashtag, caption)", not claims, "; ".join(f"{c['label']}: '{c['text']}'" for c in claims))
    ids = {s.get(k) for s in manifest["scenes"] for k in ("visual_asset_id", "voice_asset_id")} | {manifest.get("music_asset_id")}
    bad = {i: rights_status(db, i) for i in ids if i is not None and rights_status(db, i) not in OK_COMMERCIAL}
    res["commercial_ok"] = not bad and not claims
    res["rights_issues"] = [f"tài sản {i}: quyền '{s}'" for i, s in bad.items()]
    res["technical_pass"] = all(c["status"] == "PASS" for c in res["checks"])
    res["verdict"] = ("ĐẠT kỹ thuật" if res["technical_pass"] else "CHƯA ĐẠT") + \
        ("" if res["commercial_ok"] else " · chưa đủ điều kiện dùng thương mại")
    return res
