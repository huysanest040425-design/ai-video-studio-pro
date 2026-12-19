"""Dòng lệnh: doctor | demo | render <manifest.json> | batch <file.csv> | resume | approve <job>."""
import argparse
import csv
import re
import json
import sys
from pathlib import Path

from . import doctor, jobs, APP_NAME, __version__
from .assets import import_asset
from .demo import make_demo_assets, demo_manifest
from .paths import data_home
from .storage import DB


def _db(home):
    return DB(home / "db" / "studio.sqlite3")


def _print_progress(jid, p, msg):
    print(f"  [job {jid}] {p * 100:5.1f}%  {msg}", flush=True)


def batch_manifests(db, home, csv_path, errors=None):
    """CSV: title,aspect,captions (phân cách |),image (tùy chọn),seconds_per_scene. Dòng lỗi được ghi vào errors, không dừng cả lô."""
    out = []
    errors = errors if errors is not None else []
    stem = re.sub(r"[^A-Za-z0-9_-]", "", Path(csv_path).stem)[:20] or "csv"
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        for i, row in enumerate(csv.DictReader(f), 1):
            try:
                caps = [c.strip() for c in (row.get("captions") or "").split("|") if c.strip()]
                sec = int(float(row.get("seconds_per_scene") or 4) * 1000)
                img = (row.get("image") or "").strip()
                vis = None
                if img:
                    p = Path(img) if Path(img).is_absolute() else Path(csv_path).parent / img
                    vis, _ = import_asset(db, home, p, tags="batch")
                scenes = [{"id": f"s{k}", "duration_ms": sec, "caption": c, "motion": "zoom_in" if k % 2 else "zoom_out",
                           **({"visual_asset_id": vis} if vis else {"background": "0x1d2b53"})}
                          for k, c in enumerate(caps or [row.get("title", "")], 1)]
                out.append({"schema": 1, "project_id": f"batch-{stem}-{i}", "title": row.get("title", ""),
                            "format": {"aspect": row.get("aspect") or "9:16", "fps": 30}, "scenes": scenes, "budget_vnd": 0})
            except Exception as e:
                errors.append(f"dòng {i + 1}: {type(e).__name__}: {e}")
    return out


def _qa_ok(out):
    try:
        return json.loads((Path(out) / "qa_report.json").read_text(encoding="utf-8"))["technical_pass"]
    except Exception:
        return False


def _run_one(db, home, jid):
    """Exit 0 chỉ khi QA kỹ thuật đạt; 1 nếu QA chưa đạt hoặc lỗi."""
    try:
        out = jobs.run_job(db, home, jid, lambda p, msg: _print_progress(jid, p, msg))
    except jobs.NotClaimed:
        row = db.one("SELECT status, output_dir FROM jobs WHERE id=?", (jid,))
        print(f"Job {jid} đã có ({row['status']}): {row['output_dir']}")
        return 0 if row["status"] in ("waiting_review", "succeeded") else 1
    except Exception as e:
        print(f"LỖI: {type(e).__name__}: {e}")
        return 1
    rep = json.loads((Path(out) / "qa_report.json").read_text(encoding="utf-8"))
    print(f"Xong: {out}\n{rep['verdict']}")
    for c in rep["checks"]:
        if c["status"] != "PASS":
            print(f"  FAIL {c['name']}: {c['detail']}")
    return 0 if rep["technical_pass"] else 1


def main(argv=None):
    ap = argparse.ArgumentParser(prog="aivsp", description=f"{APP_NAME} {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    dp = sub.add_parser("doctor")
    dp.add_argument("--out", help="ghi kết quả JSON (UTF-8) ra tệp này")
    st = sub.add_parser("selftest")
    st.add_argument("--out", default="docs")
    d = sub.add_parser("demo")
    d.add_argument("--aspect", default="9:16", choices=["9:16", "16:9", "4:5", "1:1"])
    r = sub.add_parser("render")
    r.add_argument("manifest")
    b = sub.add_parser("batch")
    b.add_argument("csv")
    sub.add_parser("resume")
    a = sub.add_parser("approve")
    a.add_argument("job", type=int)
    a.add_argument("--nguoi-duyet", required=True)
    a.add_argument("--loai", choices=["technical", "commercial"], default="technical")
    a.add_argument("--xac-nhan", action="store_true", help="bắt buộc, để tránh duyệt nhầm")
    a.add_argument("--da-tu-kiem", action="store_true",
                   help="duyệt thương mại: xác nhận đã tự xem hình ảnh, nghe giọng nói, kiểm logo/bao bì, chữ và chính tả")
    sub.add_parser("jobs")
    args = ap.parse_args(argv)
    home = data_home()

    if args.cmd == "doctor":
        rep = doctor.check()
        txt = json.dumps(rep, ensure_ascii=False, indent=2)
        if args.out:
            from .safepath import write_text_replace
            Path(args.out).parent.mkdir(parents=True, exist_ok=True)
            write_text_replace(Path(args.out).parent, Path(args.out).name, txt)
        print(txt)
        return 0 if rep["ready"] else 2
    if args.cmd == "selftest":
        from . import selftest
        return selftest.main(args.out)
    db = _db(home)
    if args.cmd == "demo":
        ids = make_demo_assets(db, home)
        m = demo_manifest(ids, args.aspect, project_id=f"demo-{args.aspect.replace(':', 'x')}")
        jid, _ = jobs.enqueue(db, home, m)
        return _run_one(db, home, jid)
    if args.cmd == "render":
        m = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        jid, _ = jobs.enqueue(db, home, m)
        return _run_one(db, home, jid)
    if args.cmd == "batch":
        errs = []
        ms = batch_manifests(db, home, args.csv, errs)
        for e in errs:
            print(f"Bỏ qua {e}")
        bad = len(errs)
        for m in ms:
            try:
                jobs.enqueue(db, home, m)
            except Exception as e:
                bad += 1
                print(f"Bỏ qua {m['project_id']}: {e}")
        res = jobs.run_pending(db, home, _print_progress)
        for jid, (st, info) in res.items():
            ok = st == "ok" and _qa_ok(info)
            bad += 0 if ok else 1
            print(f"job {jid}: {'ĐẠT' if ok else 'CHƯA ĐẠT'} {info}")
        return 0 if bad == 0 else 1
    if args.cmd == "resume":
        res = jobs.run_pending(db, home, _print_progress)
        print(res)
        return 0 if all(st == "ok" and _qa_ok(i) for st, i in res.values()) else 1
    if args.cmd == "approve":
        try:
            hc = {k: True for k in jobs.HUMAN_CHECKS} if args.da_tu_kiem else None
            jobs.approve(db, args.job, args.nguoi_duyet, args.loai, confirm=args.xac_nhan, home=home, human_checks=hc)
        except ValueError as e:
            print(f"Không duyệt: {e}")
            return 1
        print("Đã duyệt")
        return 0
    if args.cmd == "jobs":
        for r in db.q("SELECT id, project_id, status, progress, error, output_dir FROM jobs ORDER BY id"):
            print(dict(r))
        return 0


if __name__ == "__main__":
    sys.exit(main())
