"""Dựng video từ manifest bằng FFmpeg: từng cảnh -> nối -> nhạc/chuẩn âm lượng -> xuất gói."""
import hashlib
import json
from pathlib import Path

from . import ffmpeg as ff
from . import textimg
from .assets import asset_path, kind_of
from .manifest import resolve_format, total_ms

VCODEC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "20", "-pix_fmt", "yuv420p", "-profile:v", "high"]
ACODEC = ["-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2"]


def _motion_filter(motion, w, h, dur_s, fps):
    """Chuyển động nhẹ cho ảnh tĩnh, dùng scale+crop theo thời gian (nhanh hơn zoompan)."""
    base = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1"
    if motion in (None, "none"):
        return base
    z = 0.12
    if motion == "zoom_in":
        sc = f"1+{z}*t/{dur_s}"
    elif motion == "zoom_out":
        sc = f"{1 + z}-{z}*t/{dur_s}"
    else:
        sc = f"{1 + z}"
    pre = (f"scale={int(w * (1 + z)) // 2 * 2}:{int(h * (1 + z)) // 2 * 2}:force_original_aspect_ratio=increase,"
           f"crop={int(w * (1 + z)) // 2 * 2}:{int(h * (1 + z)) // 2 * 2}")
    if motion in ("zoom_in", "zoom_out"):
        return (f"{pre},scale=w='trunc({w}*({sc})/2)*2':h='trunc({h}*({sc})/2)*2':eval=frame,"
                f"crop={w}:{h}:(iw-{w})/2:(ih-{h})/2,setsar=1")
    x = f"(iw-{w})*t/{dur_s}" if motion == "pan_right" else f"(iw-{w})*(1-t/{dur_s})"
    return f"{pre},crop={w}:{h}:'{x}':(ih-{h})/2,setsar=1"


def scene_key(scene, fmt, db):
    """Khóa cache: nội dung cảnh + hash tài sản + định dạng + phiên bản engine."""
    h = hashlib.sha256()
    h.update(json.dumps({"s": scene, "f": fmt, "engine": 1}, sort_keys=True, ensure_ascii=False).encode())
    for k in ("visual_asset_id", "voice_asset_id"):
        if scene.get(k) is not None:
            h.update(db.one("SELECT sha256 FROM assets WHERE id=?", (scene[k],))["sha256"].encode())
    return h.hexdigest()[:16]


def render_scene(db, scene, w, h, fps, out_path, work, log_path, font_path=None):
    dur = scene["duration_ms"] / 1000.0
    ov = textimg.caption_overlay(scene.get("caption", ""), w, h, work / f"cap_{scene['id']}.png", font_path)
    args = []
    vis = scene.get("visual_asset_id")
    if vis is not None:
        src = asset_path(db, vis)
        k = kind_of(src)
        if k == "image":
            args += ["-loop", "1", "-framerate", str(fps), "-t", f"{dur:.3f}", "-i", str(src)]
            vf = _motion_filter(scene.get("motion", "none"), w, h, dur, fps)
        elif k == "video":
            args += ["-stream_loop", "-1", "-t", f"{dur:.3f}", "-i", str(src)]
            vf = f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1,fps={fps}"
        else:
            raise ValueError(f"Cảnh {scene['id']}: tài sản hình không phải ảnh/video")
    else:
        color = scene.get("background", "0x1a1a2e")
        args += ["-f", "lavfi", "-t", f"{dur:.3f}", "-i", f"color=c={color}:s={w}x{h}:r={fps}"]
        vf = "setsar=1"
    args += ["-loop", "1", "-framerate", str(fps), "-t", f"{dur:.3f}", "-i", str(ov)]
    voice = scene.get("voice_asset_id")
    if voice is not None:
        args += ["-i", str(asset_path(db, voice))]
        af = f"[2:a]aresample=48000,aformat=channel_layouts=stereo,apad,atrim=0:{dur:.3f}[a]"
    else:
        args += ["-f", "lavfi", "-t", f"{dur:.3f}", "-i", "anullsrc=r=48000:cl=stereo"]
        af = f"[2:a]atrim=0:{dur:.3f}[a]"
    fc = (f"[0:v]{vf},fps={fps},format=yuv420p,trim=duration={dur:.3f},setpts=PTS-STARTPTS[bg];"
          f"[bg][1:v]overlay=0:0:format=auto,format=yuv420p[v];{af}")
    tmp = out_path.with_name(out_path.stem + ".part.mp4")
    ff.run(args + ["-filter_complex", fc, "-map", "[v]", "-map", "[a]", "-r", str(fps),
                   *VCODEC, *ACODEC, "-t", f"{dur:.3f}", "-movflags", "+faststart", str(tmp)], log_path)
    tmp.replace(out_path)
    return out_path


def concat(segments, out_path, work, log_path):
    lst = work / "concat.txt"
    lst.write_text("".join(f"file '{Path(s).resolve().as_posix()}'\n" for s in segments), encoding="utf-8")
    tmp = out_path.with_name(out_path.stem + ".part.mp4")
    ff.run(["-f", "concat", "-safe", "0", "-i", str(lst), "-c:v", "copy", *ACODEC, str(tmp)], log_path)
    tmp.replace(out_path)
    return out_path


def finalize(db, manifest, joined, out_path, log_path):
    """Trộn nhạc nền (nếu có) và chuẩn âm lượng -14 LUFS, đỉnh -1.5 dBTP."""
    args = ["-i", str(joined)]
    music = manifest.get("music_asset_id")
    norm = "loudnorm=I=-14:TP=-1.5:LRA=11"
    if music is not None:
        args += ["-stream_loop", "-1", "-i", str(asset_path(db, music))]
        vol = float(manifest.get("music_volume", 0.18))
        fc = (f"[1:a]aresample=48000,aformat=channel_layouts=stereo,volume={vol}[m];"
              f"[0:a][m]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,{norm}[a]")
    elif any(s.get("voice_asset_id") is not None for s in manifest["scenes"]):
        fc = f"[0:a]{norm}[a]"
    else:
        # chỉ có khoảng lặng: loudnorm trên tín hiệu 0 sinh NaN, nên giữ nguyên
        fc = "[0:a]anull[a]"
    tmp = out_path.with_name(out_path.stem + ".part.mp4")
    ff.run(args + ["-filter_complex", fc, "-map", "0:v", "-map", "[a]", "-c:v", "copy", *ACODEC,
                   "-t", f"{total_ms(manifest) / 1000:.3f}", "-movflags", "+faststart", str(tmp)], log_path)
    tmp.replace(out_path)
    return out_path


def _ts(ms):
    h, ms = divmod(int(ms), 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


def write_srt(manifest, path):
    t, n, out = 0, 0, []
    for s in manifest["scenes"]:
        d = s["duration_ms"]
        if s.get("caption"):
            n += 1
            out.append(f"{n}\n{_ts(t)} --> {_ts(t + d - 1)}\n{s['caption']}\n")
        t += d
    Path(path).write_text("\n".join(out), encoding="utf-8")
    return path


def write_thumbnail(video, manifest, path, work, log_path, font_path=None):
    frame = work / "thumb_frame.png"
    at = min(1.0, total_ms(manifest) / 2000)
    ff.run(["-ss", f"{at:.2f}", "-i", str(video), "-frames:v", "1", str(frame)], log_path)
    return textimg.thumbnail(frame, manifest.get("title", ""), path, font_path)


def write_caption(manifest, path):
    lines = [manifest.get("title", "").strip()]
    if manifest.get("post_caption"):
        lines.append(manifest["post_caption"].strip())
    if manifest.get("cta"):
        lines.append(manifest["cta"].strip())
    tags = manifest.get("hashtags") or []
    if tags:
        lines.append(" ".join(t if t.startswith("#") else "#" + t for t in tags))
    if manifest.get("ai_disclosure", True):
        lines.append("(Video có sử dụng công cụ AI)")
    Path(path).write_text("\n\n".join(l for l in lines if l) + "\n", encoding="utf-8")
    return path
