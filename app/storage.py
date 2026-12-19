"""SQLite: dự án, tài sản, quyền, job (bền vững, chịu tắt máy)."""
import sqlite3
import time
from pathlib import Path

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;
CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS rights(
  id INTEGER PRIMARY KEY, holder TEXT, category TEXT NOT NULL DEFAULT 'unknown',
  license_url TEXT, evidence_path TEXT, status TEXT NOT NULL DEFAULT 'unknown', notes TEXT);
CREATE TABLE IF NOT EXISTS assets(
  id INTEGER PRIMARY KEY, sha256 TEXT UNIQUE NOT NULL, stored_path TEXT NOT NULL,
  original_name TEXT, mime TEXT, kind TEXT, width INTEGER, height INTEGER, duration_ms INTEGER,
  tags TEXT, rights_id INTEGER REFERENCES rights(id), created_at REAL);
CREATE TABLE IF NOT EXISTS projects(
  id TEXT PRIMARY KEY, name TEXT NOT NULL, pipeline TEXT, status TEXT, manifest_json TEXT,
  created_at REAL, updated_at REAL);
CREATE TABLE IF NOT EXISTS jobs(
  id INTEGER PRIMARY KEY, project_id TEXT REFERENCES projects(id), idempotency_key TEXT UNIQUE,
  status TEXT NOT NULL, attempt INTEGER NOT NULL DEFAULT 0, progress REAL DEFAULT 0,
  lease_until REAL, error TEXT, output_dir TEXT, created_at REAL, updated_at REAL,
  manifest_json TEXT, manifest_hash TEXT, worker_id TEXT, next_try_at REAL DEFAULT 0,
  package_json TEXT, rules_hash TEXT, approvals_json TEXT);
CREATE TABLE IF NOT EXISTS job_steps(
  id INTEGER PRIMARY KEY, job_id INTEGER REFERENCES jobs(id) ON DELETE CASCADE, step TEXT NOT NULL,
  status TEXT NOT NULL, output TEXT, output_sha256 TEXT, error TEXT, started_at REAL, finished_at REAL,
  UNIQUE(job_id, step));
"""
SCHEMA_VERSION = "3"
RIGHTS = ("owned", "licensed", "cc_candidate", "public_domain_candidate", "unknown", "expired", "denied")
MIGRATIONS = [("jobs", "manifest_json", "TEXT"), ("jobs", "manifest_hash", "TEXT"), ("jobs", "worker_id", "TEXT"),
              ("jobs", "next_try_at", "REAL DEFAULT 0"), ("job_steps", "output_sha256", "TEXT"),
              ("jobs", "package_json", "TEXT"), ("jobs", "rules_hash", "TEXT"), ("jobs", "approvals_json", "TEXT")]


class DB:
    def __init__(self, path):
        from .safepath import check_db_files
        if not Path(path).parent.is_dir():
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        check_db_files(path)  # không mở CSDL qua liên kết (tệp chính lẫn -wal/-shm/-journal)
        self.path = str(path)
        self.conn = sqlite3.connect(self.path, timeout=30, isolation_level=None, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        check_db_files(path)  # kiểm lại sau khi mở (tệp đi kèm có thể vừa được tạo)
        self.conn.executescript(SCHEMA)
        for table, col, typ in MIGRATIONS:
            cols = {r[1] for r in self.conn.execute(f"PRAGMA table_info({table})")}
            if col not in cols:
                self.conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {typ}")
        self._backfill_v1()
        self.conn.execute("INSERT OR IGNORE INTO meta VALUES('schema_version', ?)", (SCHEMA_VERSION,))

    def _backfill_v1(self):
        """CSDL bản 0.1.0: job chưa có bản chụp manifest. Job đã xong giữ nguyên; job dở dang bị đánh dấu failed
        với hướng dẫn tạo lại, không chạy tiếp bằng dữ liệu không chắc chắn."""
        self.conn.execute("UPDATE jobs SET status='failed', error='Job từ bản 0.1.0 (thiếu bản chụp manifest): tạo lại từ Studio' "
                          "WHERE manifest_json IS NULL AND status IN ('pending','running')")
        self.conn.execute("UPDATE meta SET value=? WHERE key='schema_version'", (SCHEMA_VERSION,))

    def q(self, sql, args=()):
        return self.conn.execute(sql, args).fetchall()

    def one(self, sql, args=()):
        return self.conn.execute(sql, args).fetchone()

    def x(self, sql, args=()):
        cur = self.conn.execute(sql, args)
        return cur.lastrowid

    def tx(self):
        """Giao dịch ghi độc quyền (dùng: with db.tx(): ...)."""
        return _Tx(self.conn)

    def close(self):
        self.conn.close()


def now():
    return time.time()


class _Tx:
    def __init__(self, conn):
        self.conn = conn

    def __enter__(self):
        self.conn.execute("BEGIN IMMEDIATE")
        return self.conn

    def __exit__(self, et, ev, tb):
        self.conn.execute("ROLLBACK" if et else "COMMIT")
        return False
