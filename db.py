"""
SQLite database for tracking job listings.
"""
import sqlite3
import json
from datetime import datetime
from config import DB_PATH


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def init_db():
    conn = get_conn()
    conn.executescript("""
        CREATE TABLE IF NOT EXISTS jobs (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            job_id TEXT UNIQUE NOT NULL,
            source TEXT NOT NULL,
            title TEXT,
            company TEXT,
            location TEXT,
            url TEXT,
            description TEXT,
            salary TEXT,
            date_posted TEXT,
            date_found TEXT DEFAULT (datetime('now')),
            relevance_score INTEGER DEFAULT 0,
            ai_analysis TEXT,
            resume_path TEXT,
            status TEXT DEFAULT 'new',
            notified INTEGER DEFAULT 0
        );
        CREATE INDEX IF NOT EXISTS idx_job_id ON jobs(job_id);
        CREATE INDEX IF NOT EXISTS idx_status ON jobs(status);
        CREATE INDEX IF NOT EXISTS idx_source ON jobs(source);
    """)
    conn.commit()
    conn.close()


def job_exists(job_id: str) -> bool:
    conn = get_conn()
    row = conn.execute("SELECT 1 FROM jobs WHERE job_id = ?", (job_id,)).fetchone()
    conn.close()
    return row is not None


def insert_job(job: dict) -> bool:
    """Insert a new job. Returns True if inserted, False if duplicate."""
    if job_exists(job["job_id"]):
        return False
    conn = get_conn()
    conn.execute("""
        INSERT INTO jobs (job_id, source, title, company, location, url, description, salary, date_posted)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        job["job_id"], job["source"], job["title"], job["company"],
        job["location"], job["url"], job.get("description", ""),
        job.get("salary", ""), job.get("date_posted", ""),
    ))
    conn.commit()
    conn.close()
    return True


def update_job(job_id: str, **kwargs):
    conn = get_conn()
    sets = ", ".join(f"{k} = ?" for k in kwargs)
    vals = list(kwargs.values()) + [job_id]
    conn.execute(f"UPDATE jobs SET {sets} WHERE job_id = ?", vals)
    conn.commit()
    conn.close()


def get_unnotified_jobs(min_score: int = 0) -> list:
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM jobs WHERE notified = 0 AND relevance_score >= ? ORDER BY relevance_score DESC",
        (min_score,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_job_stats() -> dict:
    conn = get_conn()
    total = conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
    new = conn.execute("SELECT COUNT(*) FROM jobs WHERE status = 'new'").fetchone()[0]
    notified = conn.execute("SELECT COUNT(*) FROM jobs WHERE notified = 1").fetchone()[0]
    applied = conn.execute("SELECT COUNT(*) FROM jobs WHERE status = 'applied'").fetchone()[0]
    today = conn.execute(
        "SELECT COUNT(*) FROM jobs WHERE date_found >= date('now')"
    ).fetchone()[0]
    conn.close()
    return {"total": total, "new": new, "notified": notified, "applied": applied, "today": today}


def mark_notified(job_id: str):
    update_job(job_id, notified=1)


def mark_applied(job_id: str):
    update_job(job_id, status="applied")


def get_recent_jobs(limit: int = 20) -> list:
    conn = get_conn()
    rows = conn.execute(
        "SELECT * FROM jobs ORDER BY date_found DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return [dict(r) for r in rows]
