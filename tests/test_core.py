"""Kiểm thử theo ma trận T01-T20 (phần áp dụng cho G0-G1.1) và các lỗi ChatGPT nêu ở phiếu T-20261219-003."""
import json
import threading
import time
from pathlib import Path

import pytest

from app import jobs, qa, doctor, render
from app import ffmpeg as ff
from app.assets import import_asset, sha256_file, set_rights, AssetError, verify_asset
from app.demo import make_demo_assets, demo_manifest, tone_wav
from app.manifest import validate, ManifestError
from app.textimg import demo_image, caption_overlay, CaptionTooLong


def dir_link(link, target, junction=False):
    """Liên kết thư mục cho bài thử. Windows không có quyền Admin không tạo được symlink: dùng junction (không cần Admin)."""
    import os as _os
    if junction and _os.name == "nt":
        import _winapi
        _winapi.CreateJunction(str(target), str(link))
        return
    try:
        Path(link).symlink_to(target, target_is_directory=True)
    except OSError:
        if _os.name != "nt":
            raise
        import _winapi
        _winapi.CreateJunction(str(target), str(link))


def file_link(link, target):
    """Liên kết tệp cho bài thử. Windows không có quyền Admin: dùng liên kết cứng (cũng phải bị từ chối)."""
    import os as _os
    try:
        Path(link).symlink_to(target)
    except OSError:
        if _os.name != "nt":
            raise
        _os.link(target, link)


def _small(ids, aspect="9:16", pid="t", n=2, ms=1000):
    m = demo_manifest(ids, aspect, pid)
    m["scenes"] = [dict(s, duration_ms=ms) for s in m["scenes"][:n]]
    return m


def _qa(out):
    return json.loads((Path(out) / "qa_report.json").read_text(encoding="utf-8"))


def test_T01_doctor_ready_with_mini_render(env):
    r = doctor.check()
    assert r["ready"], r["problems"]
    assert r["mini_render_ok"] and r["unicode_path_ok"] and r["font"] and r["python_ok"]
    assert not r["encoders_missing"] and not r["filters_missing"]


@pytest.mark.parametrize("aspect,size", [("9:16", (1080, 1920)), ("16:9", (1920, 1080)), ("4:5", (1080, 1350)), ("1:1", (1080, 1080))])
def test_T03_four_formats_offline_playable(env, aspect, size):
    db, home = env
    ids = make_demo_assets(db, home)
    jid, _ = jobs.enqueue(db, home, _small(ids, aspect, "fmt-" + aspect.replace(":", "x")))
    out = Path(jobs.run_job(db, home, jid))
    for f in jobs.EXPORT_FILES:
        assert (out / f).exists(), f
    v = [s for s in ff.probe(out / "video.mp4")["streams"] if s["codec_type"] == "video"][0]
    assert (v["width"], v["height"]) == size
    assert ff.analyze(["-v", "error", "-i", str(out / "video.mp4"), "-f", "null", "-"]).strip() == ""
    rep = _qa(out)
    assert rep["technical_pass"], rep["checks"]
    assert any(c["name"].startswith("Độ to") and c["status"] == "PASS" for c in rep["checks"])
    assert db.one("SELECT status FROM jobs WHERE id=?", (jid,))["status"] == "waiting_review"


def test_T04_dedupe_and_source_untouched(env, tmp_path):
    db, home = env
    p = demo_image(tmp_path / "a.png", 200, 200, "A")
    before = sha256_file(p)
    a1, new1 = import_asset(db, home, p)
    copy = tmp_path / "b copy.png"
    copy.write_bytes(Path(p).read_bytes())
    a2, new2 = import_asset(db, home, copy)
    assert new1 and not new2 and a1 == a2
    assert sha256_file(p) == before


def test_asset_must_be_real_media_and_rights_enum(env, tmp_path):
    db, home = env
    fake = tmp_path / "gia.png"
    fake.write_bytes(b"khong phai anh")
    with pytest.raises(AssetError):
        import_asset(db, home, fake)
    fake_mp4 = tmp_path / "gia.mp4"
    fake_mp4.write_bytes(b"\x00" * 100)
    with pytest.raises(AssetError):
        import_asset(db, home, fake_mp4)
    p = demo_image(tmp_path / "ok.png", 100, 100, "B")
    with pytest.raises(AssetError):
        import_asset(db, home, p, rights_status="tu-cho")
    with pytest.raises(AssetError):
        import_asset(db, home, p, rights_status="owned")  # thiếu chủ sở hữu + chứng từ
    aid, _ = import_asset(db, home, p)
    with pytest.raises(AssetError):
        set_rights(db, aid, "licensed")
    set_rights(db, aid, "licensed", holder="Sanest", evidence="ref:hop-dong-01")


def test_tampered_asset_detected_and_restored(env, tmp_path):
    db, home = env
    p = demo_image(tmp_path / "c.png", 120, 120, "C")
    aid, _ = import_asset(db, home, p)
    stored = Path(db.one("SELECT stored_path FROM assets WHERE id=?", (aid,))["stored_path"])
    stored.chmod(0o644)
    stored.write_bytes(b"hong")
    with pytest.raises(AssetError):
        verify_asset(db, aid)
    aid2, new = import_asset(db, home, p)  # nhập lại từ nguồn tin cậy -> khôi phục
    assert aid2 == aid and not new
    verify_asset(db, aid)


@pytest.mark.parametrize("bad", ["../thoat", "..\\thoat", "a/b", "CON", "nul", "LPT1", "", "x" * 49, "có-dấu", "a b", "a'b",
                                 "abc\n", "a\tb", 5, None, ["a"], {"a": 1}, True])
def test_P0_unsafe_ids_rejected(env, bad):
    db, home = env
    ids = make_demo_assets(db, home)
    m = _small(ids, pid="ok")
    m["project_id"] = bad
    with pytest.raises(ManifestError):
        validate(m)
    m = _small(ids, pid="ok")
    m["scenes"][0]["id"] = bad
    with pytest.raises(ManifestError):
        validate(m)


@pytest.mark.parametrize("col", ["red", "0x12345", "0x1234567", "black:s=10x10,drawtext", "#zzzzzz", "0x123456'", "0x123456\n", 123456])
def test_P0_background_color_injection_rejected(env, col):
    db, home = env
    ids = make_demo_assets(db, home)
    m = _small(ids, pid="mau")
    m["scenes"][0]["background"] = col
    with pytest.raises(ManifestError):
        validate(m)


def test_manifest_validation_misc(env):
    db, home = env
    ids = make_demo_assets(db, home)
    for mutate, msg in [
        (lambda m: m["scenes"][0].update(duration_ms=0), "duration"),
        (lambda m: m.update(budget_vnd=50000), "duyệt"),
        (lambda m: m["scenes"][0].update(visual_asset_id=9999), "không tồn tại"),
        (lambda m: m["scenes"][1].update(id=m["scenes"][0]["id"]), "trùng"),
        (lambda m: m["scenes"][0].pop("id"), "id cảnh"),
        (lambda m: m["format"].update(fps=1000), "fps"),
        (lambda m: m.update(la="x"), "không hỗ trợ"),
        (lambda m: m["scenes"][0].update(duration_ms=True), "duration"),
        (lambda m: m.update(schema=True), "schema"),
        (lambda m: m["format"].update(fps=30.0), "fps"),
        (lambda m: m["format"].update(crf=1), "format"),
        (lambda m: m["scenes"][1].update(id=m["scenes"][0]["id"].upper()), "trùng"),
        (lambda m: m["scenes"][0].update(caption="dòng\x07lạ"), "caption"),
        (lambda m: m.update(budget_vnd=0.0), "budget"),
        (lambda m: m.update(format=False), "format"),
        (lambda m: m.update(format=[]), "format"),
        (lambda m: m["format"].update(aspect=["9:16"]), "Tỷ lệ"),
        (lambda m: m["format"].update(aspect={"a": 1}), "Tỷ lệ"),
        (lambda m: m.update(scenes={}), "cảnh"),
        (lambda m: m.update(hashtags="QuaTet"), "hashtags"),
    ]:
        m = _small(ids, pid="v")
        mutate(m)
        with pytest.raises(ManifestError, match=msg):
            validate(m, lambda i: db.one("SELECT 1 FROM assets WHERE id=?", (i,)) is not None)


def test_T06_rights_unknown_blocks_commercial_approval(env, tmp_path):
    db, home = env
    aid, _ = import_asset(db, home, demo_image(tmp_path / "x.png", 400, 400, "X"))  # quyền unknown
    m = {"schema": 1, "project_id": "rights", "title": "Thử quyền", "format": {"aspect": "1:1"},
         "scenes": [{"id": "s1", "duration_ms": 1000, "visual_asset_id": aid, "caption": "Xin chào"}], "budget_vnd": 0}
    jid, _ = jobs.enqueue(db, home, m)
    out = jobs.run_job(db, home, jid)
    rep = _qa(out)
    assert rep["technical_pass"] and not rep["commercial_ok"]
    with pytest.raises(ValueError, match="thương mại"):
        jobs.approve(db, jid, "Anh Huy", "commercial", confirm=True, human_checks={k: True for k in jobs.HUMAN_CHECKS})
    jobs.approve(db, jid, "Anh Huy", "technical", confirm=True)
    assert not jobs.verify_approval(db, jid, "commercial") and jobs.verify_approval(db, jid, "technical")


def test_T07_batch_isolates_failure(env, tmp_path):
    db, home = env
    ids = make_demo_assets(db, home)
    vid, _ = import_asset(db, home, tone_wav(tmp_path / "v.wav", 0.5), rights_status="owned", holder="Huy", evidence="ref:tu-thu")
    for i in range(4):
        m = _small(ids, pid=f"b{i}")
        m["title"] = f"Video {i}"
        jobs.enqueue(db, home, m)
    m = _small(ids, pid="b-hong")
    m["scenes"][0]["visual_asset_id"] = vid  # tài sản âm thanh đặt làm hình -> lỗi vĩnh viễn
    jobs.enqueue(db, home, m)
    res = jobs.run_pending(db, home)
    oks = [k for k, (s, _) in res.items() if s == "ok"]
    errs = [k for k, (s, _) in res.items() if s == "error"]
    assert len(oks) == 4 and len(errs) == 1
    row = db.one("SELECT status, error, attempt FROM jobs WHERE id=?", (errs[0],))
    assert row["status"] == "failed" and row["error"] and row["attempt"] == 1


def test_P1_enqueue_snapshot_and_dedupe(env):
    db, home = env
    ids = make_demo_assets(db, home)
    a, n1 = jobs.enqueue(db, home, _small(ids, pid="same"))
    b, n2 = jobs.enqueue(db, home, _small(ids, pid="same"))
    assert a == b and n1 and not n2
    m2 = _small(ids, pid="same")
    m2["scenes"][0]["caption"] = "Nội dung mới"
    c, n3 = jobs.enqueue(db, home, m2)
    assert n3 and c != a
    snap_a = json.loads(db.one("SELECT manifest_json FROM jobs WHERE id=?", (a,))["manifest_json"])
    snap_c = json.loads(db.one("SELECT manifest_json FROM jobs WHERE id=?", (c,))["manifest_json"])
    assert snap_a["scenes"][0]["caption"] != snap_c["scenes"][0]["caption"]
    out_c = jobs.run_job(db, home, c)
    assert "Nội dung mới" in Path(out_c, "subtitles.srt").read_text(encoding="utf-8")


def _claim_in_process(db_path, jid, q, start_at):
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from app.storage import DB
    from app import jobs as j
    d = DB(db_path)
    while time.time() < start_at:
        time.sleep(0.001)
    q.put(j.claim(d, jid))
    d.close()


def test_P1_atomic_claim_two_real_processes(env):
    import multiprocessing as mp
    db, home = env
    ids = make_demo_assets(db, home)
    jid, _ = jobs.enqueue(db, home, _small(ids, pid="claim"))
    ctx = mp.get_context("spawn")
    q = ctx.Queue()
    start_at = time.time() + 3
    ps = [ctx.Process(target=_claim_in_process, args=(db.path, jid, q, start_at)) for _ in range(2)]
    [p.start() for p in ps]
    [p.join(60) for p in ps]
    got = [q.get(timeout=5) for _ in range(2)]
    assert sum(1 for g in got if g) == 1
    with pytest.raises(jobs.NotClaimed):
        jobs.run_job(db, home, jid)


def test_P1_lost_lease_stops_old_worker(env, monkeypatch):
    db, home = env
    ids = make_demo_assets(db, home)
    jid, _ = jobs.enqueue(db, home, _small(ids, pid="lease", n=1, ms=20000))
    monkeypatch.setattr(jobs, "HB_EVERY", 0.5)
    # sau 1,5 s một tiến trình khác "chiếm" job (giả lập lease hết hạn và được nhận lại)
    t = threading.Timer(1.5, lambda: db.x("UPDATE jobs SET worker_id='tien-trinh-khac' WHERE id=?", (jid,)))
    t.start()
    t0 = time.monotonic()
    with pytest.raises(jobs.LostLease):
        jobs.run_job(db, home, jid)
    assert time.monotonic() - t0 < 10
    row = db.one("SELECT status, worker_id FROM jobs WHERE id=?", (jid,))
    assert row["worker_id"] == "tien-trinh-khac" and row["status"] == "running"  # worker cũ không ghi đè


def test_P1_old_worker_cannot_touch_new_workers_package(env, monkeypatch):
    """A đang dựng thì mất lease; B nhận lại, dựng và công bố; A chạy tiếp rồi bị chặn, gói và CSDL của B không đổi."""
    db, home = env
    from app.storage import DB
    ids = make_demo_assets(db, home)
    jid, _ = jobs.enqueue(db, home, _small(ids, pid="ab", n=1))
    monkeypatch.setattr(jobs, "HB_EVERY", 3600)  # A không gia hạn (giả lập treo)
    gate = threading.Event()
    real = render.render_scene
    first = {"done": False}

    def maybe_slow(*a, **k):
        if not first["done"]:
            first["done"] = True
            gate.wait(60)  # A dừng giữa bước dựng
        return real(*a, **k)
    monkeypatch.setattr(render, "render_scene", maybe_slow)
    res = {}
    dba = DB(db.path)

    def run_a():
        try:
            res["a"] = jobs.run_job(dba, home, jid)
        except Exception as e:
            res["a"] = e
    ta = threading.Thread(target=run_a)
    ta.start()
    for _ in range(100):
        if first["done"]:
            break
        time.sleep(0.05)
    db.x("UPDATE jobs SET lease_until=0 WHERE id=?", (jid,))
    jobs.recover_stale(db)
    db.x("UPDATE jobs SET next_try_at=0 WHERE id=?", (jid,))
    out_b = Path(jobs.run_job(db, home, jid))  # B
    snap = {f: sha256_file(out_b / f) for f in jobs.EXPORT_FILES}
    row_b = dict(db.one("SELECT status, output_dir, package_json FROM jobs WHERE id=?", (jid,)))
    gate.set()
    ta.join(120)
    dba.close()
    assert isinstance(res["a"], jobs.LostLease), res["a"]
    assert {f: sha256_file(out_b / f) for f in jobs.EXPORT_FILES} == snap
    assert dict(db.one("SELECT status, output_dir, package_json FROM jobs WHERE id=?", (jid,))) == row_b
    assert row_b["status"] == "waiting_review" and Path(row_b["output_dir"]) == out_b


def test_heartbeat_db_error_marks_lost(env, tmp_path):
    hb = jobs._Heartbeat(str(tmp_path / "khong-ton-tai" / "x" / "db.sqlite3"), 1, "t")
    hb.run()
    assert hb.lost.is_set()


def test_P1_heartbeat_extends_lease_during_long_step(env, monkeypatch):
    db, home = env
    ids = make_demo_assets(db, home)
    jid, _ = jobs.enqueue(db, home, _small(ids, pid="hb", n=1))
    monkeypatch.setattr(jobs, "HB_EVERY", 0.3)
    monkeypatch.setattr(jobs, "LEASE_S", 1)
    real = render.render_scene
    seen = []

    def slow(*a, **k):
        for _ in range(8):
            time.sleep(0.4)
            seen.append(db.one("SELECT lease_until FROM jobs WHERE id=?", (jid,))["lease_until"] - time.time())
        return real(*a, **k)
    monkeypatch.setattr(render, "render_scene", slow)
    jobs.run_job(db, home, jid)
    assert min(seen) > 0  # lease chưa bao giờ hết hạn dù bước kéo dài 3,2 s > LEASE 1 s


def test_recover_caps_attempts(env):
    db, home = env
    ids = make_demo_assets(db, home)
    jid, _ = jobs.enqueue(db, home, _small(ids, pid="cap", n=1))
    db.x("UPDATE jobs SET status='running', lease_until=0, attempt=3, worker_id='x' WHERE id=?", (jid,))
    jobs.recover_stale(db)
    assert db.one("SELECT status FROM jobs WHERE id=?", (jid,))["status"] == "failed"


def test_requeue_failed_job_on_same_content(env):
    db, home = env
    ids = make_demo_assets(db, home)
    jid, _ = jobs.enqueue(db, home, _small(ids, pid="lai"))
    db.x("UPDATE jobs SET status='failed', attempt=3 WHERE id=?", (jid,))
    jid2, again = jobs.enqueue(db, home, _small(ids, pid="lai"))
    assert jid2 == jid and again
    assert db.one("SELECT status, attempt FROM jobs WHERE id=?", (jid,))["status"] == "pending"


def test_v1_database_unfinished_jobs_refused_safely(tmp_path):
    import sqlite3
    from app.storage import DB
    p = tmp_path / "cu.sqlite3"
    c = sqlite3.connect(p)
    c.executescript("""CREATE TABLE jobs(id INTEGER PRIMARY KEY, project_id TEXT, idempotency_key TEXT UNIQUE, status TEXT NOT NULL,
        attempt INTEGER NOT NULL DEFAULT 0, progress REAL DEFAULT 0, lease_until REAL, error TEXT, output_dir TEXT, created_at REAL, updated_at REAL);
        INSERT INTO jobs(id, project_id, idempotency_key, status) VALUES(1,'p','k1','pending'),(2,'p','k2','waiting_review');""")
    c.commit()
    c.close()
    db = DB(p)
    assert db.one("SELECT status FROM jobs WHERE id=1")["status"] == "failed"
    assert db.one("SELECT status FROM jobs WHERE id=2")["status"] == "waiting_review"
    db.close()


def test_T08_resume_reuses_checkpoints(env):
    db, home = env
    ids = make_demo_assets(db, home)
    jid, _ = jobs.enqueue(db, home, _small(ids, pid="crash", n=3))

    def cancel_after_first_scene():
        return db.one("SELECT COUNT(*) n FROM job_steps WHERE job_id=? AND status='succeeded'", (jid,))["n"] >= 1
    with pytest.raises(jobs.Cancelled):
        jobs.run_job(db, home, jid, should_cancel=cancel_after_first_scene)
    done = {r["step"]: (r["finished_at"], r["output_sha256"]) for r in
            db.q("SELECT step, finished_at, output_sha256 FROM job_steps WHERE job_id=? AND status='succeeded'", (jid,))}
    assert len(done) >= 1
    # mô phỏng mất điện: job kẹt 'running', lease đã hết hạn
    db.x("UPDATE jobs SET status='running', lease_until=0, worker_id='chet' WHERE id=?", (jid,))
    assert jobs.recover_stale(db) == 1
    res = jobs.run_pending(db, home)
    assert res[jid][0] == "ok"
    for step, (fin, h) in done.items():
        r = db.one("SELECT finished_at, output_sha256 FROM job_steps WHERE job_id=? AND step=?", (jid, step))
        assert r["finished_at"] == fin and r["output_sha256"] == h, f"bước {step} bị làm lại"


def test_P1_cancel_within_5s_during_long_render(env):
    db, home = env
    ids = make_demo_assets(db, home)
    m = _small(ids, pid="dai", n=1, ms=60000)
    jid, _ = jobs.enqueue(db, home, m)
    flag = {"stop": False}
    t = threading.Timer(1.5, lambda: flag.update(stop=True))
    t.start()
    t0 = time.monotonic()
    with pytest.raises(jobs.Cancelled):
        jobs.run_job(db, home, jid, should_cancel=lambda: flag["stop"])
    assert time.monotonic() - t0 < 1.5 + 5
    assert db.one("SELECT status FROM jobs WHERE id=?", (jid,))["status"] == "canceled"


def test_P1_timeout_kills_ffmpeg(tmp_path):
    t0 = time.monotonic()
    with pytest.raises(ff.FFmpegTimeout):
        ff.run(["-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30", "-t", "600", "-c:v", "libx264", str(tmp_path / "x.mp4")], timeout=2)
    assert time.monotonic() - t0 < 8


def test_P1_transient_retry_capped_at_3(env, monkeypatch):
    db, home = env
    ids = make_demo_assets(db, home)
    jid, _ = jobs.enqueue(db, home, _small(ids, pid="retry", n=1))
    calls = {"n": 0}

    def flaky(*a, **k):
        calls["n"] += 1
        raise ff.FFmpegTimeout("giả lập quá thời gian")
    monkeypatch.setattr(render, "render_scene", flaky)
    monkeypatch.setattr(jobs.time, "sleep", lambda s: None)
    res = jobs.run_pending(db, home)
    assert calls["n"] == 3
    row = db.one("SELECT status, attempt FROM jobs WHERE id=?", (jid,))
    assert row["status"] == "failed" and row["attempt"] == 3 and res[jid][0] == "error"


def test_P0_reference_media_rejected_offline(env, tmp_path, monkeypatch):
    db, home = env
    hls = tmp_path / "tham_chieu.mp4"
    hls.write_text("#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1,\nhttp://example.invalid/a.ts\n#EXT-X-ENDLIST\n", encoding="utf-8")
    ffc = tmp_path / "noi.mp4"
    ffc.write_text("ffconcat version 1.0\nfile /etc/hostname\n", encoding="utf-8")
    wav = tone_wav(tmp_path / "a.wav", 0.3)
    ffc_local = tmp_path / "noi_wav.mp4"
    ffc_local.write_text("ffconcat version 1.0\nfile a.wav\n", encoding="utf-8")
    called = []
    real_probe = ff.probe

    def spy(path, *a, **k):
        called.append(str(path))
        return real_probe(path, *a, **k)
    import app.assets as assets_mod
    monkeypatch.setattr(assets_mod.ff, "probe", spy)
    for f in (hls, ffc, ffc_local):
        with pytest.raises(AssetError, match="chữ ký"):
            import_asset(db, home, f)
    assert called == []  # chặn từ chữ ký đầu tệp, FFmpeg không hề mở tệp
    # lớp thứ hai: kể cả khi gọi thẳng, danh sách demuxer chặn ngay bước dò, không đọc tệp tham chiếu
    with pytest.raises(ff.FFmpegError, match="whitelist|Invalid"):
        real_probe(ffc_local)
    assert real_probe(wav)["format"]["format_name"] == "wav"


def test_T18_forbidden_claims_detected():
    hits = qa.scan_claims(["Giảm giá 30% chỉ 450.000đ", "Yến giúp tăng đề kháng", "Bồi bổ cơ thể", "Món quà ý nghĩa", "Giá 450k"])
    labels = {h["label"] for h in hits}
    assert {"phần trăm/ưu đãi", "giá tiền", "công dụng sức khỏe", "ưu đãi"} <= labels
    assert len([h for h in hits if h["in"] == "Bồi bổ cơ thể"]) == 1
    assert not qa.scan_claims(["Hộp quà trao yêu thương"])


def test_T18_claim_fails_qa_and_manifest_cannot_self_approve(env):
    db, home = env
    ids = make_demo_assets(db, home)
    m = _small(ids, pid="claim")
    m["scenes"][1]["caption"] = "Chỉ 450.000đ, giảm 20%"
    m["approved_claims"] = ["Chỉ 450.000đ, giảm 20%"]
    jid, _ = jobs.enqueue(db, home, m)
    out = jobs.run_job(db, home, jid)
    rep = _qa(out)
    assert db.one("SELECT status FROM jobs WHERE id=?", (jid,))["status"] == "failed"
    assert any("bỏ qua" in w for w in rep["warnings"])


def test_approved_span_does_not_excuse_other_occurrence():
    ok = "giá 450.000đ áp dụng tết 2027"
    assert not qa.scan_claims(["Giá 450.000đ áp dụng Tết 2027"], [ok])
    hits = qa.scan_claims(["Giá 450.000đ áp dụng Tết 2027, sau Tết còn 300.000đ"], [ok])
    assert len(hits) == 1 and "300" in hits[0]["text"]


def test_hashtag_and_final_caption_scanned(env):
    db, home = env
    ids = make_demo_assets(db, home)
    m = _small(ids, pid="tag")
    m["hashtags"] = ["GiamGia50", "TangDeKhang"]
    m["post_caption"] = "Món quà tăng đề kháng"
    jid, _ = jobs.enqueue(db, home, m)
    rep = _qa(jobs.run_job(db, home, jid))
    assert not rep["technical_pass"] and not rep["commercial_ok"]


@pytest.mark.parametrize("tag", ["TangDeKhang", "tang_de_khang", "GiảmGiá50", "BồiBổ", "Freeship",
                                 "tangdekhang", "TANGDEKHANG", "giamgia50"])
def test_hashtag_alone_is_caught(env, tag):
    db, home = env
    ids = make_demo_assets(db, home)
    m = _small(ids, pid="tagdon")
    m["hashtags"] = [tag]
    m.pop("post_caption", None)
    jid, _ = jobs.enqueue(db, home, m)
    rep = _qa(jobs.run_job(db, home, jid))
    assert not rep["technical_pass"], tag


def _approved_job(db, home, tmp_path, rights="owned"):
    src = demo_image(tmp_path / "sp.png", 500, 500, "SP")
    aid, _ = import_asset(db, home, src, rights_status=rights, holder="Sanest", evidence="ref:hop-dong")
    (home / "config").mkdir(exist_ok=True)
    (home / "config" / "approved_claims.json").write_text(json.dumps([
        {"text": "Giá 450.000đ áp dụng Tết 2027", "approved_by": "Anh Huy", "approved_on": "2026-12-19", "evidence": "tin nhắn"}],
        ensure_ascii=False), encoding="utf-8")
    m = {"schema": 1, "project_id": "tm", "title": "Quà Tết", "format": {"aspect": "1:1"}, "budget_vnd": 0,
         "scenes": [{"id": "s1", "duration_ms": 800, "visual_asset_id": aid, "caption": "Giá 450.000đ áp dụng Tết 2027"}]}
    jid, _ = jobs.enqueue(db, home, m)
    jobs.run_job(db, home, jid)
    jobs.approve(db, jid, "Anh Huy", "commercial", confirm=True, human_checks={k: True for k in jobs.HUMAN_CHECKS})
    assert jobs.verify_approval(db, jid, "commercial")
    return jid, aid, src


def test_P1_approval_invalid_after_claim_removed(env, tmp_path):
    db, home = env
    jid, _, _ = _approved_job(db, home, tmp_path)
    (home / "config" / "approved_claims.json").write_text("[]", encoding="utf-8")
    assert not jobs.verify_approval(db, jid, "commercial")


def test_P1_approval_invalid_after_rights_revoked(env, tmp_path):
    db, home = env
    jid, aid, _ = _approved_job(db, home, tmp_path)
    set_rights(db, aid, "expired")
    assert not jobs.verify_approval(db, jid, "commercial")
    assert not jobs.verify_approval(db, jid, "technical")  # quy tắc đổi -> mọi bản duyệt cũ phải duyệt lại


def test_P1_approval_invalid_after_source_tampered(env, tmp_path):
    db, home = env
    jid, aid, _ = _approved_job(db, home, tmp_path)
    stored = Path(db.one("SELECT stored_path FROM assets WHERE id=?", (aid,))["stored_path"])
    stored.chmod(0o644)
    stored.write_bytes(stored.read_bytes()[:-10])
    assert not jobs.verify_approval(db, jid, "commercial")


def test_long_title_thumbnail_not_truncated(tmp_path):
    from app.textimg import thumbnail
    frame = demo_image(tmp_path / "f.png", 1080, 1920, "F")
    thumbnail(frame, "Quà Tết đoàn viên sum vầy cho cả gia đình năm 2027 thật ý nghĩa", tmp_path / "t.png")
    with pytest.raises(CaptionTooLong):
        thumbnail(frame, "rất dài " * 60, tmp_path / "t2.png")


def test_approved_claim_with_evidence_passes(env):
    db, home = env
    (home / "config").mkdir(exist_ok=True)
    (home / "config" / "approved_claims.json").write_text(json.dumps([
        {"text": "Giá 450.000đ áp dụng Tết 2027", "approved_by": "Anh Huy", "approved_on": "2026-12-19", "evidence": "tin nhắn duyệt"}],
        ensure_ascii=False), encoding="utf-8")
    ids = make_demo_assets(db, home)
    m = _small(ids, pid="duyetgia")
    m["scenes"][1]["caption"] = "Giá 450.000đ áp dụng Tết 2027"
    jid, _ = jobs.enqueue(db, home, m)
    assert _qa(jobs.run_job(db, home, jid))["technical_pass"]


def test_P1_approval_requires_confirm_and_detects_tamper(env):
    db, home = env
    ids = make_demo_assets(db, home)
    jid, _ = jobs.enqueue(db, home, _small(ids, pid="duyet"))
    out = Path(jobs.run_job(db, home, jid))
    with pytest.raises(ValueError):
        jobs.approve(db, jid, "Anh Huy", confirm=False)
    with pytest.raises(ValueError):
        jobs.approve(db, jid, "  ", confirm=True)
    with pytest.raises(ValueError, match="tự kiểm"):
        jobs.approve(db, jid, "Anh Huy", "commercial", confirm=True)
    jobs.approve(db, jid, "Anh Huy", "commercial", confirm=True, human_checks={k: True for k in jobs.HUMAN_CHECKS})
    assert jobs.verify_approval(db, jid, "commercial")
    (out / "caption.txt").write_text("sửa sau khi duyệt", encoding="utf-8")
    assert not jobs.verify_approval(db, jid, "commercial")
    with pytest.raises(ValueError, match="thay đổi"):
        jobs.approve(db, jid, "Anh Huy", "commercial", confirm=True, human_checks={k: True for k in jobs.HUMAN_CHECKS})


def test_P1_srt_parser_catches_bad_files(env, tmp_path):
    db, home = env
    ids = make_demo_assets(db, home)
    m = _small(ids)
    p = tmp_path / "a.srt"
    p.write_text("", encoding="utf-8")
    assert qa.check_srt(p, m)  # rỗng trong khi có phụ đề -> lỗi
    p.write_text("1\n00:00:00,000 -> 00:00:01,000\nSai mũi tên\n", encoding="utf-8")
    assert qa.check_srt(p, m)
    render.write_srt(m, p)
    assert qa.check_srt(p, m) == []


def test_P1_long_caption_shrinks_or_refuses_never_truncates(tmp_path):
    long_ok = "Tết đoàn viên, gửi trao yêu thương qua từng món quà nhỏ xinh dành tặng ông bà cha mẹ và những người thân yêu nhất"
    caption_overlay(long_ok, 1080, 1920, tmp_path / "a.png")
    with pytest.raises(CaptionTooLong):
        caption_overlay("Chữ rất dài " * 40, 1080, 1080, tmp_path / "b.png")


def test_P1_apostrophe_and_vietnamese_paths(tmp_path, monkeypatch):
    home = tmp_path / "Thư mục của O'Brien có dấu"
    monkeypatch.setenv("AIVSP_HOME", str(home))
    from app.paths import data_home
    from app.storage import DB
    h = data_home()
    db = DB(h / "db" / "s.sqlite3")
    src = demo_image(tmp_path / "ảnh của O'Brien.png", 300, 300, "OB")
    aid, _ = import_asset(db, h, src)
    m = {"schema": 1, "project_id": "obrien", "title": "Thử", "format": {"aspect": "4:5"},
         "scenes": [{"id": "s1", "duration_ms": 800, "visual_asset_id": aid, "caption": "Tên có dấu nháy ' vẫn chạy"},
                    {"id": "s2", "duration_ms": 800, "caption": "Cảnh hai"}], "budget_vnd": 0}
    jid, _ = jobs.enqueue(db, h, m)
    assert _qa(jobs.run_job(db, h, jid))["technical_pass"]
    db.close()


def test_T17_csv_batch_formula_not_executed(env, tmp_path):
    db, home = env
    from app.cli import batch_manifests
    csvp = tmp_path / "danh sách video.csv"
    csvp.write_text("title,aspect,captions,image,seconds_per_scene\n"
                    "Video một,9:16,Câu một|Câu hai,,1\n"
                    "\"=cmd|' /C calc'!A0\",4:5,Bình thường,,1\n", encoding="utf-8")
    ms = batch_manifests(db, home, csvp)
    assert len(ms) == 2 and ms[0]["scenes"][1]["caption"] == "Câu hai"
    for m in ms:
        jobs.enqueue(db, home, m)
    res = jobs.run_pending(db, home)
    assert all(s == "ok" for s, _ in res.values())


def test_batch_bad_row_does_not_stop_others(env, tmp_path):
    db, home = env
    from app.cli import batch_manifests
    csvp = tmp_path / "lo.csv"
    csvp.write_text("title,aspect,captions,image,seconds_per_scene\nMột,9:16,Câu một,,1\nHai,9:16,Câu hai,khong_co.png,1\nBa,1:1,Câu ba,,abc\nBốn,4:5,Câu bốn,,1\n", encoding="utf-8")
    errs = []
    ms = batch_manifests(db, home, csvp, errs)
    assert len(ms) == 2 and len(errs) == 2


def test_cli_exit_codes(env, tmp_path):
    from app.cli import main
    db, home = env
    good = {"schema": 1, "project_id": "cli-ok", "title": "Ổn", "format": {"aspect": "1:1"},
            "scenes": [{"id": "s1", "duration_ms": 800, "caption": "Xin chào"}], "budget_vnd": 0}
    bad = dict(good, project_id="cli-bad", scenes=[{"id": "s1", "duration_ms": 800, "caption": "Giảm 50% hôm nay"}])
    (tmp_path / "g.json").write_text(json.dumps(good, ensure_ascii=False), encoding="utf-8")
    (tmp_path / "b.json").write_text(json.dumps(bad, ensure_ascii=False), encoding="utf-8")
    assert main(["render", str(tmp_path / "g.json")]) == 0
    assert main(["render", str(tmp_path / "b.json")]) == 1
    assert main(["approve", "1", "--nguoi-duyet", "Anh Huy"]) == 1  # thiếu --xac-nhan
    assert main(["approve", "1", "--nguoi-duyet", "Anh Huy", "--xac-nhan"]) == 0


def test_voice_track_and_loudness(env, tmp_path):
    db, home = env
    ids = make_demo_assets(db, home)
    vid, _ = import_asset(db, home, tone_wav(tmp_path / "giong.wav", seconds=0.7), rights_status="owned", holder="Huy", evidence="ref:tu-thu")
    m = _small(ids, pid="voice")
    m["scenes"][0]["voice_asset_id"] = vid
    m.pop("music_asset_id")
    jid, _ = jobs.enqueue(db, home, m)
    rep = _qa(jobs.run_job(db, home, jid))
    assert rep["technical_pass"], rep["checks"]



# ---------------- Bản 0.1.4: các điểm chặn trong phản biện V4 ----------------

def _outside_snapshot(d):
    return sorted(str(x.relative_to(d)) for x in Path(d).rglob("*"))


@pytest.mark.parametrize("where", ["thu_muc_hash", "vung_nhap", "kho_goc", "tep_dich"])
def test_P0_import_refuses_links_in_store(env, tmp_path, where):
    """Thành phần trong kho bị thay bằng symlink trỏ ra ngoài: từ chối, không ghi/đọc gì ngoài kho."""
    import hashlib
    import shutil as sh
    db, home = env
    src = demo_image(tmp_path / "nguon.png", 64, 64, "A")
    digest = hashlib.sha256(src.read_bytes()).hexdigest()
    outside = tmp_path / "ngoai_kho"
    outside.mkdir()
    bait = outside / "khong_duoc_dung.png"
    bait.write_bytes(b"giu nguyen")
    store = home / "assets" / "original"
    if where == "thu_muc_hash":
        dir_link((store / digest[:2]), outside)
    elif where == "vung_nhap":
        dir_link((store / ".nhap"), outside)
    elif where == "kho_goc":
        sh.rmtree(store)
        dir_link(store, outside)
    else:
        (store / digest[:2]).mkdir()
        file_link((store / digest[:2] / (digest + ".png")), bait)
    before = _outside_snapshot(outside)
    with pytest.raises(AssetError, match="liên kết"):
        import_asset(db, home, src)
    assert _outside_snapshot(outside) == before
    assert bait.read_bytes() == b"giu nguyen"
    assert db.one("SELECT COUNT(*) n FROM assets")["n"] == 0


def test_P0_verify_asset_rejects_link_component(env, tmp_path):
    import shutil as sh
    db, home = env
    aid, _ = import_asset(db, home, demo_image(tmp_path / "b.png", 64, 64, "B"))
    stored = Path(db.one("SELECT stored_path FROM assets WHERE id=?", (aid,))["stored_path"])
    outside = tmp_path / "ngoai"
    sh.move(str(stored.parent), str(outside))
    dir_link(stored.parent, outside)  # nội dung y hệt nhưng nằm ngoài kho
    with pytest.raises(AssetError, match="liên kết"):
        verify_asset(db, aid)


def test_P0_export_staging_link_refused(env, tmp_path):
    db, home = env
    ids = make_demo_assets(db, home)
    jid, _ = jobs.enqueue(db, home, _small(ids, pid="lienket", n=1))
    outside = tmp_path / "ngoai_xuat"
    outside.mkdir()
    dir_link((home / "exports" / ".staging"), outside)
    from app.safepath import UnsafePath
    with pytest.raises(UnsafePath):
        jobs.run_job(db, home, jid)
    assert list(outside.iterdir()) == []
    assert db.one("SELECT status FROM jobs WHERE id=?", (jid,))["status"] == "failed"


def test_P0_windows_reparse_point_counts_as_link(monkeypatch, tmp_path):
    """Windows: junction/reparse point không phải symlink theo POSIX nhưng phải bị coi là liên kết."""
    import stat as st_mod
    from app import safepath

    class FakeStat:
        st_mode = st_mod.S_IFDIR | 0o755
        st_file_attributes = 0x400
    monkeypatch.setattr(safepath.os, "lstat", lambda p: FakeStat())
    assert safepath.is_link(tmp_path)


def _expire_now(db_path, jid):
    from app.storage import DB
    d = DB(db_path)
    d.x("UPDATE jobs SET lease_until=0 WHERE id=?", (jid,))
    d.close()


def test_P1_lease_expired_before_error_handler_keeps_state(env, monkeypatch):
    db, home = env
    ids = make_demo_assets(db, home)
    jid, _ = jobs.enqueue(db, home, _small(ids, pid="hethan-loi", n=1))
    monkeypatch.setattr(jobs, "HB_EVERY", 3600)

    def boom(*a, **k):
        _expire_now(db.path, jid)
        raise ValueError("lỗi giả lập sau khi mất lease")
    monkeypatch.setattr(render, "render_scene", boom)
    with pytest.raises(jobs.LostLease):
        jobs.run_job(db, home, jid)
    row = db.one("SELECT status, worker_id FROM jobs WHERE id=?", (jid,))
    assert row["status"] == "running" and row["worker_id"]  # worker mất quyền không được đổi trạng thái
    assert jobs.recover_stale(db) == 1
    assert db.one("SELECT status FROM jobs WHERE id=?", (jid,))["status"] == "pending"


def test_P1_lease_expired_before_cancel_keeps_state(env, monkeypatch):
    db, home = env
    ids = make_demo_assets(db, home)
    jid, _ = jobs.enqueue(db, home, _small(ids, pid="hethan-huy", n=1))
    monkeypatch.setattr(jobs, "HB_EVERY", 3600)

    def cancel_after_expiry():
        _expire_now(db.path, jid)
        return True
    with pytest.raises(jobs.LostLease):
        jobs.run_job(db, home, jid, should_cancel=cancel_after_expiry)
    assert db.one("SELECT status FROM jobs WHERE id=?", (jid,))["status"] == "running"
    assert jobs.recover_stale(db) == 1


@pytest.mark.parametrize("stage", ["finalize", "qa"])
def test_P1_old_worker_paused_late_cannot_touch_new_package(env, monkeypatch, stage):
    """A dừng đúng lúc chuẩn âm thanh/QA, mất lease; B nhận lại, dựng, công bố; A chạy tiếp: bị chặn, không đổi DB/gói B."""
    db, home = env
    from app.storage import DB
    ids = make_demo_assets(db, home)
    jid, _ = jobs.enqueue(db, home, _small(ids, pid="cham-" + stage, n=1))
    monkeypatch.setattr(jobs, "HB_EVERY", 3600)
    gate, paused = threading.Event(), threading.Event()
    mod, name = (render, "finalize") if stage == "finalize" else (qa, "run_qa")
    real = getattr(mod, name)
    first = {"done": False}

    def maybe_pause(*a, **k):
        if not first["done"]:
            first["done"] = True
            paused.set()
            gate.wait(120)
        return real(*a, **k)
    monkeypatch.setattr(mod, name, maybe_pause)
    res = {}
    dba = DB(db.path)

    def run_a():
        try:
            res["a"] = jobs.run_job(dba, home, jid)
        except Exception as e:
            res["a"] = e
    ta = threading.Thread(target=run_a)
    ta.start()
    assert paused.wait(120)
    db.x("UPDATE jobs SET lease_until=0 WHERE id=?", (jid,))
    jobs.recover_stale(db)
    db.x("UPDATE jobs SET next_try_at=0 WHERE id=?", (jid,))
    out_b = Path(jobs.run_job(db, home, jid))
    snap = {f: sha256_file(out_b / f) for f in jobs.EXPORT_FILES}
    cols = "status, output_dir, package_json, worker_id, lease_until, progress, error, rules_hash"
    row_b = dict(db.one(f"SELECT {cols} FROM jobs WHERE id=?", (jid,)))
    gate.set()
    ta.join(180)
    dba.close()
    assert isinstance(res["a"], jobs.LostLease), res["a"]
    assert {f: sha256_file(out_b / f) for f in jobs.EXPORT_FILES} == snap
    assert dict(db.one(f"SELECT {cols} FROM jobs WHERE id=?", (jid,))) == row_b
    assert row_b["status"] == "waiting_review"


@pytest.mark.parametrize("field", ["holder", "evidence"])
def test_P1_approval_invalid_after_holder_or_evidence_change(env, tmp_path, field):
    db, home = env
    jid, aid, _ = _approved_job(db, home, tmp_path)
    kw = {"holder": "Sanest", "evidence": "ref:hop-dong"}
    kw[field] = "ref:giá trị khác" if field == "evidence" else "giá trị khác"
    set_rights(db, aid, "owned", **kw)  # trạng thái vẫn 'owned'
    assert not jobs.verify_approval(db, jid, "commercial")
    assert not jobs.verify_approval(db, jid, "technical")


def test_P1_approval_invalid_when_evidence_missing(env, tmp_path):
    db, home = env
    jid, aid, _ = _approved_job(db, home, tmp_path)
    db.x("UPDATE rights SET evidence_path=NULL WHERE id=(SELECT rights_id FROM assets WHERE id=?)", (aid,))
    assert not jobs.verify_approval(db, jid, "commercial")
    with pytest.raises(ValueError, match="chứng từ"):
        jobs.approve(db, jid, "Anh Huy", "commercial", confirm=True, human_checks={k: True for k in jobs.HUMAN_CHECKS})


def test_P1_approval_fails_closed_on_corrupt_claims_file(env, tmp_path):
    db, home = env
    jid, _, _ = _approved_job(db, home, tmp_path)
    (home / "config" / "approved_claims.json").write_text("{hỏng", encoding="utf-8")
    assert not jobs.verify_approval(db, jid, "commercial")
    with pytest.raises(ValueError):
        jobs.approve(db, jid, "Anh Huy", "commercial", confirm=True, human_checks={k: True for k in jobs.HUMAN_CHECKS})


def test_P1_approval_record_anchors_full_rights_snapshot(env, tmp_path):
    db, home = env
    jid, aid, _ = _approved_job(db, home, tmp_path)
    rec = json.loads(db.one("SELECT approvals_json FROM jobs WHERE id=?", (jid,))["approvals_json"])[-1]
    assert rec["rights"][str(aid)]["holder"] == "Sanest" and rec["rights"][str(aid)]["evidence_path"] == "ref:hop-dong"
    assert all(rec["human_checks"][k] is True for k in jobs.HUMAN_CHECKS)


def test_compact_words_and_tags_scanned(tmp_path):
    bad = ["tangdekhang", "TANGDEKHANG", "giamgia50", "#boibo", "camket100", "#tangcuongdekhang", "50k", "#sale50"]
    good = ["depdang", "quatet", "sanest", "tet2027", "hanoi", "giadinh", "salerno", "wholesale", "Tết đoàn viên"]
    for w in bad:
        assert qa.scan_claims([w]), w
    for w in good:
        assert not qa.scan_claims([w]), w
    cap = tmp_path / "caption.txt"
    cap.write_text("Quà Tết đoàn viên\n#quatet #tangdekhang", encoding="utf-8")
    m = {"scenes": [{"caption": "Chúc mừng năm mới"}], "title": "Quà Tết"}
    assert qa.scan_claims(qa.content_texts(m, cap))


# ---------------- Bản 0.1.5: các điểm chặn trong phản biện V5 ----------------

def test_P0_logs_link_nothing_written_outside(env, tmp_path):
    import shutil as sh
    db, home = env
    ids = make_demo_assets(db, home)
    jid, _ = jobs.enqueue(db, home, _small(ids, pid="log-lienket", n=1))
    outside = tmp_path / "ngoai_log"
    outside.mkdir()
    sh.rmtree(home / "logs")
    dir_link((home / "logs"), outside)
    from app.safepath import UnsafePath
    with pytest.raises(UnsafePath):
        jobs.run_job(db, home, jid)
    assert list(outside.iterdir()) == []
    assert db.one("SELECT status FROM jobs WHERE id=?", (jid,))["status"] == "failed"


def test_P0_staging_link_with_log_bait_untouched(env, tmp_path):
    db, home = env
    ids = make_demo_assets(db, home)
    jid, _ = jobs.enqueue(db, home, _small(ids, pid="moi-log", n=1))
    outside = tmp_path / "ngoai_xuat2"
    outside.mkdir()
    bait = tmp_path / "moi.txt"
    bait.write_bytes(b"nguyen ven")
    st0 = bait.stat()
    dir_link((home / "exports" / ".staging"), outside)
    for name in (f"job{jid:05d}.log",):
        file_link((home / "logs" / name), bait)
    from app.safepath import UnsafePath
    with pytest.raises(UnsafePath):
        jobs.run_job(db, home, jid)
    assert bait.read_bytes() == b"nguyen ven" and bait.stat().st_mtime_ns == st0.st_mtime_ns
    assert list(outside.iterdir()) == []


def test_P0_data_home_refuses_linked_subdir(tmp_path, monkeypatch):
    home = tmp_path / "goc moi"
    home.mkdir()
    outside = tmp_path / "ngoai_assets"
    outside.mkdir()
    dir_link((home / "assets"), outside)
    monkeypatch.setenv("AIVSP_HOME", str(home))
    from app.paths import data_home
    from app.safepath import UnsafePath
    with pytest.raises(UnsafePath):
        data_home()
    assert list(outside.iterdir()) == []


def test_P0_log_append_refuses_link(tmp_path):
    from app.safepath import open_append, UnsafePath
    bait = tmp_path / "moi.log"
    bait.write_bytes(b"x")
    link = tmp_path / "job.log"
    file_link(link, bait)
    with pytest.raises((UnsafePath, OSError)):
        open_append(link)
    assert bait.read_bytes() == b"x"
    with open_append(tmp_path / "that.log") as f:
        f.write("ổn")
    assert (tmp_path / "that.log").read_text(encoding="utf-8") == "ổn"


def test_P1_verify_is_atomic_against_concurrent_rights_change(env, tmp_path, monkeypatch):
    """Đúng lúc verify đang quét cụm từ, kết nối khác cố đổi chủ sở hữu: lệnh ghi bị chặn cho tới khi verify xong,
    nên verify không thể kết luận trên dữ liệu lệch; ngay sau khi đổi thì verify trả False."""
    import sqlite3
    db, home = env
    jid, aid, _ = _approved_job(db, home, tmp_path)
    real = qa.scan_claims
    seen = {}

    def hook(*a, **k):
        if "blocked" not in seen:
            other = sqlite3.connect(db.path, timeout=0.3, isolation_level=None)
            try:
                other.execute("UPDATE rights SET holder='Người khác' WHERE id=(SELECT rights_id FROM assets WHERE id=?)", (aid,))
                seen["blocked"] = False
            except sqlite3.OperationalError:
                seen["blocked"] = True
            finally:
                other.close()
        return real(*a, **k)
    monkeypatch.setattr(qa, "scan_claims", hook)
    assert jobs.verify_approval(db, jid, "commercial")
    assert seen["blocked"] is True
    monkeypatch.setattr(qa, "scan_claims", real)
    set_rights(db, aid, "owned", holder="Người khác", evidence="ref:hop-dong")
    assert not jobs.verify_approval(db, jid, "commercial")


def test_P1_file_evidence_hash_checked(env, tmp_path):
    db, home = env
    ev = tmp_path / "Hợp đồng ảnh.pdf"
    ev.write_bytes(b"%PDF-1.4 hop dong gia lap")
    src = demo_image(tmp_path / "sp2.png", 300, 300, "SP")
    aid, _ = import_asset(db, home, src, rights_status="licensed", holder="Sanest", evidence=str(ev))
    rec = db.one("SELECT r.evidence_path FROM assets a JOIN rights r ON r.id=a.rights_id WHERE a.id=?", (aid,))["evidence_path"]
    assert rec.startswith("file:")
    ev.unlink()  # tệp gốc của anh có thể bị dời; bản lưu trong kho vẫn giữ
    m = {"schema": 1, "project_id": "chungtu", "title": "Quà Tết", "format": {"aspect": "1:1"}, "budget_vnd": 0,
         "scenes": [{"id": "s1", "duration_ms": 800, "visual_asset_id": aid, "caption": "Quà Tết đoàn viên"}]}
    jid, _ = jobs.enqueue(db, home, m)
    jobs.run_job(db, home, jid)
    r = jobs.approve(db, jid, "Anh Huy", "commercial", confirm=True, human_checks={k: True for k in jobs.HUMAN_CHECKS})
    assert "hash" in r["evidence_check"][str(aid)]
    assert jobs.verify_approval(db, jid, "commercial")
    stored = home / "evidence" / rec[5:7] / rec[5:]
    stored.chmod(0o644)
    stored.write_bytes(b"bi sua")
    assert not jobs.verify_approval(db, jid, "commercial")
    stored.unlink()
    assert not jobs.verify_approval(db, jid, "commercial")


def test_P1_reference_evidence_marked_metadata_only(env, tmp_path):
    db, home = env
    jid, aid, _ = _approved_job(db, home, tmp_path)
    rec = json.loads(db.one("SELECT approvals_json FROM jobs WHERE id=?", (jid,))["approvals_json"])[-1]
    assert "mã tham chiếu" in rec["evidence_check"][str(aid)]


# ---------------- Bản 0.1.6: các điểm chặn trong phản biện V6 ----------------

def test_P0_demo_assets_not_written_through_links(env, tmp_path):
    db, home = env
    bait = tmp_path / "moi.png"
    bait.write_bytes(b"giu nguyen")
    st0 = bait.stat()
    src = home / "cache" / "demo_src"
    src.mkdir(parents=True, exist_ok=True)
    for name in ("demo_nen_1.png", "demo_nen_2.png", "demo_nen_3.png", "demo_nhac.wav"):
        file_link((src / name), bait)
    ids = make_demo_assets(db, home)
    assert len(ids) == 4
    assert bait.read_bytes() == b"giu nguyen" and bait.stat().st_mtime_ns == st0.st_mtime_ns


@pytest.mark.parametrize("which", ["", "-wal", "-shm", "-journal"])
def test_P0_database_refuses_links(tmp_path, which):
    from app.storage import DB
    from app.safepath import UnsafePath
    d = tmp_path / "db"
    d.mkdir()
    bait = tmp_path / "moi.sqlite3"
    bait.write_bytes(b"")
    file_link((d / ("studio.sqlite3" + which)), bait)
    with pytest.raises(UnsafePath):
        DB(d / "studio.sqlite3")
    assert bait.read_bytes() == b""


def test_P0_approval_json_not_written_through_link(env, tmp_path):
    db, home = env
    ids = make_demo_assets(db, home)
    jid, _ = jobs.enqueue(db, home, _small(ids, pid="duyet-lienket", n=1))
    out = Path(jobs.run_job(db, home, jid))
    bait = tmp_path / "moi.json"
    bait.write_bytes(b"giu nguyen")
    st0 = bait.stat()
    file_link((out / "approval.json"), bait)
    jobs.approve(db, jid, "Anh Huy", "technical", confirm=True)
    assert bait.read_bytes() == b"giu nguyen" and bait.stat().st_mtime_ns == st0.st_mtime_ns
    assert not (out / "approval.json").is_symlink()
    assert json.loads((out / "approval.json").read_text(encoding="utf-8"))["approvals"][0]["kind"] == "technical"
    assert jobs.verify_approval(db, jid, "technical")


def test_P1_evidence_must_be_existing_file_or_explicit_reference(env, tmp_path):
    db, home = env
    src = demo_image(tmp_path / "c.png", 64, 64, "C")
    for bad in (str(tmp_path / "khong_co.pdf"), "hop-dong.pdf", "chứng từ tự do", "ref:", "file:" + "a" * 64):
        with pytest.raises(AssetError):
            import_asset(db, home, src, rights_status="licensed", holder="Sanest", evidence=bad)
    assert db.one("SELECT COUNT(*) n FROM assets")["n"] == 0
    aid, _ = import_asset(db, home, src, rights_status="licensed", holder="Sanest", evidence="ref:HĐ-2026-01")
    with pytest.raises(AssetError, match="Không thấy"):
        set_rights(db, aid, "licensed", holder="Sanest", evidence=str(tmp_path / "mat.pdf"))
    rec = db.one("SELECT r.evidence_path FROM assets a JOIN rights r ON r.id=a.rights_id WHERE a.id=?", (aid,))
    assert rec["evidence_path"] == "ref:HĐ-2026-01"


# ---------------- Bản 0.1.7: các điểm chặn trong phản biện V7 ----------------

@pytest.mark.parametrize("which", ["", "-wal"])
def test_P0_database_refuses_hard_links(tmp_path, which):
    import os
    import sqlite3
    from app.storage import DB
    from app.safepath import UnsafePath
    d = tmp_path / "db"
    d.mkdir()
    bait = tmp_path / "moi.sqlite3"
    sqlite3.connect(bait).close()
    raw0, st0 = bait.read_bytes(), bait.stat()
    os.link(bait, d / ("studio.sqlite3" + which))
    with pytest.raises(UnsafePath, match="liên kết cứng"):
        DB(d / "studio.sqlite3")
    assert bait.read_bytes() == raw0 and bait.stat().st_mtime_ns == st0.st_mtime_ns
    c = sqlite3.connect(bait)
    assert c.execute("SELECT COUNT(*) FROM sqlite_master").fetchone()[0] == 0
    c.close()


def test_P0_log_append_refuses_hard_link(tmp_path):
    import os
    from app.safepath import open_append, UnsafePath
    bait = tmp_path / "moi.log"
    bait.write_bytes(b"x")
    os.link(bait, tmp_path / "job.log")
    with pytest.raises(UnsafePath):
        open_append(tmp_path / "job.log")
    assert bait.read_bytes() == b"x"


def test_P1_legacy_unclassified_evidence_fails_closed(env, tmp_path):
    """Dòng quyền từ CSDL cũ có chứng từ là đường dẫn PDF tuyệt đối (thiếu tệp): không được duyệt thương mại,
    bản duyệt cũ không còn hiệu lực; phải nhập lại chứng từ."""
    db, home = env
    jid, aid, _ = _approved_job(db, home, tmp_path)
    legacy = str(tmp_path / "hop_dong_cu.pdf")
    db.x("UPDATE rights SET evidence_path=? WHERE id=(SELECT rights_id FROM assets WHERE id=?)", (legacy, aid))
    assert not jobs.verify_approval(db, jid, "commercial")
    with pytest.raises(ValueError, match="dạng cũ"):
        jobs.approve(db, jid, "Anh Huy", "commercial", confirm=True, human_checks={k: True for k in jobs.HUMAN_CHECKS})
    row = db.one("SELECT r.evidence_path FROM assets a JOIN rights r ON r.id=a.rights_id WHERE a.id=?", (aid,))
    assert row["evidence_path"] == legacy  # không tự đổi thành mã tham chiếu
    set_rights(db, aid, "owned", holder="Sanest", evidence="ref:hop-dong-moi")
    jobs.approve(db, jid, "Anh Huy", "commercial", confirm=True, human_checks={k: True for k in jobs.HUMAN_CHECKS})
    assert jobs.verify_approval(db, jid, "commercial")


def test_P0_store_refuses_hard_linked_destination(env, tmp_path):
    """Tệp đích trong kho là liên kết cứng tới tệp ngoài: không chmod, không ghi; tệp ngoài giữ nguyên quyền và nội dung."""
    import hashlib
    import os
    db, home = env
    src = demo_image(tmp_path / "hl.png", 64, 64, "H")
    digest = hashlib.sha256(src.read_bytes()).hexdigest()
    bait = tmp_path / "moi.png"
    bait.write_bytes(b"giu nguyen")
    bait.chmod(0o444)
    mode0 = bait.stat().st_mode
    d = home / "assets" / "original" / digest[:2]
    d.mkdir(parents=True)
    os.link(bait, d / (digest + ".png"))
    with pytest.raises(AssetError, match="liên kết cứng"):
        import_asset(db, home, src)
    assert bait.read_bytes() == b"giu nguyen" and bait.stat().st_mode == mode0


# ---------------- Bản 0.1.8: điểm chặn trong phản biện V8 ----------------

@pytest.mark.parametrize("legacy", ["ref:", "generated:", "ref:   ", "generated: "])
def test_P1_legacy_empty_reference_fails_closed(env, tmp_path, legacy):
    db, home = env
    jid, aid, _ = _approved_job(db, home, tmp_path)
    db.x("UPDATE rights SET evidence_path=? WHERE id=(SELECT rights_id FROM assets WHERE id=?)", (legacy, aid))
    assert not jobs.verify_approval(db, jid, "commercial")
    with pytest.raises(ValueError, match="trống"):
        jobs.approve(db, jid, "Anh Huy", "commercial", confirm=True, human_checks={k: True for k in jobs.HUMAN_CHECKS})



# ---------------- Bản 0.1.9: kiểm trên Windows thật ----------------

def test_P0_real_directory_junction_refused(env, tmp_path):
    """Trên Windows dùng junction THẬT (trên Linux dùng symlink thư mục): thư mục hash trong kho trỏ ra ngoài -> từ chối."""
    import hashlib
    db, home = env
    src = demo_image(tmp_path / "jn.png", 64, 64, "J")
    digest = hashlib.sha256(src.read_bytes()).hexdigest()
    outside = tmp_path / "ngoai_junction"
    outside.mkdir()
    dir_link(home / "assets" / "original" / digest[:2], outside, junction=True)
    from app.safepath import is_link
    assert is_link(home / "assets" / "original" / digest[:2])
    with pytest.raises(AssetError, match="liên kết"):
        import_asset(db, home, src)
    assert list(outside.iterdir()) == []
