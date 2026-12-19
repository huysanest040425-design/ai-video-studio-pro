"""Hàng đợi bền vững: nhận việc bằng mã độc quyền (fencing token), nhịp tim độc lập, checkpoint có hash,
tiếp tục sau khi tắt máy, thử lại có giới hạn, duyệt neo hash trong CSDL."""
import hashlib
import json
import os
import shutil
import sqlite3
import threading
import time
import traceback
import uuid
from pathlib import Path

from . import render, qa, __version__
from . import ffmpeg as ff
from .assets import sha256_file, asset_sha, verify_asset, rights_status, AssetError, OK_COMMERCIAL
from .manifest import validate, resolve_format, ManifestError, content_hash, total_ms
from .storage import now, DB
from .textimg import CaptionTooLong

LEASE_S = 60
HB_EVERY = 10
MAX_ATTEMPTS = 3
EXPORT_FILES = ("video.mp4", "subtitles.srt", "thumbnail.png", "caption.txt", "qa_report.json", "project_manifest.json")
PERMANENT = (ManifestError, AssetError, CaptionTooLong, FileNotFoundError, KeyError, ValueError, ff.FFmpegError, ff.FFmpegMissing)
TRANSIENT = (ff.FFmpegTimeout, sqlite3.OperationalError, OSError)


class Cancelled(Exception):
    pass


class NotClaimed(Exception):
    pass


class LostLease(Exception):
    """Tiến trình khác đã nhận lại job (lease hết hạn). Dừng ngay, không ghi gì thêm."""


def asset_ids(m):
    ids = {s.get(k) for s in m["scenes"] for k in ("visual_asset_id", "voice_asset_id")} | {m.get("music_asset_id")}
    return sorted(i for i in ids if i is not None)


def enqueue(db, home, manifest):
    """Tạo job với bản chụp manifest bất biến. Trùng nội dung + tài sản: trả job cũ; job cũ lỗi/hủy thì đưa lại hàng đợi."""
    validate(manifest, lambda i: db.one("SELECT 1 FROM assets WHERE id=?", (i,)) is not None)
    key = content_hash(manifest, [asset_sha(db, i) for i in asset_ids(manifest)])
    snap = json.dumps(manifest, ensure_ascii=False, sort_keys=True)
    pid = manifest["project_id"]
    with db.tx() as c:
        row = c.execute("SELECT id, status FROM jobs WHERE idempotency_key=?", (key,)).fetchone()
        if row:
            if row["status"] in ("failed", "canceled"):
                c.execute("UPDATE jobs SET status='pending', attempt=0, error=NULL, worker_id=NULL, next_try_at=0, "
                          "lease_until=NULL, updated_at=? WHERE id=?", (now(), row["id"]))
                return row["id"], True
            return row["id"], False
        t = now()
        c.execute("INSERT INTO projects(id,name,pipeline,status,manifest_json,created_at,updated_at) VALUES(?,?,?,?,?,?,?) "
                  "ON CONFLICT(id) DO UPDATE SET name=excluded.name, manifest_json=excluded.manifest_json, updated_at=excluded.updated_at",
                  (pid, manifest.get("title", pid), manifest.get("pipeline", "demo"), "queued", snap, t, t))
        jid = c.execute("INSERT INTO jobs(project_id,idempotency_key,status,created_at,updated_at,manifest_json,manifest_hash) "
                        "VALUES(?,?,?,?,?,?,?)", (pid, key, "pending", t, t, snap, key)).lastrowid
        out = (Path(home) / "exports" / f"job{jid:05d}-{key[:8]}").resolve()
        c.execute("UPDATE jobs SET output_dir=? WHERE id=?", (str(out), jid))
    return jid, True


def recover_stale(db):
    """Job 'running' hết lease (tiến trình chết) -> chờ chạy lại; đã quá 3 lần thì failed."""
    n = 0
    with db.tx() as c:
        for r in c.execute("SELECT id, attempt FROM jobs WHERE status='running' AND lease_until<?", (now(),)).fetchall():
            n += 1
            if r["attempt"] >= MAX_ATTEMPTS:
                c.execute("UPDATE jobs SET status='failed', worker_id=NULL, error='Dừng bất thường quá 3 lần', updated_at=? WHERE id=?",
                          (now(), r["id"]))
            else:
                c.execute("UPDATE jobs SET status='pending', worker_id=NULL, next_try_at=?, updated_at=? WHERE id=?",
                          (now() + min(30, 2 ** r["attempt"]), now(), r["id"]))
            c.execute("UPDATE job_steps SET status='pending' WHERE job_id=? AND status='running'", (r["id"],))
    return n


def claim(db, jid):
    """Nhận job nguyên tử; trả token độc quyền hoặc None."""
    token = f"{os.getpid()}-{uuid.uuid4().hex}"
    with db.tx() as c:
        n = c.execute("UPDATE jobs SET status='running', worker_id=?, attempt=attempt+1, lease_until=?, updated_at=?, error=NULL "
                      "WHERE id=? AND status='pending' AND COALESCE(next_try_at,0)<=? AND attempt<?",
                      (token, now() + LEASE_S, now(), jid, now(), MAX_ATTEMPTS)).rowcount
    return token if n == 1 else None


def _guard(c, jid, token):
    r = c.execute("SELECT 1 FROM jobs WHERE id=? AND worker_id=? AND status='running'", (jid, token)).fetchone()
    if not r:
        raise LostLease(f"job {jid}")


class _Heartbeat(threading.Thread):
    """Gia hạn lease độc lập với công việc đang chạy (kể cả QA dài). Mất quyền -> đặt cờ lost."""
    def __init__(self, db_path, jid, token):
        super().__init__(daemon=True)
        self.db_path, self.jid, self.token = db_path, jid, token
        self.stop_ev, self.lost = threading.Event(), threading.Event()

    def run(self):
        db = DB(self.db_path)
        try:
            while not self.stop_ev.wait(HB_EVERY):
                n = db.conn.execute("UPDATE jobs SET lease_until=?, updated_at=? WHERE id=? AND worker_id=? AND status='running'",
                                    (now() + LEASE_S, now(), self.jid, self.token)).rowcount
                if n != 1:
                    self.lost.set()
                    return
        finally:
            db.close()


class _Runner:
    def __init__(self, db, jid, token, cancel):
        self.db, self.jid, self.token, self.cancel = db, jid, token, cancel
        self.dirty = False  # một bước đã chạy lại -> các bước sau không dùng lại kết quả cũ

    def step(self, name, fn):
        db, jid = self.db, self.jid
        row = db.one("SELECT status, output, output_sha256 FROM job_steps WHERE job_id=? AND step=?", (jid, name))
        if (not self.dirty and row and row["status"] == "succeeded" and row["output"]
                and Path(row["output"]).is_file() and sha256_file(row["output"]) == row["output_sha256"]):
            return row["output"]
        if self.cancel():
            raise Cancelled()
        self.dirty = True
        with db.tx() as c:
            _guard(c, jid, self.token)
            c.execute("INSERT INTO job_steps(job_id,step,status,started_at) VALUES(?,?,?,?) "
                      "ON CONFLICT(job_id,step) DO UPDATE SET status='running', started_at=excluded.started_at, error=NULL",
                      (jid, name, "running", now()))
        try:
            out = fn()
        except Exception as e:
            try:
                with db.tx() as c:
                    _guard(c, jid, self.token)
                    c.execute("UPDATE job_steps SET status='failed', error=?, finished_at=? WHERE job_id=? AND step=?",
                              (str(e)[:2000], now(), jid, name))
            except LostLease:
                pass
            raise
        with db.tx() as c:
            _guard(c, jid, self.token)
            c.execute("UPDATE job_steps SET status='succeeded', output=?, output_sha256=?, finished_at=? WHERE job_id=? AND step=?",
                      (str(out), sha256_file(out), now(), jid, name))
        return str(out)


def rules_hash(db, home, manifest):
    """Thay đổi danh sách câu được duyệt hoặc quyền tài sản -> QA phải chạy lại."""
    h = hashlib.sha256(qa.RULES_VERSION.encode())
    p = Path(home) / "config" / "approved_claims.json"
    h.update(p.read_bytes() if p.is_file() else b"-")
    for i in asset_ids(manifest):
        h.update(f"{i}:{rights_status(db, i)}".encode())
    return h.hexdigest()[:12]


def run_job(db, home, jid, progress=lambda p, msg: None, should_cancel=lambda: False, font_path=None):
    token = claim(db, jid)
    if not token:
        raise NotClaimed(f"Job {jid} không ở trạng thái chờ, chưa tới giờ thử lại, hoặc đã có tiến trình khác nhận")
    hb = _Heartbeat(db.path, jid, token)
    hb.start()
    cancel = lambda: should_cancel() or hb.lost.is_set()
    log = Path(home) / "logs" / f"job{jid:05d}.log"
    try:
        job = db.one("SELECT * FROM jobs WHERE id=?", (jid,))
        if not job["manifest_json"]:
            raise ManifestError("Job thiếu bản chụp manifest (CSDL cũ)")
        manifest = json.loads(job["manifest_json"])
        out = Path(job["output_dir"]).resolve()
        exports = (Path(home) / "exports").resolve()
        out.relative_to(exports)  # chặn thư mục xuất nằm ngoài kho
        work = (Path(home) / "cache" / f"job{jid:05d}-a{job['attempt']}").resolve()
        out.mkdir(parents=True, exist_ok=True)
        work.mkdir(parents=True, exist_ok=True)
        w, h, fps = resolve_format(manifest)
        scenes = manifest["scenes"]
        n_steps = len(scenes) + 6
        done = [0]
        timeout = max(120, int(total_ms(manifest) / 1000 * 20))
        ctl = render.Ctl(cancel, lambda: None, timeout)
        R = _Runner(db, jid, token, cancel)

        def tick(msg):
            done[0] += 1
            db.x("UPDATE jobs SET progress=? WHERE id=? AND worker_id=?", (done[0] / n_steps, jid, token))
            progress(done[0] / n_steps, msg)

        validate(manifest, lambda i: db.one("SELECT 1 FROM assets WHERE id=?", (i,)) is not None)
        segs = []
        for s in scenes:
            k = render.scene_key(s, [w, h, fps], db)
            seg = work / f"scene_{s['id']}_{k}.mp4"
            segs.append(R.step(f"scene:{s['id']}:{k}", lambda s=s, seg=seg: render.render_scene(db, s, w, h, fps, seg, work, log, font_path, ctl)))
            tick(f"Đã dựng cảnh {s['id']}")
        seg_dir = work
        local = []
        for sp in segs:  # đoạn từ lần thử trước: sao vào thư mục lần này để nối bằng tên nội bộ
            sp = Path(sp)
            if sp.parent.resolve() != seg_dir:
                dst = seg_dir / sp.name
                if not dst.exists():
                    shutil.copy2(sp, dst)
                sp = dst
            local.append(sp)
        joined = R.step("concat", lambda: render.concat(local, work / "joined.mp4", work, log, ctl))
        tick("Đã nối cảnh")
        video = R.step("finalize", lambda: render.finalize(db, manifest, joined, out / "video.mp4", log, ctl))
        tick("Đã chuẩn âm thanh")
        srt = R.step("srt", lambda: render.write_srt(manifest, out / "subtitles.srt"))
        R.step("caption", lambda: render.write_caption(manifest, out / "caption.txt"))
        tick("Đã tạo phụ đề và caption")
        R.step("thumbnail", lambda: render.write_thumbnail(video, manifest, out / "thumbnail.png", work, log, font_path, ctl))
        tick("Đã tạo thumbnail")
        rh = rules_hash(db, home, manifest)

        def do_qa():
            rep = qa.run_qa(db, manifest, video, srt, w, h, fps, home, caption_file=out / "caption.txt", should_cancel=cancel)
            rep["rules_hash"] = rh
            p = out / "qa_report.json"
            p.write_text(json.dumps(rep, ensure_ascii=False, indent=2), encoding="utf-8")
            return p
        qa_path = R.step(f"qa:{rh}", do_qa)
        tick("Đã kiểm định")

        def do_manifest():
            files = {f: sha256_file(out / f) for f in EXPORT_FILES if f != "project_manifest.json"}
            pm = {"engine": f"AI VIDEO STUDIO PRO {__version__}", "job_id": jid, "manifest_hash": job["manifest_hash"],
                  "created_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "manifest": manifest,
                  "asset_sha256": {str(i): asset_sha(db, i) for i in asset_ids(manifest)},
                  "files_sha256": files, "rules_hash": rh, "cost_vnd": 0}
            p = out / "project_manifest.json"
            p.write_text(json.dumps(pm, ensure_ascii=False, indent=2), encoding="utf-8")
            return p
        R.step("package", do_manifest)
        tick("Đã đóng gói")
        rep = json.loads(Path(qa_path).read_text(encoding="utf-8"))
        pkg = json.dumps(package_hash(out), sort_keys=True)
        status = "waiting_review" if rep["technical_pass"] else "failed"
        with db.tx() as c:
            _guard(c, jid, token)
            c.execute("UPDATE jobs SET status=?, progress=1, lease_until=NULL, worker_id=NULL, updated_at=?, error=?, "
                      "package_json=?, rules_hash=?, approvals_json=NULL WHERE id=?",
                      (status, now(), None if rep["technical_pass"] else "QA kỹ thuật chưa đạt: " + "; ".join(
                          c2["name"] for c2 in rep["checks"] if c2["status"] == "FAIL"), pkg, rh, jid))
        if rep["technical_pass"]:
            for d in (Path(home) / "cache").glob(f"job{jid:05d}-a*"):
                shutil.rmtree(d, ignore_errors=True)
        return str(out)
    except LostLease:
        raise
    except (Cancelled, ff.FFmpegCancelled):
        if hb.lost.is_set():
            raise LostLease(f"job {jid}")
        db.x("UPDATE jobs SET status='canceled', lease_until=NULL, worker_id=NULL, updated_at=? WHERE id=? AND worker_id=?",
             (now(), jid, token))
        raise Cancelled()
    except Exception as e:
        transient = isinstance(e, TRANSIENT) and not isinstance(e, PERMANENT)
        row = db.one("SELECT attempt FROM jobs WHERE id=?", (jid,))
        retry = transient and row["attempt"] < MAX_ATTEMPTS
        db.x("UPDATE jobs SET status=?, error=?, lease_until=NULL, worker_id=NULL, next_try_at=?, updated_at=? WHERE id=? AND worker_id=?",
             ("pending" if retry else "failed", f"{type(e).__name__}: {e}"[:2000],
              now() + min(30, 2 ** row["attempt"]) if retry else 0, now(), jid, token))
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a", encoding="utf-8") as f:
            f.write(traceback.format_exc())
        raise
    finally:
        hb.stop_ev.set()
        hb.join(5)


def run_pending(db, home, progress=lambda jid, p, m: None, font_path=None, wait_backoff=True):
    """Chạy mọi job chờ; lỗi job này không chặn job khác; lỗi tạm thời thử lại tối đa 3 lần có giãn cách."""
    recover_stale(db)
    results = {}
    while True:
        row = db.one("SELECT id, next_try_at FROM jobs WHERE status='pending' ORDER BY COALESCE(next_try_at,0), id LIMIT 1")
        if not row:
            return results
        wait = (row["next_try_at"] or 0) - now()
        if wait > 0:
            if not wait_backoff:
                return results
            time.sleep(min(30, wait))
            continue
        jid = row["id"]
        try:
            results[jid] = ("ok", run_job(db, home, jid, lambda p, m: progress(jid, p, m), font_path=font_path))
        except NotClaimed:
            time.sleep(0.2)
            continue
        except Exception as e:
            results[jid] = ("error", f"{type(e).__name__}: {e}")


def package_hash(out):
    return {f: sha256_file(Path(out) / f) for f in EXPORT_FILES if (Path(out) / f).is_file()}


def _check_package(db, job):
    out = Path(job["output_dir"])
    stored = json.loads(job["package_json"] or "{}")
    if set(stored) != set(EXPORT_FILES):
        raise ValueError("Gói xuất thiếu tệp hoặc chưa được ghi nhận")
    cur = package_hash(out)
    for f, h in stored.items():
        if cur.get(f) != h:
            raise ValueError(f"Tệp {f} đã bị thay đổi sau khi dựng; dựng lại trước khi duyệt")
    return out, cur


def approve(db, jid, reviewer, kind="technical", confirm=False, home=None):
    """Duyệt có xác nhận. technical = nội bộ; commercial = đăng/bán, kiểm lại quyền, tài sản, cụm từ tại thời điểm duyệt."""
    if not confirm:
        raise ValueError("Cần xác nhận duyệt (confirm=True / --xac-nhan)")
    if not isinstance(reviewer, str) or not reviewer.strip():
        raise ValueError("Cần tên người duyệt")
    if kind not in ("technical", "commercial"):
        raise ValueError("kind phải là technical hoặc commercial")
    from .paths import data_home
    home = home or data_home()
    job = db.one("SELECT * FROM jobs WHERE id=?", (jid,))
    if not job or job["status"] not in ("waiting_review", "succeeded"):
        raise ValueError("Chỉ duyệt được video đã qua kiểm định kỹ thuật")
    out, cur = _check_package(db, job)
    rep = json.loads((out / "qa_report.json").read_text(encoding="utf-8"))
    if not rep["technical_pass"]:
        raise ValueError("QA kỹ thuật chưa đạt")
    manifest = json.loads(job["manifest_json"])
    for i in asset_ids(manifest):
        verify_asset(db, i)
    if kind == "commercial":
        bad = [f"tài sản {i}: quyền '{rights_status(db, i)}'" for i in asset_ids(manifest) if rights_status(db, i) not in OK_COMMERCIAL]
        hits = qa.scan_claims(qa.content_texts(manifest, out / "caption.txt"), qa.load_approved_claims(home))
        if bad or hits:
            raise ValueError("Chưa đủ điều kiện thương mại: " + "; ".join(bad + [f"{h['label']}: '{h['text']}'" for h in hits]))
    rec = {"kind": kind, "reviewer": reviewer.strip(), "package_sha256": cur, "rules_hash": rules_hash(db, home, manifest),
           "approved_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
    with db.tx() as c:
        j = c.execute("SELECT approvals_json, package_json FROM jobs WHERE id=?", (jid,)).fetchone()
        if json.loads(j["package_json"]) != cur:
            raise ValueError("Gói đổi trong lúc duyệt")
        apps = json.loads(j["approvals_json"] or "[]") + [rec]
        c.execute("UPDATE jobs SET approvals_json=?, status='succeeded', updated_at=? WHERE id=?", (json.dumps(apps, ensure_ascii=False), now(), jid))
    (out / "approval.json").write_text(json.dumps({"approvals": apps}, ensure_ascii=False, indent=2), encoding="utf-8")
    return rec


def verify_approval(db, jid, kind="commercial"):
    """True nếu CSDL có bản duyệt loại này, gói không đổi và (với thương mại) quyền tài sản vẫn hợp lệ."""
    job = db.one("SELECT * FROM jobs WHERE id=?", (jid,))
    try:
        _, cur = _check_package(db, job)
    except ValueError:
        return False
    apps = [a for a in json.loads(job["approvals_json"] or "[]") if a["kind"] == kind and a["package_sha256"] == cur]
    if not apps:
        return False
    if kind == "commercial":
        m = json.loads(job["manifest_json"])
        if any(rights_status(db, i) not in OK_COMMERCIAL for i in asset_ids(m)):
            return False
    return True
