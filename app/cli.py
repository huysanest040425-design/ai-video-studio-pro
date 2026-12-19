"""Dòng lệnh: doctor | demo | render <manifest.json> | batch <file.csv> | resume | approve <job>."""
import argparse
import csv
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


def batch_manifests(db, home, csv_path):
    """CSV: title,aspect,captions (phân cách |),image (tùy chọn),seconds_per_scene."""
    out = []
    with open(csv_path, encoding="utf-8-sig", newline="") as f:
        for i, row in enumerate(csv.DictReader(f), 1):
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
            out.append({"schema": 1, "project_id": f"batch-{Path(csv_path).stem}-{i}", "title": row.get("title", ""),
                        "format": {"aspect": row.get("aspect") or "9:16", "fps": 30}, "scenes": scenes, "budget_vnd": 0})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(prog="aivsp", description=f"{APP_NAME} {__version__}")
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("doctor")
    d = sub.add_parser("demo")
    d.add_argument("--aspect", default="9:16", choices=["9:16", "16:9", "4:5", "1:1"])
    r = sub.add_parser("render")
    r.add_argument("manifest")
    b = sub.add_parser("batch")
    b.add_argument("csv")
    sub.add_parser("resume")
    a = sub.add_parser("approve")
    a.add_argument("job", type=int)
    sub.add_parser("jobs")
    args = ap.parse_args(argv)
    home = data_home()

    if args.cmd == "doctor":
        rep = doctor.check()
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return 0 if rep["ready"] else 2
    db = _db(home)
    if args.cmd == "demo":
        ids = make_demo_assets(db, home)
        m = demo_manifest(ids, args.aspect, project_id=f"demo-{args.aspect.replace(':', 'x')}")
        jid, _ = jobs.enqueue(db, home, m)
        out = jobs.run_job(db, home, jid, lambda p, msg: _print_progress(jid, p, msg))
        print(f"Xong: {out}")
        print(json.loads((Path(out) / "qa_report.json").read_text(encoding="utf-8"))["verdict"])
        return 0
    if args.cmd == "render":
        m = json.loads(Path(args.manifest).read_text(encoding="utf-8"))
        jid, _ = jobs.enqueue(db, home, m)
        print(jobs.run_job(db, home, jid, lambda p, msg: _print_progress(jid, p, msg)))
        return 0
    if args.cmd == "batch":
        for m in batch_manifests(db, home, args.csv):
            try:
                jobs.enqueue(db, home, m)
            except Exception as e:
                print(f"Bỏ qua {m['project_id']}: {e}")
        res = jobs.run_pending(db, home, _print_progress)
        for jid, (st, info) in res.items():
            print(f"job {jid}: {st} {info}")
        return 0 if all(st == "ok" for st, _ in res.values()) else 1
    if args.cmd == "resume":
        res = jobs.run_pending(db, home, _print_progress)
        print(res)
        return 0
    if args.cmd == "approve":
        jobs.approve(db, args.job)
        print("Đã duyệt")
        return 0
    if args.cmd == "jobs":
        for r in db.q("SELECT id, project_id, status, progress, error, output_dir FROM jobs ORDER BY id"):
            print(dict(r))
        return 0


if __name__ == "__main__":
    sys.exit(main())
