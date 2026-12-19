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
from .assets import sha256_file, asset_sha, verify_asset, AssetError, rights_record, commercial_rights_issue, evidence_kind
from .safepath import base_of, safe_dir, is_link, open_append, write_text_replace, UnsafePath
from .manifest import validate, resolve_format, ManifestError, content_hash, total_ms
from .storage import now, DB
from .textimg import CaptionTooLong

LEASE_S = 60
HB_EVERY = 10
MAX_ATTEMPTS = 3
EXPORT_FILES = ("video.mp4", "subtitles.srt", "thumbnail.png", "caption.txt", "qa_report.json", "project_manifest.json")
PERMANENT = (ManifestError, AssetError, UnsafePath, CaptionTooLong, FileNotFoundError, KeyError, ValueError, ff.FFmpegError, ff.FFmpegMissing)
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
    r = c.execute("SELECT 1 FROM jobs WHERE id=? AND worker_id=? AND status='running' AND lease_until>=?",
                  (jid, token, now())).fetchone()
    if not r:
        raise LostLease(f"job {jid}")


def _cas(db, jid, token, set_sql, params=()):
    """Mọi ghi của worker lên job đi qua đây: chỉ có hiệu lực khi còn đúng token, đang chạy và lease chưa hết.
    Không còn quyền -> LostLease, không đổi gì (để recover_stale xử lý)."""
    with db.tx() as c:
        n = c.execute(f"UPDATE jobs SET {set_sql} WHERE id=? AND worker_id=? AND status='running' AND lease_until>=?",
                      (*params, jid, token, now())).rowcount
    if n != 1:
        raise LostLease(f"job {jid}")


class _Heartbeat(threading.Thread):
    """Gia hạn lease độc lập với công việc đang chạy (kể cả QA dài). Mất quyền -> đặt cờ lost."""
    def __init__(self, db_path, jid, token):
        super().__init__(daemon=True)
        self.db_path, self.jid, self.token = db_path, jid, token
        self.stop_ev, self.lost = threading.Event(), threading.Event()

    def run(self):
        try:
            db = DB(self.db_path)
        except Exception:
            self.lost.set()
            return
        try:
            while not self.stop_ev.wait(HB_EVERY):
                n = db.conn.execute("UPDATE jobs SET lease_until=?, updated_at=? WHERE id=? AND worker_id=? AND status='running' "
                                    "AND lease_until>=?", (now() + LEASE_S, now(), self.jid, self.token, now())).rowcount
                if n != 1:
                    self.lost.set()
                    return
        except Exception:
            self.lost.set()  # lỗi CSDL: coi như mất quyền, dừng an toàn
        finally:
            db.close()


class _Runner:
    def __init__(self, db, jid, token, cancel, own_dirs=()):
        self.db, self.jid, self.token, self.cancel = db, jid, token, cancel
        self.own = [Path(d).resolve() for d in own_dirs]
        self.dirty = False  # một bước đã chạy lại -> các bước sau không dùng lại kết quả cũ

    def _mine(self, p):
        p = Path(p).resolve()
        return any(p.is_relative_to(d) for d in self.own)

    def step(self, name, fn, reuse_any_attempt=False):
        db, jid = self.db, self.jid
        row = db.one("SELECT status, output, output_sha256 FROM job_steps WHERE job_id=? AND step=?", (jid, name))
        if (not self.dirty and row and row["status"] == "succeeded" and row["output"]
                and (reuse_any_attempt or self._mine(row["output"]))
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


def rules_hash(db, home, manifest, claims_raw=None):
    """Băm đúng dữ liệu quy tắc đã dùng: phiên bản luật, tệp câu duyệt (bytes đã đọc), bản chụp quyền đầy đủ
    (trạng thái, chủ sở hữu, chứng từ, giấy phép) và hash từng tài sản. Đổi bất kỳ thứ gì -> QA/duyệt phải làm lại."""
    if claims_raw is None:
        claims_raw = qa.claims_snapshot(home)[0]
    h = hashlib.sha256(qa.RULES_VERSION.encode())
    h.update(hashlib.sha256(claims_raw).digest())
    snap = {str(i): {"rights": rights_record(db, i), "sha256": asset_sha(db, i)} for i in asset_ids(manifest)}
    h.update(json.dumps(snap, ensure_ascii=False, sort_keys=True).encode())
    return h.hexdigest()[:16]


def run_job(db, home, jid, progress=lambda p, msg: None, should_cancel=lambda: False, font_path=None):
    token = claim(db, jid)
    if not token:
        raise NotClaimed(f"Job {jid} không ở trạng thái chờ, chưa tới giờ thử lại, hoặc đã có tiến trình khác nhận")
    hb = _Heartbeat(db.path, jid, token)
    hb.start()
    cancel = lambda: should_cancel() or hb.lost.is_set()
    log = None  # chỉ có đường dẫn nhật ký sau khi thư mục logs đã được kiểm; trước đó không ghi gì
    try:
        job = db.one("SELECT * FROM jobs WHERE id=?", (jid,))
        if not job["manifest_json"]:
            raise ManifestError("Job thiếu bản chụp manifest (CSDL cũ)")
        manifest = json.loads(job["manifest_json"])
        base = base_of(home)
        tag = f"job{jid:05d}-{job['manifest_hash'][:8]}-a{job['attempt']}-{token[-6:]}"
        exports = safe_dir(base, "exports")
        if os.path.lexists(exports / ".staging" / tag) or os.path.lexists(exports / tag):
            raise UnsafePath(f"Thư mục xuất {tag} đã tồn tại")
        out = safe_dir(base, "exports", ".staging", tag)   # mọi tệp xuất của lần chạy này, riêng theo token
        final = exports / tag                               # thư mục bất biến sau khi công bố
        work = safe_dir(base, "cache", tag)
        log = safe_dir(base, "logs") / f"{tag}.log"
        w, h, fps = resolve_format(manifest)
        scenes = manifest["scenes"]
        n_steps = len(scenes) + 6
        done = [0]
        timeout = max(120, int(total_ms(manifest) / 1000 * 20))
        ctl = render.Ctl(cancel, lambda: None, timeout)
        R = _Runner(db, jid, token, cancel, own_dirs=(out, work))

        def tick(msg):
            done[0] += 1
            _cas(db, jid, token, "progress=?", (done[0] / n_steps,))
            progress(done[0] / n_steps, msg)

        validate(manifest, lambda i: db.one("SELECT 1 FROM assets WHERE id=?", (i,)) is not None)
        segs = []
        for s in scenes:
            k = render.scene_key(s, [w, h, fps], db)
            seg = work / f"scene_{s['id']}_{k}.mp4"
            segs.append(R.step(f"scene:{s['id']}:{k}", lambda s=s, seg=seg: render.render_scene(db, s, w, h, fps, seg, work, log, font_path, ctl),
                               reuse_any_attempt=True))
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
        claims_raw, approved = qa.claims_snapshot(home)  # đọc một lần: cùng dữ liệu cho hash và cho lần quét
        rh = rules_hash(db, home, manifest, claims_raw)

        def do_qa():
            rep = qa.run_qa(db, manifest, video, srt, w, h, fps, home, caption_file=out / "caption.txt", should_cancel=cancel,
                            approved=approved)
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
        pkg = package_hash(out)
        if set(pkg) != set(EXPORT_FILES):
            raise ValueError(f"Gói thiếu tệp: {sorted(set(EXPORT_FILES) - set(pkg))}")
        status = "waiting_review" if rep["technical_pass"] else "failed"
        # Công bố: đổi tên thư mục riêng của token thành thư mục bất biến, rồi CAS con trỏ trong CSDL.
        with db.tx() as c:
            _guard(c, jid, token)
        safe_dir(base, "exports", ".staging", tag, create=False)
        if os.path.lexists(final):
            raise UnsafePath(f"Thư mục xuất {tag} đã tồn tại")
        os.replace(out, final)
        try:
            safe_dir(base, "exports", tag, create=False)
            if package_hash(final) != pkg:
                raise ValueError("Gói đổi trong lúc công bố")
            with db.tx() as c:
                _guard(c, jid, token)
                c.execute("UPDATE jobs SET status=?, progress=1, lease_until=NULL, worker_id=NULL, updated_at=?, error=?, "
                          "output_dir=?, package_json=?, rules_hash=?, approvals_json=NULL WHERE id=?",
                          (status, now(), None if rep["technical_pass"] else "QA kỹ thuật chưa đạt: " + "; ".join(
                              c2["name"] for c2 in rep["checks"] if c2["status"] == "FAIL"),
                           str(final), json.dumps(pkg, sort_keys=True), rh, jid))
        except Exception:
            if not is_link(final):
                shutil.rmtree(final, ignore_errors=True)  # không công bố được: bỏ thư mục của lần chạy này
            raise
        if rep["technical_pass"] and not is_link(work):
            shutil.rmtree(work, ignore_errors=True)  # chỉ dọn thư mục của chính lần chạy này
        return str(final)
    except LostLease:
        raise
    except (Cancelled, ff.FFmpegCancelled):
        if hb.lost.is_set():
            raise LostLease(f"job {jid}")
        _cas(db, jid, token, "status='canceled', lease_until=NULL, worker_id=NULL, updated_at=?", (now(),))
        raise Cancelled()
    except Exception as e:
        transient = isinstance(e, TRANSIENT) and not isinstance(e, PERMANENT)
        row = db.one("SELECT attempt FROM jobs WHERE id=?", (jid,))
        retry = transient and row["attempt"] < MAX_ATTEMPTS
        if log is not None:
            try:
                with open_append(log) as f:
                    f.write(traceback.format_exc())
            except (OSError, UnsafePath):
                pass  # không ghi nhật ký qua liên kết; lỗi vẫn được lưu trong CSDL
        try:
            _cas(db, jid, token, "status=?, error=?, lease_until=NULL, worker_id=NULL, next_try_at=?, updated_at=?",
                 ("pending" if retry else "failed", f"{type(e).__name__}: {e}"[:2000],
                  now() + min(30, 2 ** row["attempt"]) if retry else 0, now()))
        except LostLease as lost:
            raise lost from e  # đã mất quyền: không đổi trạng thái job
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


HUMAN_CHECKS = ("hinh_anh", "giong_noi", "logo_bao_bi", "chu_va_chinh_ta")


def _commercial_state(db, home, manifest, out, claims_raw, approved):
    """Trạng thái thương mại hiện hành từ MỘT bản chụp dữ liệu: (danh sách vấn đề, rules_hash). Rỗng = đủ điều kiện."""
    issues = []
    for i in asset_ids(manifest):
        try:
            verify_asset(db, i)
        except (AssetError, KeyError) as e:
            issues.append(str(e))
        why = commercial_rights_issue(rights_record(db, i), home)
        if why:
            issues.append(f"tài sản {i}: {why}")
    hits = qa.scan_claims(qa.content_texts(manifest, Path(out) / "caption.txt"), approved)
    issues += [f"{h['label']}: '{h['text']}'" for h in hits]
    return issues, rules_hash(db, home, manifest, claims_raw)


def approve(db, jid, reviewer, kind="technical", confirm=False, home=None, human_checks=None):
    """Duyệt có xác nhận. technical = nội bộ. commercial = đăng/bán: cần người duyệt tự kiểm hình, giọng, logo/bao bì,
    chữ. Toàn bộ kiểm tra (gói, tài sản, quyền + chứng từ, cụm từ) và việc ghi bản duyệt nằm trong CÙNG một giao dịch
    ghi độc quyền, trên một bản chụp dữ liệu; bản duyệt neo hash của chính bản chụp đó."""
    if not confirm:
        raise ValueError("Cần xác nhận duyệt (confirm=True / --xac-nhan)")
    if not isinstance(reviewer, str) or not reviewer.strip():
        raise ValueError("Cần tên người duyệt")
    if kind not in ("technical", "commercial"):
        raise ValueError("kind phải là technical hoặc commercial")
    hc = dict(human_checks or {})
    if kind == "commercial":
        missing = [k for k in HUMAN_CHECKS if hc.get(k) is not True]
        if missing:
            raise ValueError("Người duyệt chưa xác nhận đã tự kiểm: " + ", ".join(missing))
    from .paths import data_home
    home = home or data_home()
    with db.tx() as c:
        job = c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
        if not job or job["status"] not in ("waiting_review", "succeeded"):
            raise ValueError("Chỉ duyệt được video đã qua kiểm định kỹ thuật")
        out, cur = _check_package(db, job)
        rep = json.loads((out / "qa_report.json").read_text(encoding="utf-8"))
        if not rep["technical_pass"]:
            raise ValueError("QA kỹ thuật chưa đạt")
        manifest = json.loads(job["manifest_json"])
        claims_raw, approved = qa.claims_snapshot(home)
        for i in asset_ids(manifest):
            verify_asset(db, i)
        if kind == "commercial":
            issues, rh = _commercial_state(db, home, manifest, out, claims_raw, approved)
            if issues:
                raise ValueError("Chưa đủ điều kiện thương mại: " + "; ".join(issues))
        else:
            rh = rules_hash(db, home, manifest, claims_raw)
        rec = {"kind": kind, "reviewer": reviewer.strip(), "package_sha256": cur, "rules_hash": rh,
               "asset_sha256": {str(i): asset_sha(db, i) for i in asset_ids(manifest)},
               "rights": {str(i): rights_record(db, i) for i in asset_ids(manifest)},
               "evidence_check": {str(i): evidence_kind(rights_record(db, i).get("evidence_path")) for i in asset_ids(manifest)},
               "human_checks": hc, "approved_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())}
        apps = json.loads(job["approvals_json"] or "[]") + [rec]
        c.execute("UPDATE jobs SET approvals_json=?, status='succeeded', updated_at=? WHERE id=?",
                  (json.dumps(apps, ensure_ascii=False), now(), jid))
    try:  # bản sao tham khảo trong thư mục xuất; bản gốc nằm trong CSDL. Không ghi qua liên kết.
        out_dir = safe_dir(base_of(home), "exports", out.name, create=False)
        write_text_replace(out_dir, "approval.json", json.dumps({"approvals": apps}, ensure_ascii=False, indent=2))
    except (UnsafePath, OSError):
        pass
    return rec


def verify_approval(db, jid, kind="commercial", home=None):
    """Kiểm theo kiểu đóng khi nghi ngờ, trong MỘT giao dịch ghi độc quyền (quyền/CSDL không thể đổi giữa các lần đọc):
    gói, tài sản nguồn, bản chụp quyền + chứng từ (tệp chứng từ còn đúng hash), tệp câu duyệt và (thương mại) 4 mục tự kiểm
    + cụm từ phải còn nguyên như lúc duyệt; rules_hash của chính lần kiểm thương mại phải trùng bản duyệt.
    Bất kỳ lỗi đọc dữ liệu nào -> False."""
    try:
        from .paths import data_home
        home = home or data_home()
        with db.tx() as c:
            job = c.execute("SELECT * FROM jobs WHERE id=?", (jid,)).fetchone()
            if not job or job["status"] != "succeeded":
                return False
            out, cur = _check_package(db, job)
            manifest = json.loads(job["manifest_json"])
            for i in asset_ids(manifest):
                verify_asset(db, i)
            claims_raw, approved = qa.claims_snapshot(home)
            rh = rules_hash(db, home, manifest, claims_raw)
            shas = {str(i): asset_sha(db, i) for i in asset_ids(manifest)}
            rights = {str(i): rights_record(db, i) for i in asset_ids(manifest)}
            apps = [a for a in json.loads(job["approvals_json"] or "[]")
                    if isinstance(a, dict) and a.get("kind") == kind and a.get("package_sha256") == cur
                    and a.get("rules_hash") == rh and a.get("asset_sha256") == shas and a.get("rights") == rights]
            if not apps:
                return False
            if kind == "commercial":
                apps = [a for a in apps if all(a.get("human_checks", {}).get(k) is True for k in HUMAN_CHECKS)]
                if not apps:
                    return False
                issues, rh2 = _commercial_state(db, home, manifest, out, claims_raw, approved)
                if issues or rh2 != rh or not any(a["rules_hash"] == rh2 for a in apps):
                    return False
            if package_hash(out) != cur:  # so lại ngay trước khi kết luận
                return False
            return True
    except Exception:
        return False
