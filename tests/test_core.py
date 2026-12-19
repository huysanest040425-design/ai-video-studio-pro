"""Kiểm thử tương ứng ma trận T01-T20 trong hồ sơ kỹ thuật (phần áp dụng cho G0-G1)."""
import json
import sqlite3
from pathlib import Path

import pytest

from app import jobs, qa, doctor
from app.assets import import_asset, sha256_file
from app.demo import make_demo_assets, demo_manifest
from app.manifest import validate, ManifestError
from app import ffmpeg as ff


def _small(ids, aspect="9:16", pid="t"):
    m = demo_manifest(ids, aspect, pid)
    m["scenes"] = [dict(s, duration_ms=1000) for s in m["scenes"][:2]]
    return m


def test_T01_doctor_runs(env):
    r = doctor.check()
    assert r["ffmpeg"] and r["unicode_path_ok"] and r["font"]


def test_T03_three_formats_offline(env):
    db, home = env
    ids = make_demo_assets(db, home)
    sizes = {"9:16": (1080, 1920), "16:9": (1920, 1080), "4:5": (1080, 1350)}
    for asp, (w, h) in sizes.items():
        jid, _ = jobs.enqueue(db, home, _small(ids, asp, "fmt-" + asp.replace(":", "x")))
        out = Path(jobs.run_job(db, home, jid))
        for f in jobs.EXPORT_FILES:
            assert (out / f).exists(), f
        v = [s for s in ff.probe(out / "video.mp4")["streams"] if s["codec_type"] == "video"][0]
        assert (v["width"], v["height"]) == (w, h)
        rep = json.loads((out / "qa_report.json").read_text(encoding="utf-8"))
        assert rep["technical_pass"], rep
        assert db.one("SELECT status FROM jobs WHERE id=?", (jid,))["status"] == "waiting_review"


def test_T04_dedupe_and_source_untouched(env, tmp_path):
    db, home = env
    from app.textimg import demo_image
    p = demo_image(tmp_path / "a.png", 200, 200, "A")
    before = sha256_file(p)
    a1, new1 = import_asset(db, home, p)
    copy = tmp_path / "b copy.png"
    copy.write_bytes(Path(p).read_bytes())
    a2, new2 = import_asset(db, home, copy)
    assert new1 and not new2 and a1 == a2
    assert sha256_file(p) == before


def test_manifest_validation(env):
    db, home = env
    ids = make_demo_assets(db, home)
    m = _small(ids)
    m["scenes"][0]["duration_ms"] = 0
    with pytest.raises(ManifestError):
        validate(m)
    m = _small(ids)
    m["budget_vnd"] = 50000
    with pytest.raises(ManifestError, match="duyệt"):
        validate(m)
    m = _small(ids)
    m["scenes"][0]["visual_asset_id"] = 9999
    with pytest.raises(ManifestError, match="không tồn tại"):
        validate(m, lambda i: db.one("SELECT 1 FROM assets WHERE id=?", (i,)) is not None)


def test_T06_rights_unknown_blocks_commercial(env, tmp_path):
    db, home = env
    from app.textimg import demo_image
    aid, _ = import_asset(db, home, demo_image(tmp_path / "x.png", 400, 400, "X"))  # quyền unknown
    m = {"schema": 1, "project_id": "rights", "title": "Thử quyền", "format": {"aspect": "1:1"},
         "scenes": [{"id": "s1", "duration_ms": 1000, "visual_asset_id": aid, "caption": "Xin chào"}], "budget_vnd": 0}
    jid, _ = jobs.enqueue(db, home, m)
    rep = json.loads((Path(jobs.run_job(db, home, jid)) / "qa_report.json").read_text(encoding="utf-8"))
    assert rep["technical_pass"] and not rep["commercial_ok"]


def test_T07_batch_isolates_failure(env, tmp_path):
    db, home = env
    ids = make_demo_assets(db, home)
    bad = tmp_path / "hong.mp4"
    bad.write_bytes(b"day khong phai video")
    bid, _ = import_asset(db, home, bad)
    for i in range(4):
        m = _small(ids, pid=f"b{i}")
        m["title"] = f"Video {i}"
        jobs.enqueue(db, home, m)
    m = _small(ids, pid="b-hong")
    m["scenes"][0]["visual_asset_id"] = bid
    jobs.enqueue(db, home, m)
    res = jobs.run_pending(db, home)
    oks = [k for k, (s, _) in res.items() if s == "ok"]
    errs = [k for k, (s, _) in res.items() if s == "error"]
    assert len(oks) == 4 and len(errs) == 1
    row = db.one("SELECT status, error FROM jobs WHERE id=?", (errs[0],))
    assert row["error"]


def test_idempotent_enqueue(env):
    db, home = env
    ids = make_demo_assets(db, home)
    a, n1 = jobs.enqueue(db, home, _small(ids, pid="same"))
    b, n2 = jobs.enqueue(db, home, _small(ids, pid="same"))
    assert a == b and n1 and not n2


def test_T08_resume_after_crash(env):
    db, home = env
    ids = make_demo_assets(db, home)
    jid, _ = jobs.enqueue(db, home, _small(ids, pid="crash"))
    calls = {"n": 0}

    def cancel_after_first():
        calls["n"] += 1
        return calls["n"] > 1
    with pytest.raises(jobs.Cancelled):
        jobs.run_job(db, home, jid, should_cancel=cancel_after_first)
    done = db.q("SELECT step FROM job_steps WHERE job_id=? AND status='succeeded'", (jid,))
    assert len(done) == 1
    # mô phỏng app bị tắt giữa chừng: job kẹt 'running' với lease đã hết hạn
    db.x("UPDATE jobs SET status='running', lease_until=0 WHERE id=?", (jid,))
    assert jobs.recover_stale(db) == 1
    res = jobs.run_pending(db, home)
    assert res[jid][0] == "ok"
    first = db.one("SELECT started_at FROM job_steps WHERE job_id=? ORDER BY id LIMIT 1", (jid,))
    assert first is not None


def test_T18_forbidden_claims_detected():
    hits = qa.scan_claims(["Giảm giá 30% chỉ 450.000đ", "Yến giúp tăng đề kháng", "Món quà ý nghĩa"])
    labels = {h["label"] for h in hits}
    assert {"phần trăm/ưu đãi", "giá tiền", "công dụng sức khỏe"} <= labels
    assert not qa.scan_claims(["Hộp quà trao yêu thương"])


def test_T18_claim_in_video_fails_qa(env):
    db, home = env
    ids = make_demo_assets(db, home)
    m = _small(ids, pid="claim")
    m["scenes"][1]["caption"] = "Chỉ 450.000đ, giảm 20%"
    jid, _ = jobs.enqueue(db, home, m)
    jobs.run_job(db, home, jid)
    assert db.one("SELECT status FROM jobs WHERE id=?", (jid,))["status"] == "failed"


def test_approval_records_hash(env):
    db, home = env
    ids = make_demo_assets(db, home)
    jid, _ = jobs.enqueue(db, home, _small(ids, pid="duyet"))
    out = Path(jobs.run_job(db, home, jid))
    jobs.approve(db, jid)
    ap = json.loads((out / "approval.json").read_text(encoding="utf-8"))
    assert ap["video_sha256"] == sha256_file(out / "video.mp4")
    with pytest.raises(ValueError):
        jobs.approve(db, jid)


def test_T17_csv_batch_and_vietnamese_paths(env, tmp_path):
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


def test_voice_track_and_loudness(env, tmp_path):
    db, home = env
    from app.demo import tone_wav
    ids = make_demo_assets(db, home)
    vid, _ = import_asset(db, home, tone_wav(tmp_path / "giong.wav", seconds=0.7), rights_status="owned")
    m = _small(ids, pid="voice")
    m["scenes"][0]["voice_asset_id"] = vid
    m.pop("music_asset_id")
    jid, _ = jobs.enqueue(db, home, m)
    out = Path(jobs.run_job(db, home, jid))
    rep = json.loads((out / "qa_report.json").read_text(encoding="utf-8"))
    assert rep["technical_pass"], rep["checks"]
