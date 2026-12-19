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
  lease_until REAL, error TEXT, output_dir TEXT, created_at REAL, updated_at REAL);
CREATE TABLE IF NOT EXISTS job_steps(
  id INTEGER PRIMARY KEY, job_id INTEGER REFERENCES jobs(id) ON DELETE CASCADE, step TEXT NOT NULL,
  status TEXT NOT NULL, output TEXT, error TEXT, started_at REAL, finished_at REAL,
  UNIQUE(job_id, step));
"""
SCHEMA_VERSION = "1"


class DB:
    def __init__(self, path):
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.path = str(path)
        self.conn = sqlite3.connect(self.path, timeout=30, isolation_level=None, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.execute("INSERT OR IGNORE INTO meta VALUES('schema_version', ?)", (SCHEMA_VERSION,))

    def q(self, sql, args=()):
        return self.conn.execute(sql, args).fetchall()

    def one(self, sql, args=()):
        return self.conn.execute(sql, args).fetchone()

    def x(self, sql, args=()):
        cur = self.conn.execute(sql, args)
        return cur.lastrowid

    def close(self):
        self.conn.close()


def now():
    return time.time()
