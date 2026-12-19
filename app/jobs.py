"""Hàng đợi bền vững: chạy theo bước, lưu checkpoint, tiếp tục sau khi tắt máy, thử lại có giới hạn."""
import hashlib
import json
import shutil
import time
import traceback
from pathlib import Path

from . import render, qa, __version__
from .assets import sha256_file
from .manifest import validate, resolve_format, ManifestError
from .storage import now

LEASE_S = 120
MAX_ATTEMPTS = 3
EXPORT_FILES = ("video.mp4", "subtitles.srt", "thumbnail.png", "caption.txt", "qa_report.json", "project_manifest.json")


class Cancelled(Exception):
    pass


def idem_key(manifest):
    return hashlib.sha256(json.dumps(manifest, sort_keys=True, ensure_ascii=False).encode()).hexdigest()[:24]


def enqueue(db, home, manifest):
    """Tạo job; cùng nội dung thì trả lại job cũ (chống trùng)."""
    validate(manifest, lambda i: db.one("SELECT 1 FROM assets WHERE id=?", (i,)) is not None)
    key = idem_key(manifest)
    row = db.one("SELECT id FROM jobs WHERE idempotency_key=?", (key,))
    if row:
        return row["id"], False
    pid = manifest["project_id"]
    t = now()
    db.x("INSERT OR IGNORE INTO projects(id,name,pipeline,status,manifest_json,created_at,updated_at) VALUES(?,?,?,?,?,?,?)",
         (pid, manifest.get("title", pid), manifest.get("pipeline", "demo"), "queued",
          json.dumps(manifest, ensure_ascii=False), t, t))
    out = Path(home) / "exports" / f"{pid}-{key[:8]}"
    jid = db.x("INSERT INTO jobs(project_id,idempotency_key,status,created_at,updated_at,output_dir) VALUES(?,?,?,?,?,?)",
               (pid, key, "pending", t, t, str(out)))
    return jid, True


def recover_stale(db):
    """Job 'running' mà hết hạn lease (app bị tắt) -> đưa về pending để chạy tiếp."""
    n = db.conn.execute("UPDATE jobs SET status='pending', updated_at=? WHERE status='running' AND lease_until<?",
                        (now(), now())).rowcount
    db.conn.execute("UPDATE job_steps SET status='pending' WHERE status='running'")
    return n


def _step(db, jid, name, fn, should_cancel):
    row = db.one("SELECT status, output FROM job_steps WHERE job_id=? AND step=?", (jid, name))
    if row and row["status"] == "succeeded" and (not row["output"] or Path(row["output"]).exists()):
        return row["output"]
    if should_cancel():
        raise Cancelled()
    db.x("INSERT INTO job_steps(job_id,step,status,started_at) VALUES(?,?,?,?) "
         "ON CONFLICT(job_id,step) DO UPDATE SET status='running', started_at=excluded.started_at, error=NULL",
         (jid, name, "running", now()))
    db.x("UPDATE jobs SET lease_until=?, updated_at=? WHERE id=?", (now() + LEASE_S, now(), jid))
    try:
        out = fn()
    except Exception as e:
        db.x("UPDATE job_steps SET status='failed', error=?, finished_at=? WHERE job_id=? AND step=?",
             (str(e)[:2000], now(), jid, name))
        raise
    db.x("UPDATE job_steps SET status='succeeded', output=?, finished_at=? WHERE job_id=? AND step=?",
         (str(out) if out else None, now(), jid, name))
    return out


def run_job(db, home, jid, progress=lambda p, msg: None, should_cancel=lambda: False, font_path=None):
    job = db.one("SELECT * FROM jobs WHERE id=?", (jid,))
    if job["status"] == "succeeded":
        return job["output_dir"]
    manifest = json.loads(db.one("SELECT manifest_json FROM projects WHERE id=?", (job["project_id"],))["manifest_json"])
    attempt = job["attempt"] + 1
    db.x("UPDATE jobs SET status='running', attempt=?, lease_until=?, updated_at=?, error=NULL WHERE id=?",
         (attempt, now() + LEASE_S, now(), jid))
    out = Path(job["output_dir"])
    work = Path(home) / "cache" / f"job{jid}"
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    log = Path(home) / "logs" / f"job{jid}.log"
    w, h, fps = resolve_format(manifest)
    scenes = manifest["scenes"]
    n_steps = len(scenes) + 6
    done = [0]

    def tick(msg):
        done[0] += 1
        db.x("UPDATE jobs SET progress=? WHERE id=?", (done[0] / n_steps, jid))
        progress(done[0] / n_steps, msg)

    try:
        validate(manifest, lambda i: db.one("SELECT 1 FROM assets WHERE id=?", (i,)) is not None)
        segs = []
        for s in scenes:
            key = render.scene_key(s, [w, h, fps], db)
            seg = work / f"scene_{s['id']}_{key}.mp4"
            segs.append(_step(db, jid, f"scene:{s['id']}:{key}",
                              lambda s=s, seg=seg: render.render_scene(db, s, w, h, fps, seg, work, log, font_path),
                              should_cancel))
            tick(f"Đã dựng cảnh {s['id']}")
        joined = _step(db, jid, "concat", lambda: render.concat(segs, work / "joined.mp4", work, log), should_cancel)
        tick("Đã nối cảnh")
        video = _step(db, jid, "finalize", lambda: render.finalize(db, manifest, joined, out / "video.mp4", log), should_cancel)
        tick("Đã chuẩn âm thanh")
        srt = _step(db, jid, "srt", lambda: render.write_srt(manifest, out / "subtitles.srt"), should_cancel)
        _step(db, jid, "caption", lambda: render.write_caption(manifest, out / "caption.txt"), should_cancel)
        tick("Đã tạo phụ đề và caption")
        _step(db, jid, "thumbnail", lambda: render.write_thumbnail(video, manifest, out / "thumbnail.png", work, log, font_path), should_cancel)
        tick("Đã tạo thumbnail")

        def do_qa():
            rep = qa.run_qa(db, manifest, video, srt, w, h, fps)
            p = out / "qa_report.json"
            p.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
            return p
        qa_path = _step(db, jid, "qa", do_qa, should_cancel)
        tick("Đã kiểm định")

        def do_manifest():
            files = {f: sha256_file(out / f) for f in EXPORT_FILES if (out / f).exists() and f != "project_manifest.json"}
            pm = {"engine": f"AI VIDEO STUDIO PRO {__version__}", "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                  "manifest": manifest, "files_sha256": files, "cost_vnd": 0, "approval": {"required": True, "approved": False}}
            p = out / "project_manifest.json"
            p.write_text(json.dumps(pm, ensure_ascii=False, indent=2), encoding="utf-8")
            return p
        _step(db, jid, "package", do_manifest, should_cancel)
        tick("Đã đóng gói")
        rep = json.loads(Path(qa_path).read_text(encoding="utf-8"))
        status = "waiting_review" if rep["technical_pass"] else "failed"
        db.x("UPDATE jobs SET status=?, progress=1, lease_until=NULL, updated_at=?, error=? WHERE id=?",
             (status, now(), None if rep["technical_pass"] else "QA kỹ thuật chưa đạt", jid))
        shutil.rmtree(work, ignore_errors=True) if rep["technical_pass"] else None
        return str(out)
    except Cancelled:
        db.x("UPDATE jobs SET status='canceled', lease_until=NULL, updated_at=? WHERE id=?", (now(), jid))
        raise
    except ManifestError as e:
        db.x("UPDATE jobs SET status='failed', error=?, lease_until=NULL, updated_at=? WHERE id=?", (str(e), now(), jid))
        raise
    except Exception as e:
        retry = attempt < MAX_ATTEMPTS and not isinstance(e, (FileNotFoundError, KeyError, ValueError))
        db.x("UPDATE jobs SET status=?, error=?, lease_until=NULL, updated_at=? WHERE id=?",
             ("pending" if retry else "failed", f"{type(e).__name__}: {e}"[:2000], now(), jid))
        with open(log, "a", encoding="utf-8") as f:
            f.write(traceback.format_exc())
        raise


def run_pending(db, home, progress=lambda jid, p, m: None, font_path=None):
    """Chạy mọi job pending; lỗi job này không chặn job khác."""
    recover_stale(db)
    results = {}
    while True:
        row = db.one("SELECT id FROM jobs WHERE status='pending' AND id NOT IN (%s) ORDER BY id LIMIT 1"
                     % ",".join(str(k) for k in results) if results else
                     "SELECT id FROM jobs WHERE status='pending' ORDER BY id LIMIT 1")
        if not row:
            return results
        jid = row["id"]
        try:
            results[jid] = ("ok", run_job(db, home, jid, lambda p, m: progress(jid, p, m), font_path=font_path))
        except Exception as e:
            results[jid] = ("error", str(e))


def approve(db, jid, reviewer="Anh Huy"):
    """Chỉ người duyệt mới chuyển waiting_review -> succeeded; ghi hash gói xuất."""
    job = db.one("SELECT * FROM jobs WHERE id=?", (jid,))
    if job["status"] != "waiting_review":
        raise ValueError("Chỉ duyệt được job đang chờ duyệt")
    out = Path(job["output_dir"])
    h = sha256_file(out / "video.mp4")
    (out / "approval.json").write_text(json.dumps({"reviewer": reviewer, "video_sha256": h,
                                                    "approved_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())},
                                                   ensure_ascii=False, indent=2), encoding="utf-8")
    db.x("UPDATE jobs SET status='succeeded', updated_at=? WHERE id=?", (now(), jid))
