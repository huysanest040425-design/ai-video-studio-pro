"""Hàng đợi bền vững: nhận việc nguyên tử, nhịp tim, checkpoint có hash, tiếp tục sau khi tắt máy, thử lại có giới hạn."""
import json
import os
import shutil
import sqlite3
import time
import traceback
import uuid
from pathlib import Path

from . import render, qa, __version__
from . import ffmpeg as ff
from .assets import sha256_file, asset_sha, AssetError
from .manifest import validate, resolve_format, ManifestError, content_hash, total_ms
from .storage import now
from .textimg import CaptionTooLong

LEASE_S = 60
MAX_ATTEMPTS = 3
EXPORT_FILES = ("video.mp4", "subtitles.srt", "thumbnail.png", "caption.txt", "qa_report.json", "project_manifest.json")
WORKER_ID = f"{os.getpid()}-{uuid.uuid4().hex[:8]}"
PERMANENT = (ManifestError, AssetError, CaptionTooLong, FileNotFoundError, KeyError, ValueError, ff.FFmpegError, ff.FFmpegMissing)
TRANSIENT = (ff.FFmpegTimeout, sqlite3.OperationalError, OSError)


class Cancelled(Exception):
    pass


class NotClaimed(Exception):
    pass


def _asset_ids(m):
    ids = {s.get(k) for s in m["scenes"] for k in ("visual_asset_id", "voice_asset_id")} | {m.get("music_asset_id")}
    return sorted(i for i in ids if i is not None)


def enqueue(db, home, manifest):
    """Tạo job với bản chụp manifest bất biến. Trùng nội dung + trùng tài sản thì trả job cũ."""
    validate(manifest, lambda i: db.one("SELECT 1 FROM assets WHERE id=?", (i,)) is not None)
    key = content_hash(manifest, [asset_sha(db, i) for i in _asset_ids(manifest)])
    snap = json.dumps(manifest, ensure_ascii=False, sort_keys=True)
    pid = manifest["project_id"]
    with db.tx() as c:
        row = c.execute("SELECT id FROM jobs WHERE idempotency_key=?", (key,)).fetchone()
        if row:
            return row["id"], False
        t = now()
        c.execute("INSERT INTO projects(id,name,pipeline,status,manifest_json,created_at,updated_at) VALUES(?,?,?,?,?,?,?) "
                  "ON CONFLICT(id) DO UPDATE SET name=excluded.name, manifest_json=excluded.manifest_json, updated_at=excluded.updated_at",
                  (pid, manifest.get("title", pid), manifest.get("pipeline", "demo"), "queued", snap, t, t))
        cur = c.execute("INSERT INTO jobs(project_id,idempotency_key,status,created_at,updated_at,manifest_json,manifest_hash) "
                        "VALUES(?,?,?,?,?,?,?)", (pid, key, "pending", t, t, snap, key))
        jid = cur.lastrowid
        out = Path(home) / "exports" / f"job{jid:05d}-{key[:8]}"
        c.execute("UPDATE jobs SET output_dir=? WHERE id=?", (str(out), jid))
    return jid, True


def recover_stale(db):
    """Job 'running' hết lease (app/worker chết) -> pending; chỉ đụng các job đó."""
    with db.tx() as c:
        stale = [r["id"] for r in c.execute("SELECT id FROM jobs WHERE status='running' AND lease_until<?", (now(),))]
        for jid in stale:
            c.execute("UPDATE jobs SET status='pending', worker_id=NULL, updated_at=? WHERE id=?", (now(), jid))
            c.execute("UPDATE job_steps SET status='pending' WHERE job_id=? AND status='running'", (jid,))
    return len(stale)


def claim(db, jid, worker=WORKER_ID):
    with db.tx() as c:
        n = c.execute("UPDATE jobs SET status='running', worker_id=?, attempt=attempt+1, lease_until=?, updated_at=?, error=NULL "
                      "WHERE id=? AND status='pending'", (worker, now() + LEASE_S, now(), jid)).rowcount
    return n == 1


def _heartbeat(db, jid, worker):
    db.x("UPDATE jobs SET lease_until=?, updated_at=? WHERE id=? AND worker_id=? AND status='running'",
         (now() + LEASE_S, now(), jid, worker))


class _Runner:
    def __init__(self, db, jid, worker, should_cancel):
        self.db, self.jid, self.worker, self.should_cancel = db, jid, worker, should_cancel
        self.dirty = False  # một bước đã chạy lại -> các bước sau không được dùng lại kết quả cũ

    def step(self, name, fn):
        db, jid = self.db, self.jid
        row = db.one("SELECT status, output, output_sha256 FROM job_steps WHERE job_id=? AND step=?", (jid, name))
        if (not self.dirty and row and row["status"] == "succeeded" and row["output"]
                and Path(row["output"]).is_file() and sha256_file(row["output"]) == row["output_sha256"]):
            return row["output"]
        if self.should_cancel():
            raise Cancelled()
        self.dirty = True
        db.x("INSERT INTO job_steps(job_id,step,status,started_at) VALUES(?,?,?,?) "
             "ON CONFLICT(job_id,step) DO UPDATE SET status='running', started_at=excluded.started_at, error=NULL",
             (jid, name, "running", now()))
        _heartbeat(db, jid, self.worker)
        try:
            out = fn()
        except Exception as e:
            db.x("UPDATE job_steps SET status='failed', error=?, finished_at=? WHERE job_id=? AND step=?",
                 (str(e)[:2000], now(), jid, name))
            raise
        db.x("UPDATE job_steps SET status='succeeded', output=?, output_sha256=?, finished_at=? WHERE job_id=? AND step=?",
             (str(out), sha256_file(out), now(), jid, name))
        return str(out)


def run_job(db, home, jid, progress=lambda p, msg: None, should_cancel=lambda: False, font_path=None, worker=WORKER_ID):
    if not claim(db, jid, worker):
        raise NotClaimed(f"Job {jid} không ở trạng thái chờ hoặc đã có tiến trình khác nhận")
    job = db.one("SELECT * FROM jobs WHERE id=?", (jid,))
    manifest = json.loads(job["manifest_json"])
    out = Path(job["output_dir"])
    work = Path(home) / "cache" / f"job{jid:05d}"
    log = Path(home) / "logs" / f"job{jid:05d}.log"
    out.mkdir(parents=True, exist_ok=True)
    work.mkdir(parents=True, exist_ok=True)
    w, h, fps = resolve_format(manifest)
    scenes = manifest["scenes"]
    n_steps = len(scenes) + 6
    done = [0]
    cancel = lambda: should_cancel()
    timeout = max(120, int(total_ms(manifest) / 1000 * 20))
    ctl = render.Ctl(cancel, lambda: _heartbeat(db, jid, worker), timeout)
    R = _Runner(db, jid, worker, cancel)

    def tick(msg):
        done[0] += 1
        db.x("UPDATE jobs SET progress=? WHERE id=?", (done[0] / n_steps, jid))
        progress(done[0] / n_steps, msg)

    try:
        validate(manifest, lambda i: db.one("SELECT 1 FROM assets WHERE id=?", (i,)) is not None)
        segs = []
        for s in scenes:
            k = render.scene_key(s, [w, h, fps], db)
            seg = work / f"scene_{s['id']}_{k}.mp4"
            segs.append(R.step(f"scene:{s['id']}:{k}", lambda s=s, seg=seg: render.render_scene(db, s, w, h, fps, seg, work, log, font_path, ctl)))
            tick(f"Đã dựng cảnh {s['id']}")
        joined = R.step("concat", lambda: render.concat(segs, work / "joined.mp4", work, log, ctl))
        tick("Đã nối cảnh")
        video = R.step("finalize", lambda: render.finalize(db, manifest, joined, out / "video.mp4", log, ctl))
        tick("Đã chuẩn âm thanh")
        srt = R.step("srt", lambda: render.write_srt(manifest, out / "subtitles.srt"))
        R.step("caption", lambda: render.write_caption(manifest, out / "caption.txt"))
        tick("Đã tạo phụ đề và caption")
        R.step("thumbnail", lambda: render.write_thumbnail(video, manifest, out / "thumbnail.png", work, log, font_path, ctl))
        tick("Đã tạo thumbnail")

        def do_qa():
            rep = qa.run_qa(db, manifest, video, srt, w, h, fps, home)
            p = out / "qa_report.json"
            p.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
            return p
        qa_path = R.step("qa", do_qa)
        tick("Đã kiểm định")

        def do_manifest():
            files = {f: sha256_file(out / f) for f in EXPORT_FILES if f != "project_manifest.json"}
            pm = {"engine": f"AI VIDEO STUDIO PRO {__version__}", "job_id": jid, "manifest_hash": job["manifest_hash"],
                  "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "manifest": manifest,
                  "files_sha256": files, "cost_vnd": 0}
            p = out / "project_manifest.json"
            p.write_text(json.dumps(pm, ensure_ascii=False, indent=2), encoding="utf-8")
            return p
        R.step("package", do_manifest)
        tick("Đã đóng gói")
        rep = json.loads(Path(qa_path).read_text(encoding="utf-8"))
        status = "waiting_review" if rep["technical_pass"] else "failed"
        db.x("UPDATE jobs SET status=?, progress=1, lease_until=NULL, worker_id=NULL, updated_at=?, error=? WHERE id=?",
             (status, now(), None if rep["technical_pass"] else "QA kỹ thuật chưa đạt: " + "; ".join(
                 c["name"] for c in rep["checks"] if c["status"] == "FAIL"), jid))
        if rep["technical_pass"]:
            shutil.rmtree(work, ignore_errors=True)
        return str(out)
    except (Cancelled, ff.FFmpegCancelled):
        db.x("UPDATE jobs SET status='canceled', lease_until=NULL, worker_id=NULL, updated_at=? WHERE id=?", (now(), jid))
        raise Cancelled()
    except Exception as e:
        transient = isinstance(e, TRANSIENT) and not isinstance(e, PERMANENT)
        attempt = db.one("SELECT attempt FROM jobs WHERE id=?", (jid,))["attempt"]
        retry = transient and attempt < MAX_ATTEMPTS
        db.x("UPDATE jobs SET status=?, error=?, lease_until=NULL, worker_id=NULL, next_try_at=?, updated_at=? WHERE id=?",
             ("pending" if retry else "failed", f"{type(e).__name__}: {e}"[:2000],
              now() + min(30, 2 ** attempt) if retry else 0, now(), jid))
        with open(log, "a", encoding="utf-8") as f:
            f.write(traceback.format_exc())
        raise


def run_pending(db, home, progress=lambda jid, p, m: None, font_path=None, wait_backoff=True):
    """Chạy mọi job chờ; lỗi job này không chặn job khác; lỗi tạm thời thử lại tối đa 3 lần có giãn cách."""
    recover_stale(db)
    results = {}
    while True:
        row = db.one("SELECT id, next_try_at FROM jobs WHERE status='pending' ORDER BY next_try_at, id LIMIT 1")
        if not row:
            return results
        if row["next_try_at"] and row["next_try_at"] > now():
            if not wait_backoff:
                return results
            time.sleep(min(30, row["next_try_at"] - now()))
        jid = row["id"]
        try:
            results[jid] = ("ok", run_job(db, home, jid, lambda p, m: progress(jid, p, m), font_path=font_path))
        except NotClaimed:
            continue
        except Exception as e:
            results[jid] = ("error", f"{type(e).__name__}: {e}")


def package_hash(out):
    files = sorted(f for f in EXPORT_FILES if (Path(out) / f).is_file())
    return {f: sha256_file(Path(out) / f) for f in files}


def approve(db, jid, reviewer, kind="technical", confirm=False):
    """Duyệt có xác nhận. kind='technical' (nội bộ) hoặc 'commercial' (đăng/bán): commercial cần quyền và nội dung sạch."""
    if not confirm:
        raise ValueError("Cần xác nhận duyệt (confirm=True / --xac-nhan)")
    if not reviewer or not reviewer.strip():
        raise ValueError("Cần tên người duyệt")
    job = db.one("SELECT * FROM jobs WHERE id=?", (jid,))
    if not job or job["status"] not in ("waiting_review", "succeeded"):
        raise ValueError("Chỉ duyệt được video đã qua kiểm định kỹ thuật")
    out = Path(job["output_dir"])
    pm = json.loads((out / "project_manifest.json").read_text(encoding="utf-8"))
    current = package_hash(out)
    for f, h in pm["files_sha256"].items():
        if current.get(f) != h:
            raise ValueError(f"Tệp {f} đã bị thay đổi sau khi dựng; dựng lại trước khi duyệt")
    rep = json.loads((out / "qa_report.json").read_text(encoding="utf-8"))
    if not rep["technical_pass"]:
        raise ValueError("QA kỹ thuật chưa đạt")
    if kind == "commercial" and not rep["commercial_ok"]:
        why = "; ".join(rep.get("rights_issues", [])) or "nội dung có cụm từ chưa duyệt"
        raise ValueError("Chưa đủ điều kiện thương mại: " + why)
    if kind not in ("technical", "commercial"):
        raise ValueError("kind phải là technical hoặc commercial")
    rec_path = out / "approval.json"
    rec = json.loads(rec_path.read_text(encoding="utf-8")) if rec_path.exists() else {"approvals": []}
    rec["approvals"].append({"kind": kind, "reviewer": reviewer.strip(), "package_sha256": current,
                             "approved_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())})
    rec_path.write_text(json.dumps(rec, ensure_ascii=False, indent=2), encoding="utf-8")
    db.x("UPDATE jobs SET status='succeeded', updated_at=? WHERE id=?", (now(), jid))
    return rec


def verify_approval(out, kind="commercial"):
    """True nếu có bản duyệt loại này và gói chưa bị sửa sau khi duyệt."""
    p = Path(out) / "approval.json"
    if not p.exists():
        return False
    cur = package_hash(out)
    return any(a["kind"] == kind and a["package_sha256"] == cur for a in json.loads(p.read_text(encoding="utf-8"))["approvals"])
