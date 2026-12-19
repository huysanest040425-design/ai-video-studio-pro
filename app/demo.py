"""Tạo dữ liệu mẫu tự tạo (không bản quyền) và manifest mẫu."""
import math
import struct
import wave
from pathlib import Path

from .assets import import_asset
from .textimg import demo_image


def tone_wav(path, seconds=15.0, sr=48000):
    """Nhạc nền mẫu: hợp âm nhẹ tự tổng hợp."""
    n = int(seconds * sr)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        frames = bytearray()
        for i in range(n):
            t = i / sr
            env = 0.5 + 0.5 * math.sin(2 * math.pi * 0.25 * t)
            v = sum(math.sin(2 * math.pi * f * t) for f in (220, 277.2, 329.6)) / 3 * 0.25 * env
            frames += struct.pack("<h", int(v * 32767))
        w.writeframes(bytes(frames))
    return path


def make_demo_assets(db, home):
    import shutil
    import tempfile
    from .safepath import base_of, safe_dir
    # thư mục mới, tên độc quyền: không có tệp/liên kết cài sẵn nào để bị ghi xuyên qua
    src = Path(tempfile.mkdtemp(prefix="demo_src-", dir=safe_dir(base_of(home), "cache")))
    ids = {}
    palette = [((122, 14, 24), (232, 186, 96)), ((20, 40, 90), (120, 200, 230)), ((30, 70, 40), (230, 220, 150))]
    for i, (c1, c2) in enumerate(palette, 1):
        p = demo_image(src / f"demo_nen_{i}.png", 1600, 1600, f"DEMO {i}", c1, c2)
        ids[f"img{i}"], _ = import_asset(db, home, p, tags="demo", rights_status="owned", holder="Tự tạo bởi phần mềm", evidence="generated:demo")
    ids["music"], _ = import_asset(db, home, tone_wav(src / "demo_nhac.wav"), tags="demo", rights_status="owned", holder="Tự tạo bởi phần mềm", evidence="generated:demo")
    shutil.rmtree(src, ignore_errors=True)  # bản gốc đã nằm trong kho
    return ids


def demo_manifest(ids, aspect="9:16", project_id="demo-quang-cao-tet"):
    return {
        "schema": 1, "project_id": project_id, "pipeline": "product", "title": "Quà Tết trao yêu thương",
        "format": {"aspect": aspect, "fps": 30},
        "scenes": [
            {"id": "s1", "duration_ms": 3000, "visual_asset_id": ids["img1"], "motion": "zoom_in",
             "caption": "Tết này, gửi lời chúc bằng món quà ý nghĩa"},
            {"id": "s2", "duration_ms": 4000, "visual_asset_id": ids["img2"], "motion": "pan_right",
             "caption": "Hộp quà DEMO – ảnh sản phẩm thật sẽ thay vào đây"},
            {"id": "s3", "duration_ms": 4000, "visual_asset_id": ids["img3"], "motion": "zoom_out",
             "caption": "Đóng gói sang trọng, sẵn sàng trao tặng"},
            {"id": "s4", "duration_ms": 4000, "background": "0x7a0e18",
             "caption": "Nhắn tin để được tư vấn"},
        ],
        "music_asset_id": ids["music"],
        "post_caption": "Bản DEMO của AI VIDEO STUDIO PRO. Nội dung và ảnh sản phẩm sẽ do anh Huy duyệt.",
        "cta": "Nhắn tin để được tư vấn.",
        "hashtags": ["YenSaoKhanhHoa", "QuaTet", "DEMO"],
        "budget_vnd": 0,
    }
