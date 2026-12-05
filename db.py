"""SQLite persistence layer for SG Career Switcher Hub."""

from __future__ import annotations

import json
import os
import secrets
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("DATA_DIR", str(BASE_DIR / "data")))
DB_PATH = DATA_DIR / "career_hub.db"


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def get_conn() -> sqlite3.Connection:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL;")
    conn.execute("PRAGMA foreign_keys=ON;")
    return conn


def init_db() -> None:
    with get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS agencies (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                uen TEXT NOT NULL UNIQUE,
                name TEXT NOT NULL,
                search_term TEXT NOT NULL,
                profile_url TEXT NOT NULL,
                enabled INTEGER NOT NULL DEFAULT 1,
                active_job_count INTEGER NOT NULL DEFAULT 0,
                last_checked_at TEXT,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS watch_keywords (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                phrase TEXT NOT NULL UNIQUE,
                kind TEXT NOT NULL DEFAULT 'include', -- 'include' | 'exclude' | 'cgov_agency'
                source_scope TEXT NOT NULL DEFAULT 'both', -- 'both' | 'careers_gov' | 'mcf'
                enabled INTEGER NOT NULL DEFAULT 1,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS discovered_jobs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                external_key TEXT NOT NULL UNIQUE, -- e.g. 'cgov:hrp/...' or 'mcf:<uuid>'
                source TEXT NOT NULL,              -- 'careers_gov' | 'mcf'
                title TEXT NOT NULL,
                company_or_agency TEXT NOT NULL,
                company_uen TEXT DEFAULT '',
                hiring_client TEXT DEFAULT '',
                department TEXT DEFAULT '',
                employment_type TEXT DEFAULT '',
                experience_level TEXT DEFAULT '',
                salary_min INTEGER,
                salary_max INTEGER,
                salary_text TEXT DEFAULT '',
                url TEXT NOT NULL,
                posted_at TEXT DEFAULT '',
                closing_at TEXT DEFAULT '',
                matched_keywords TEXT DEFAULT '[]', -- JSON array
                raw_snippet TEXT DEFAULT '',
                first_seen_at TEXT NOT NULL,
                last_seen_at TEXT NOT NULL,
                is_new INTEGER NOT NULL DEFAULT 1,
                is_active_match INTEGER NOT NULL DEFAULT 1,
                is_bookmarked INTEGER NOT NULL DEFAULT 0,
                is_dismissed INTEGER NOT NULL DEFAULT 0,
                alerted_telegram INTEGER NOT NULL DEFAULT 0,
                application_id INTEGER
            );

            CREATE INDEX IF NOT EXISTS idx_jobs_source ON discovered_jobs(source);
            CREATE INDEX IF NOT EXISTS idx_jobs_seen ON discovered_jobs(first_seen_at DESC);
            CREATE INDEX IF NOT EXISTS idx_jobs_dismissed ON discovered_jobs(is_dismissed);

            CREATE TABLE IF NOT EXISTS monitor_runs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                started_at TEXT NOT NULL,
                finished_at TEXT,
                trigger_type TEXT NOT NULL DEFAULT 'manual', -- 'manual' | 'scheduled'
                status TEXT NOT NULL DEFAULT 'running',
                cgov_scanned INTEGER NOT NULL DEFAULT 0,
                mcf_scanned INTEGER NOT NULL DEFAULT 0,
                matched_count INTEGER NOT NULL DEFAULT 0,
                new_count INTEGER NOT NULL DEFAULT 0,
                telegram_sent INTEGER NOT NULL DEFAULT 0,
                message TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS applications (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                job_title TEXT NOT NULL,
                company_or_agency TEXT NOT NULL,
                end_client TEXT DEFAULT '',
                source TEXT NOT NULL DEFAULT 'MyCareersFuture',
                job_url TEXT DEFAULT '',
                status TEXT NOT NULL DEFAULT 'Saved',
                priority TEXT NOT NULL DEFAULT 'Medium',
                salary_expectation TEXT DEFAULT '',
                recruiter_name TEXT DEFAULT '',
                recruiter_contact TEXT DEFAULT '',
                resume_version TEXT DEFAULT '',
                applied_date TEXT DEFAULT '',
                next_action_date TEXT DEFAULT '',
                next_action_note TEXT DEFAULT '',
                notes TEXT DEFAULT '',
                discovered_job_id INTEGER,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_apps_status ON applications(status);

            CREATE TABLE IF NOT EXISTS application_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                application_id INTEGER NOT NULL,
                event_type TEXT NOT NULL,
                detail TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(application_id) REFERENCES applications(id) ON DELETE CASCADE
            );
            """
        )

        # Lightweight schema migration for existing DBs
        cols = {
            r["name"]
            for r in conn.execute("PRAGMA table_info(discovered_jobs)").fetchall()
        }
        if "is_active_match" not in cols:
            conn.execute(
                "ALTER TABLE discovered_jobs ADD COLUMN is_active_match INTEGER NOT NULL DEFAULT 1"
            )

        # Seed default settings if missing
        defaults = {
            "cgov_enabled": "true",
            "mcf_enabled": "true",
            "match_all_if_no_keywords": "true",
            "min_salary_sgd": "0",
            "telegram_enabled": "false",
            "telegram_bot_token": "",
            "telegram_chat_id": "",
            "telegram_only_new": "true",
            "daily_run_time": "08:30",
            "owner_passcode": "",
            "gemini_api_key": "",
            "session_secret": secrets.token_hex(32),
        }
        for k, v in defaults.items():
            conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (k, v),
            )

        # Seed ScienTec Consulting (200409964K) if agencies table is empty
        count_agencies = conn.execute("SELECT COUNT(*) FROM agencies").fetchone()[0]
        if count_agencies == 0:
            conn.execute(
                """
                INSERT INTO agencies (uen, name, search_term, profile_url, enabled, created_at)
                VALUES (?, ?, ?, ?, 1, ?)
                """,
                (
                    "200409964K",
                    "SCIENTEC CONSULTING PTE. LTD.",
                    "SCIENTEC CONSULTING",
                    "https://www.mycareersfuture.gov.sg/companies/scientec-consulting-200409964K",
                    now_iso(),
                ),
            )

        # Seed sensible mid-career digital pivot starter rules if watch_keywords is empty
        count_kw = conn.execute("SELECT COUNT(*) FROM watch_keywords").fetchone()[0]
        if count_kw == 0:
            starter_rules = [
                ("digital transformation", "include", "both"),
                ("product manager", "include", "both"),
                ("AI engagement", "include", "both"),
                ("digital innovation", "include", "both"),
                ("digital product marketing", "include", "both"),
                ("digital community engagement", "include", "both"),
                ("change management", "include", "both"),
                ("Intern", "exclude", "both"),
                ("Internship", "exclude", "both"),
                ("engineer", "exclude", "both"),
                ("technical", "exclude", "both"),
                ("Government Technology Agency", "cgov_agency", "careers_gov"),
                ("Info-Communications Media Development Authority", "cgov_agency", "careers_gov"),
                ("Ministry of Digital Development and Information", "cgov_agency", "careers_gov"),
                ("Land Transport Authority", "cgov_agency", "careers_gov"),
                ("Defence Science and Technology Agency", "cgov_agency", "careers_gov"),
                ("Maritime & Port Authority of Singapore", "cgov_agency", "careers_gov"),
            ]
            ts = now_iso()
            for phrase, kind, scope in starter_rules:
                conn.execute(
                    """
                    INSERT OR IGNORE INTO watch_keywords (phrase, kind, source_scope, enabled, created_at)
                    VALUES (?, ?, ?, 1, ?)
                    """,
                    (phrase, kind, scope, ts),
                )


def get_settings() -> dict[str, str]:
    with get_conn() as conn:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
        return {r["key"]: r["value"] for r in rows}


def update_settings(updates: dict[str, Any]) -> dict[str, str]:
    with get_conn() as conn:
        for k, v in updates.items():
            val_str = "true" if v is True else ("false" if v is False else str(v))
            conn.execute(
                """
                INSERT INTO settings (key, value) VALUES (?, ?)
                ON CONFLICT(key) DO UPDATE SET value = excluded.value
                """,
                (str(k), val_str),
            )
    return get_settings()


def row_to_dict(row: sqlite3.Row | None) -> dict[str, Any] | None:
    if row is None:
        return None
    d = dict(row)
    if "matched_keywords" in d and isinstance(d["matched_keywords"], str):
        try:
            d["matched_keywords"] = json.loads(d["matched_keywords"])
        except Exception:
            d["matched_keywords"] = []
    return d
