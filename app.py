"""Local & Cloud Run web server and REST API for MistyJobsGoWhere."""

from __future__ import annotations

import argparse
import csv
import hashlib
import hmac
import io
import json
import mimetypes
import os
import re
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from datetime import date, datetime
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import parse_qs, urlparse

from db import (
    BASE_DIR,
    get_conn,
    get_settings,
    init_db,
    now_iso,
    row_to_dict,
    update_settings,
)
from monitor import run_monitor, send_telegram_message
from scrapers import resolve_mcf_agency

STATIC_DIR = BASE_DIR / "static"
SCAN_LOCK = threading.Lock()
COOKIE_NAME = "misty_owner_session"
GEMINI_CACHE: dict[int, dict[str, str]] = {}

APPLICATION_STAGES = [
    "Saved",
    "Applied",
    "Recruiter Screen",
    "Interviewing",
    "Assessment",
    "Offer",
    "Rejected",
    "Withdrawn",
]

# Curated showcase data shown ONLY in Portfolio Visitor Mode so real applications stay 100% private
DEMO_APPLICATIONS: list[dict[str, Any]] = [
    {
        "id": 9001,
        "job_title": "Manager, Digital Transformation & Service Design",
        "company_or_agency": "Government Technology Agency",
        "end_client": "Smart Nation Citizen Services",
        "source": "Careers@Gov",
        "job_url": "https://jobs.careers.gov.sg",
        "status": "Interviewing",
        "priority": "High",
        "salary_expectation": "S$7,000 – S$9,000 / Monthly",
        "recruiter_name": "Talent Acquisition Team (Demo)",
        "recruiter_contact": "demo-redacted@example.sg",
        "resume_version": "Digital-Pivot-v3.pdf",
        "applied_date": "2026-11-24",
        "next_action_date": "2026-12-09",
        "next_action_note": "Panel case study walkthrough on stakeholder adoption",
        "notes": "[Sample Portfolio Card] Highlighting 6+ years cross-functional programme delivery and change management experience.",
        "created_at": "2026-11-24T09:30:00+08:00",
        "updated_at": "2026-12-03T14:15:00+08:00",
        "events": [
            {"id": 2, "event_type": "status_change", "detail": "Moved from 'Recruiter Screen' → 'Interviewing'", "created_at": "2026-12-03T14:15:00+08:00"},
            {"id": 1, "event_type": "created", "detail": "Added from Daily Monitor with status 'Applied'", "created_at": "2026-11-24T09:30:00+08:00"},
        ],
    },
    {
        "id": 9002,
        "job_title": "UX & Change Management Lead (Public Sector Projects)",
        "company_or_agency": "SCIENTEC CONSULTING PTE. LTD.",
        "end_client": "Statutory Board Digital Office",
        "source": "MyCareersFuture",
        "job_url": "https://www.mycareersfuture.gov.sg",
        "status": "Recruiter Screen",
        "priority": "High",
        "salary_expectation": "S$7,500 – S$9,500 / Monthly",
        "recruiter_name": "Agency Consultant (Demo)",
        "recruiter_contact": "+65 9XXX XXXX (Demo)",
        "resume_version": "Change-Adoption-v2.pdf",
        "applied_date": "2026-11-29",
        "next_action_date": "2026-12-08",
        "next_action_note": "Share 2 project case examples ahead of client submission",
        "notes": "[Sample Portfolio Card] Agency shortlist for a 12-month renewable government digital adoption programme.",
        "created_at": "2026-11-29T11:00:00+08:00",
        "updated_at": "2026-12-02T16:20:00+08:00",
        "events": [
            {"id": 3, "event_type": "note", "detail": "Intro call completed — agency submitting profile to end-client", "created_at": "2026-12-02T16:20:00+08:00"},
        ],
    },
    {
        "id": 9003,
        "job_title": "Product Manager, Open Innovation Platform",
        "company_or_agency": "Info-Communications Media Development Authority",
        "end_client": "",
        "source": "Careers@Gov",
        "job_url": "https://jobs.careers.gov.sg",
        "status": "Applied",
        "priority": "High",
        "salary_expectation": "S$6,800 – S$8,800 / Monthly",
        "recruiter_name": "",
        "recruiter_contact": "",
        "resume_version": "PM-Ecosystem-v2.pdf",
        "applied_date": "2026-12-02",
        "next_action_date": "",
        "next_action_note": "",
        "notes": "[Sample Portfolio Card] Strong fit on ecosystem partnerships and digital product marketing.",
        "created_at": "2026-12-02T10:15:00+08:00",
        "updated_at": "2026-12-02T10:15:00+08:00",
        "events": [
            {"id": 4, "event_type": "created", "detail": "Added from Daily Monitor with status 'Applied'", "created_at": "2026-12-02T10:15:00+08:00"},
        ],
    },
    {
        "id": 9004,
        "job_title": "Senior Manager, AI Engagement & Digital Community",
        "company_or_agency": "Ministry of Digital Development and Information",
        "end_client": "",
        "source": "Careers@Gov",
        "job_url": "https://jobs.careers.gov.sg",
        "status": "Saved",
        "priority": "Medium",
        "salary_expectation": "S$6,500 – S$8,500 / Monthly",
        "recruiter_name": "",
        "recruiter_contact": "",
        "resume_version": "",
        "applied_date": "",
        "next_action_date": "2026-12-10",
        "next_action_note": "Tailor CV summary before closing date",
        "notes": "[Sample Portfolio Card] Shortlisted from daily keyword scan ('AI engagement', 'digital community engagement').",
        "created_at": "2026-12-04T08:40:00+08:00",
        "updated_at": "2026-12-04T08:40:00+08:00",
        "events": [
            {"id": 5, "event_type": "created", "detail": "Added from Daily Monitor with status 'Saved'", "created_at": "2026-12-04T08:40:00+08:00"},
        ],
    },
    {
        "id": 9005,
        "job_title": "Digital Product Adoption Lead",
        "company_or_agency": "Land Transport Authority",
        "end_client": "Motoring Digital Transformation",
        "source": "Careers@Gov",
        "job_url": "https://jobs.careers.gov.sg",
        "status": "Offer",
        "priority": "High",
        "salary_expectation": "S$8,200 / Monthly",
        "recruiter_name": "HR Partner (Demo)",
        "recruiter_contact": "demo-hr@example.sg",
        "resume_version": "Digital-Pivot-v3.pdf",
        "applied_date": "2026-11-05",
        "next_action_date": "",
        "next_action_note": "",
        "notes": "[Sample Portfolio Card] Demonstrates end-to-end Kanban stage tracking through to Offer.",
        "created_at": "2026-11-05T09:00:00+08:00",
        "updated_at": "2026-12-04T17:00:00+08:00",
        "events": [
            {"id": 6, "event_type": "status_change", "detail": "Moved from 'Assessment' → 'Offer'", "created_at": "2026-12-04T17:00:00+08:00"},
        ],
    },
]


def _get_owner_passcode() -> str:
    env_pw = (os.environ.get("OWNER_PASSCODE") or os.environ.get("ADMIN_PASSWORD") or "").strip()
    if env_pw:
        return env_pw
    return (get_settings().get("owner_passcode") or "").strip()


def _get_gemini_api_key() -> str:
    env_key = (os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_API_KEY") or "").strip()
    if env_key:
        return env_key
    return (get_settings().get("gemini_api_key") or "").strip()


def _call_gemini_role_fit(job: dict[str, Any], api_key: str) -> tuple[str, str]:
    prompt = (
        "You are an expert Singapore career coach helping a mid-career switcher pivot into digital transformation, "
        "product management, AI engagement, or change management roles across Singapore public agencies and recruitment firms.\n\n"
        f"Analyze this live Singapore job listing:\n"
        f"- Role Title: {job.get('title')}\n"
        f"- Organization / Agency: {job.get('company_or_agency')}\n"
        f"- Hiring Client (if via agency): {job.get('hiring_client') or 'Direct / Undisclosed'}\n"
        f"- Department / Category: {job.get('department') or 'N/A'}\n"
        f"- Experience / Type: {job.get('experience_level') or 'N/A'} | {job.get('employment_type') or 'N/A'}\n"
        f"- Salary: {job.get('salary_text') or 'Not disclosed'}\n"
        f"- Matched Watch Keywords: {job.get('matched_keywords')}\n"
        f"- Listing Snippet: {job.get('raw_snippet') or 'Public sector listing — focus on title, agency mission, and matched keywords.'}\n\n"
        "Respond in concise plain text using EXACTLY these 3 short sections (2-3 punchy bullet points total, under 160 words):\n"
        "1. WHY IT FITS A MID-CAREER PIVOT:\n"
        "2. TRANSFERABLE SKILLS TO HIGHLIGHT:\n"
        "3. SMART QUESTION FOR THE RECRUITER / HIRING TEAM:"
    )

    payload = json.dumps(
        {
            "contents": [{"parts": [{"text": prompt}]}],
            "generationConfig": {"temperature": 0.4, "maxOutputTokens": 450},
        }
    ).encode("utf-8")

    last_err = "Gemini request failed."
    for model_name in ("gemini-2.5-flash", "gemini-2.0-flash"):
        url = (
            f"https://generativelanguage.googleapis.com/v1beta/models/{model_name}:generateContent?key="
            + urllib.parse.quote(api_key)
        )
        req = urllib.request.Request(
            url,
            data=payload,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=22) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
                candidates = data.get("candidates") or []
                if candidates:
                    parts = ((candidates[0].get("content") or {}).get("parts")) or []
                    text = "".join(p.get("text", "") for p in parts).strip()
                    if text:
                        return text, model_name
        except urllib.error.HTTPError as exc:
            err_body = exc.read().decode("utf-8", errors="replace")
            try:
                msg = json.loads(err_body).get("error", {}).get("message", err_body)
            except Exception:
                msg = err_body
            last_err = f"Gemini API ({model_name}) HTTP {exc.code}: {msg}"
            if exc.code in (400, 403):
                break
        except Exception as exc:
            last_err = str(exc)

    raise ValueError(last_err)


def _expected_session_token() -> str:
    settings = get_settings()
    secret = settings.get("session_secret") or "misty-fallback-secret"
    pw = _get_owner_passcode()
    key = f"{secret}:{pw}".encode("utf-8")
    return hmac.new(key, b"misty_owner_v1", hashlib.sha256).hexdigest()


def _ensure_initial_seed_scan() -> None:
    """On a fresh Cloud Run container, block the first read briefly so live jobs appear on first load."""
    with get_conn() as conn:
        done_runs = conn.execute(
            "SELECT COUNT(*) FROM monitor_runs WHERE status != 'running'"
        ).fetchone()[0]
    if done_runs > 0:
        return
    with SCAN_LOCK:
        with get_conn() as conn:
            done_now = conn.execute(
                "SELECT COUNT(*) FROM monitor_runs WHERE status != 'running'"
            ).fetchone()[0]
        if done_now == 0:
            try:
                run_monitor(trigger_type="scheduled")
            except Exception as exc:
                print(f"Initial seed scan warning: {exc}", flush=True)


class CareerHubHandler(BaseHTTPRequestHandler):
    server_version = "MistyJobsGoWhere/1.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        sys_ts = datetime.now().strftime("%H:%M:%S")
        print(f"[{sys_ts}] {self.command} {self.path} -> {args[1] if len(args) > 1 else ''}", flush=True)

    # ---- Auth & Mode Helpers ----
    def _has_valid_owner_cookie(self) -> bool:
        raw_cookie = self.headers.get("Cookie") or ""
        if not raw_cookie:
            return False
        cookie = SimpleCookie()
        try:
            cookie.load(raw_cookie)
        except Exception:
            return False
        morsel = cookie.get(COOKIE_NAME)
        if not morsel or not morsel.value:
            return False
        return hmac.compare_digest(morsel.value, _expected_session_token())

    def _is_owner_mode(self) -> bool:
        # Owner can send X-Preview-Visitor: 1 from the UI toggle to preview Visitor Mode cleanly
        if self.headers.get("X-Preview-Visitor") == "1":
            return False
        return self._has_valid_owner_cookie()

    def _require_owner(self) -> bool:
        if self._is_owner_mode():
            return True
        self._send_error_json(
            "Portfolio Visitor Mode is read-only. Click 'Unlock Owner Mode' and enter your passcode to make changes.",
            status=HTTPStatus.FORBIDDEN,
        )
        return False

    # ---- Response Helpers ----
    def _send_json(
        self,
        payload: Any,
        status: int = 200,
        extra_headers: list[tuple[str, str]] | None = None,
    ) -> None:
        raw = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        self.send_header("Pragma", "no-cache")
        if extra_headers:
            for hk, hv in extra_headers:
                self.send_header(hk, hv)
        self.end_headers()
        self.wfile.write(raw)

    def _send_error_json(self, message: str, status: int = 400) -> None:
        self._send_json({"error": message}, status=status)

    def _read_json_body(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        try:
            data = json.loads(raw)
            return data if isinstance(data, dict) else {}
        except json.JSONDecodeError as exc:
            raise ValueError(f"Invalid JSON payload: {exc}") from exc

    def _serve_static(self, rel_path: str) -> None:
        if rel_path in ("", "/"):
            target = STATIC_DIR / "index.html"
        else:
            clean = rel_path.lstrip("/")
            target = (STATIC_DIR / clean).resolve()
            if not str(target).startswith(str(STATIC_DIR.resolve())):
                self._send_error_json("Forbidden", HTTPStatus.FORBIDDEN)
                return

        if not target.is_file():
            self._send_error_json("Not found", HTTPStatus.NOT_FOUND)
            return

        ctype, _ = mimetypes.guess_type(str(target))
        if not ctype:
            ctype = "application/octet-stream"
        if ctype.startswith("text/") or ctype in ("application/javascript", "application/json"):
            ctype += "; charset=utf-8"

        content = target.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        self.end_headers()
        self.wfile.write(content)

    # ---- HTTP Verbs ----
    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = {k: v[0] for k, v in parse_qs(parsed.query).items()}

        try:
            if not path.startswith("/api/"):
                self._serve_static(path)
                return

            if path == "/api/auth/status":
                self._handle_auth_status()
            elif path == "/api/overview":
                self._handle_get_overview()
            elif path == "/api/jobs":
                self._handle_get_jobs(qs)
            elif path == "/api/monitor/runs":
                self._handle_get_runs()
            elif path == "/api/keywords":
                self._handle_get_keywords()
            elif path == "/api/agencies":
                self._handle_get_agencies()
            elif path == "/api/applications":
                self._handle_get_applications(qs)
            elif path == "/api/applications/export.csv":
                if not self._require_owner():
                    return
                self._handle_export_applications_csv()
            elif m := re.fullmatch(r"/api/applications/(\d+)", path):
                self._handle_get_application_detail(int(m.group(1)))
            elif path == "/api/settings":
                self._handle_get_settings()
            else:
                self._send_error_json("Unknown endpoint", HTTPStatus.NOT_FOUND)
        except Exception as exc:
            self._send_error_json(str(exc), HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        try:
            body = self._read_json_body()
            if path == "/api/auth/login":
                self._handle_auth_login(body)
                return
            if path == "/api/auth/logout":
                self._handle_auth_logout()
                return
            if path == "/api/cron/daily-scan":
                self._handle_cron_scan()
                return
            if m := re.fullmatch(r"/api/jobs/(\d+)/gemini-fit", path):
                self._handle_gemini_fit(int(m.group(1)))
                return

            if not self._require_owner():
                return

            if path == "/api/monitor/run":
                self._handle_run_monitor(trigger_type="manual")
            elif path == "/api/jobs/mark-all-read":
                self._handle_mark_all_read()
            elif m := re.fullmatch(r"/api/jobs/(\d+)/track", path):
                self._handle_track_job(int(m.group(1)), body)
            elif path == "/api/keywords":
                self._handle_create_keyword(body)
            elif path == "/api/agencies":
                self._handle_create_agency(body)
            elif path == "/api/applications":
                self._handle_create_application(body)
            elif m := re.fullmatch(r"/api/applications/(\d+)/events", path):
                self._handle_add_application_event(int(m.group(1)), body)
            elif path == "/api/settings/test-telegram":
                self._handle_test_telegram(body)
            else:
                self._send_error_json("Unknown endpoint", HTTPStatus.NOT_FOUND)
        except ValueError as exc:
            self._send_error_json(str(exc), HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self._send_error_json(str(exc), HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_PUT(self) -> None:
        parsed = urlparse(self.path)
        try:
            if not self._require_owner():
                return
            body = self._read_json_body()
            if parsed.path == "/api/settings":
                self._handle_put_settings(body)
            else:
                self._send_error_json("Unknown endpoint", HTTPStatus.NOT_FOUND)
        except ValueError as exc:
            self._send_error_json(str(exc), HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self._send_error_json(str(exc), HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_PATCH(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if not self._require_owner():
                return
            body = self._read_json_body()
            if m := re.fullmatch(r"/api/jobs/(\d+)", path):
                self._handle_patch_job(int(m.group(1)), body)
            elif m := re.fullmatch(r"/api/keywords/(\d+)", path):
                self._handle_patch_keyword(int(m.group(1)), body)
            elif m := re.fullmatch(r"/api/agencies/(\d+)", path):
                self._handle_patch_agency(int(m.group(1)), body)
            elif m := re.fullmatch(r"/api/applications/(\d+)", path):
                self._handle_patch_application(int(m.group(1)), body)
            else:
                self._send_error_json("Unknown endpoint", HTTPStatus.NOT_FOUND)
        except ValueError as exc:
            self._send_error_json(str(exc), HTTPStatus.BAD_REQUEST)
        except Exception as exc:
            self._send_error_json(str(exc), HTTPStatus.INTERNAL_SERVER_ERROR)

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            if not self._require_owner():
                return
            if m := re.fullmatch(r"/api/keywords/(\d+)", path):
                with get_conn() as conn:
                    conn.execute("DELETE FROM watch_keywords WHERE id = ?", (int(m.group(1)),))
                self._send_json({"ok": True})
            elif m := re.fullmatch(r"/api/agencies/(\d+)", path):
                with get_conn() as conn:
                    conn.execute("DELETE FROM agencies WHERE id = ?", (int(m.group(1)),))
                self._send_json({"ok": True})
            elif m := re.fullmatch(r"/api/applications/(\d+)", path):
                app_id = int(m.group(1))
                with get_conn() as conn:
                    conn.execute(
                        "UPDATE discovered_jobs SET application_id = NULL WHERE application_id = ?",
                        (app_id,),
                    )
                    conn.execute("DELETE FROM applications WHERE id = ?", (app_id,))
                self._send_json({"ok": True})
            else:
                self._send_error_json("Unknown endpoint", HTTPStatus.NOT_FOUND)
        except Exception as exc:
            self._send_error_json(str(exc), HTTPStatus.INTERNAL_SERVER_ERROR)

    # ---- Auth Endpoints ----
    def _handle_auth_status(self) -> None:
        has_cookie = self._has_valid_owner_cookie()
        env_locked = bool(
            (os.environ.get("OWNER_PASSCODE") or os.environ.get("ADMIN_PASSWORD") or "").strip()
        )
        self._send_json(
            {
                "owner_authenticated": has_cookie,
                "effective_mode": "owner" if self._is_owner_mode() else "visitor",
                "passcode_managed_by_env": env_locked,
            }
        )

    def _handle_auth_login(self, body: dict[str, Any]) -> None:
        candidate = (body.get("passcode") or "").strip()
        expected = _get_owner_passcode()
        if not expected:
            self._send_error_json(
                "Owner passcode is not set yet. Set OWNER_PASSCODE in Cloud Run environment variables.",
                HTTPStatus.FORBIDDEN,
            )
            return
        if not candidate or not hmac.compare_digest(candidate, expected):
            self._send_error_json("Incorrect owner passcode.", HTTPStatus.UNAUTHORIZED)
            return

        token = _expected_session_token()
        cookie_val = f"{COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000"
        self._send_json(
            {"ok": True, "owner_authenticated": True},
            extra_headers=[("Set-Cookie", cookie_val)],
        )

    def _handle_auth_logout(self) -> None:
        cookie_val = f"{COOKIE_NAME}=; Path=/; HttpOnly; SameSite=Lax; Max-Age=0"
        self._send_json(
            {"ok": True, "owner_authenticated": False},
            extra_headers=[("Set-Cookie", cookie_val)],
        )

    def _handle_gemini_fit(self, job_id: int) -> None:
        if job_id in GEMINI_CACHE:
            self._send_json(GEMINI_CACHE[job_id])
            return

        api_key = _get_gemini_api_key()
        if not api_key:
            self._send_error_json(
                "GEMINI_API_KEY is not configured yet. Set GEMINI_API_KEY in Cloud Run env vars (or in Owner Mode → Telegram & Access).",
                HTTPStatus.BAD_REQUEST,
            )
            return

        with get_conn() as conn:
            row = conn.execute("SELECT * FROM discovered_jobs WHERE id = ?", (job_id,)).fetchone()
        if not row:
            self._send_error_json("Job not found", HTTPStatus.NOT_FOUND)
            return

        job = row_to_dict(row) or {}
        analysis, model_used = _call_gemini_role_fit(job, api_key)
        result = {
            "job_id": job_id,
            "title": job.get("title", ""),
            "organization": job.get("company_or_agency", ""),
            "model": model_used,
            "analysis": analysis,
        }
        GEMINI_CACHE[job_id] = result
        self._send_json(result)

    def _handle_cron_scan(self) -> None:
        cron_secret = (os.environ.get("CRON_SECRET") or "").strip()
        provided = (self.headers.get("X-Cron-Secret") or "").strip()
        if cron_secret:
            if not provided or not hmac.compare_digest(provided, cron_secret):
                self._send_error_json("Invalid X-Cron-Secret", HTTPStatus.FORBIDDEN)
                return
        elif not self._is_owner_mode():
            self._send_error_json("CRON_SECRET not configured and not Owner.", HTTPStatus.FORBIDDEN)
            return

        self._handle_run_monitor(trigger_type="scheduled")

    # ---- Endpoint Implementations ----
    def _handle_get_overview(self) -> None:
        _ensure_initial_seed_scan()
        is_owner = self._is_owner_mode()
        today_str = date.today().isoformat()

        with get_conn() as conn:
            job_counts = conn.execute(
                """
                SELECT
                    COUNT(*) FILTER (WHERE is_dismissed = 0 AND is_active_match = 1) AS total_active,
                    COUNT(*) FILTER (WHERE is_dismissed = 0 AND is_active_match = 1 AND is_new = 1) AS unread_new,
                    COUNT(*) FILTER (WHERE is_dismissed = 0 AND is_active_match = 1 AND source = 'careers_gov') AS cgov_count,
                    COUNT(*) FILTER (WHERE is_dismissed = 0 AND is_active_match = 1 AND source = 'mcf') AS mcf_count
                FROM discovered_jobs
                """
            ).fetchone()

            last_run = conn.execute(
                "SELECT * FROM monitor_runs ORDER BY id DESC LIMIT 1"
            ).fetchone()

            active_agencies = conn.execute(
                "SELECT COUNT(*) FROM agencies WHERE enabled = 1"
            ).fetchone()[0]
            active_keywords = conn.execute(
                "SELECT COUNT(*) FROM watch_keywords WHERE enabled = 1 AND kind = 'include'"
            ).fetchone()[0]

            if is_owner:
                stage_rows = conn.execute(
                    "SELECT status, COUNT(*) AS cnt FROM applications GROUP BY status"
                ).fetchall()
                stage_map = {s: 0 for s in APPLICATION_STAGES}
                total_apps = 0
                for r in stage_rows:
                    stage_map[r["status"]] = r["cnt"]
                    total_apps += r["cnt"]

                upcoming = [
                    dict(r)
                    for r in conn.execute(
                        """
                        SELECT id, job_title, company_or_agency, end_client, status,
                               next_action_date, next_action_note
                        FROM applications
                        WHERE next_action_date != ''
                          AND status NOT IN ('Rejected', 'Withdrawn')
                        ORDER BY next_action_date ASC
                        LIMIT 8
                        """
                    ).fetchall()
                ]
            else:
                stage_map = {s: 0 for s in APPLICATION_STAGES}
                for d in DEMO_APPLICATIONS:
                    stage_map[d["status"]] = stage_map.get(d["status"], 0) + 1
                total_apps = len(DEMO_APPLICATIONS)
                upcoming = [
                    {
                        "id": d["id"],
                        "job_title": d["job_title"],
                        "company_or_agency": d["company_or_agency"],
                        "end_client": d["end_client"],
                        "status": d["status"],
                        "next_action_date": d["next_action_date"],
                        "next_action_note": d["next_action_note"],
                    }
                    for d in DEMO_APPLICATIONS
                    if d.get("next_action_date")
                ]

        self._send_json(
            {
                "mode": "owner" if is_owner else "visitor",
                "today": today_str,
                "monitor": {
                    "total_active": job_counts["total_active"] or 0,
                    "unread_new": job_counts["unread_new"] or 0,
                    "cgov_count": job_counts["cgov_count"] or 0,
                    "mcf_count": job_counts["mcf_count"] or 0,
                    "active_agencies": active_agencies,
                    "active_keywords": active_keywords,
                    "last_run": dict(last_run) if last_run else None,
                },
                "applications": {
                    "is_demo": not is_owner,
                    "total": total_apps,
                    "by_stage": stage_map,
                    "active_pipeline": sum(
                        stage_map.get(s, 0)
                        for s in ("Applied", "Recruiter Screen", "Interviewing", "Assessment", "Offer")
                    ),
                    "interviews_and_offers": sum(
                        stage_map.get(s, 0) for s in ("Interviewing", "Assessment", "Offer")
                    ),
                    "upcoming_actions": upcoming,
                },
            }
        )

    def _handle_get_jobs(self, qs: dict[str, str]) -> None:
        _ensure_initial_seed_scan()
        is_owner = self._is_owner_mode()
        source = qs.get("source", "all")
        view_filter = qs.get("filter", "active")
        q_text = qs.get("q", "").strip().lower()
        limit = min(int(qs.get("limit") or 250), 500)

        # Visitors cannot inspect owner's dismissed list
        if not is_owner and view_filter == "dismissed":
            self._send_json([])
            return

        clauses = []
        params: list[Any] = []

        if view_filter == "dismissed":
            clauses.append("j.is_dismissed = 1")
        else:
            clauses.append("j.is_dismissed = 0")
            clauses.append("j.is_active_match = 1")
            if view_filter == "new":
                clauses.append("j.is_new = 1")
            elif view_filter == "untracked" and is_owner:
                clauses.append("j.application_id IS NULL")

        if source in ("careers_gov", "mcf"):
            clauses.append("j.source = ?")
            params.append(source)

        if q_text:
            clauses.append(
                "(LOWER(j.title) LIKE ? OR LOWER(j.company_or_agency) LIKE ? "
                "OR LOWER(j.department) LIKE ? OR LOWER(j.hiring_client) LIKE ? "
                "OR LOWER(j.raw_snippet) LIKE ?)"
            )
            like_val = f"%{q_text}%"
            params.extend([like_val] * 5)

        where_sql = " AND ".join(clauses) if clauses else "1=1"
        sql = f"""
            SELECT j.*, a.status AS application_status
            FROM discovered_jobs j
            LEFT JOIN applications a ON a.id = j.application_id
            WHERE {where_sql}
            ORDER BY j.is_new DESC, j.first_seen_at DESC, j.posted_at DESC, j.id DESC
            LIMIT ?
        """
        params.append(limit)

        with get_conn() as conn:
            rows = conn.execute(sql, params).fetchall()

        items = []
        for r in rows:
            d = row_to_dict(r)
            if d and not is_owner:
                # Hide owner's private application tracking markers in Visitor Mode
                d["application_id"] = None
                d["application_status"] = None
            items.append(d)

        self._send_json(items)

    def _handle_mark_all_read(self) -> None:
        with get_conn() as conn:
            cur = conn.execute("UPDATE discovered_jobs SET is_new = 0 WHERE is_new = 1")
        self._send_json({"updated": cur.rowcount})

    def _handle_patch_job(self, job_id: int, body: dict[str, Any]) -> None:
        fields = []
        params: list[Any] = []
        for col in ("is_new", "is_bookmarked", "is_dismissed"):
            if col in body:
                fields.append(f"{col} = ?")
                params.append(1 if body[col] else 0)
        if not fields:
            raise ValueError("No valid job fields provided.")
        params.append(job_id)
        with get_conn() as conn:
            conn.execute(f"UPDATE discovered_jobs SET {', '.join(fields)} WHERE id = ?", params)
            row = conn.execute(
                """
                SELECT j.*, a.status AS application_status
                FROM discovered_jobs j
                LEFT JOIN applications a ON a.id = j.application_id
                WHERE j.id = ?
                """,
                (job_id,),
            ).fetchone()
        if not row:
            self._send_error_json("Job not found", HTTPStatus.NOT_FOUND)
            return
        self._send_json(row_to_dict(row))

    def _handle_track_job(self, job_id: int, body: dict[str, Any]) -> None:
        initial_status = body.get("status") or "Saved"
        if initial_status not in APPLICATION_STAGES:
            initial_status = "Saved"

        with get_conn() as conn:
            job = conn.execute("SELECT * FROM discovered_jobs WHERE id = ?", (job_id,)).fetchone()
            if not job:
                self._send_error_json("Job not found", HTTPStatus.NOT_FOUND)
                return

            if job["application_id"]:
                existing = conn.execute(
                    "SELECT * FROM applications WHERE id = ?", (job["application_id"],)
                ).fetchone()
                if existing:
                    self._send_json(dict(existing))
                    return

            ts = now_iso()
            applied_dt = date.today().isoformat() if initial_status != "Saved" else ""
            src_label = "Careers@Gov" if job["source"] == "careers_gov" else "MyCareersFuture"

            cur = conn.execute(
                """
                INSERT INTO applications (
                    job_title, company_or_agency, end_client, source, job_url,
                    status, priority, salary_expectation, applied_date,
                    notes, discovered_job_id, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, 'Medium', ?, ?, ?, ?, ?, ?)
                """,
                (
                    job["title"],
                    job["company_or_agency"],
                    job["hiring_client"] or "",
                    src_label,
                    job["url"],
                    initial_status,
                    job["salary_text"] or "",
                    applied_dt,
                    job["raw_snippet"] or "",
                    job_id,
                    ts,
                    ts,
                ),
            )
            app_id = cur.lastrowid
            conn.execute(
                "UPDATE discovered_jobs SET application_id = ?, is_new = 0 WHERE id = ?",
                (app_id, job_id),
            )
            conn.execute(
                """
                INSERT INTO application_events (application_id, event_type, detail, created_at)
                VALUES (?, 'created', ?, ?)
                """,
                (app_id, f"Added from Daily Monitor with status '{initial_status}'", ts),
            )
            created = conn.execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()

        self._send_json(dict(created), status=HTTPStatus.CREATED)

    def _handle_run_monitor(self, trigger_type: str = "manual") -> None:
        if not SCAN_LOCK.acquire(blocking=False):
            self._send_error_json("A scan is already running. Please wait a few seconds.", HTTPStatus.CONFLICT)
            return
        try:
            result = run_monitor(trigger_type=trigger_type)
            self._send_json(result)
        finally:
            SCAN_LOCK.release()

    def _handle_get_runs(self) -> None:
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM monitor_runs ORDER BY id DESC LIMIT 15"
            ).fetchall()
        self._send_json([dict(r) for r in rows])

    # ---- Keywords ----
    def _handle_get_keywords(self) -> None:
        with get_conn() as conn:
            rows = conn.execute(
                "SELECT * FROM watch_keywords ORDER BY kind ASC, phrase COLLATE NOCASE ASC"
            ).fetchall()
        self._send_json([dict(r) for r in rows])

    def _handle_create_keyword(self, body: dict[str, Any]) -> None:
        phrase = (body.get("phrase") or "").strip()
        if not phrase:
            raise ValueError("Keyword or role phrase cannot be empty.")
        kind = body.get("kind") or "include"
        if kind not in ("include", "exclude", "cgov_agency"):
            raise ValueError("Invalid keyword kind.")
        scope = body.get("source_scope") or "both"
        if scope not in ("both", "careers_gov", "mcf"):
            scope = "both"

        ts = now_iso()
        with get_conn() as conn:
            conn.execute(
                """
                INSERT INTO watch_keywords (phrase, kind, source_scope, enabled, created_at)
                VALUES (?, ?, ?, 1, ?)
                ON CONFLICT(phrase) DO UPDATE SET
                    kind = excluded.kind,
                    source_scope = excluded.source_scope,
                    enabled = 1
                """,
                (phrase, kind, scope, ts),
            )
            row = conn.execute("SELECT * FROM watch_keywords WHERE phrase = ?", (phrase,)).fetchone()
        self._send_json(dict(row), status=HTTPStatus.CREATED)

    def _handle_patch_keyword(self, kw_id: int, body: dict[str, Any]) -> None:
        with get_conn() as conn:
            if "enabled" in body:
                conn.execute(
                    "UPDATE watch_keywords SET enabled = ? WHERE id = ?",
                    (1 if body["enabled"] else 0, kw_id),
                )
            if "source_scope" in body and body["source_scope"] in ("both", "careers_gov", "mcf"):
                conn.execute(
                    "UPDATE watch_keywords SET source_scope = ? WHERE id = ?",
                    (body["source_scope"], kw_id),
                )
            row = conn.execute("SELECT * FROM watch_keywords WHERE id = ?", (kw_id,)).fetchone()
        if not row:
            self._send_error_json("Keyword not found", HTTPStatus.NOT_FOUND)
            return
        self._send_json(dict(row))

    # ---- Recruitment Agencies (MyCareersFuture) ----
    def _handle_get_agencies(self) -> None:
        with get_conn() as conn:
            rows = conn.execute("SELECT * FROM agencies ORDER BY id ASC").fetchall()
        self._send_json([dict(r) for r in rows])

    def _handle_create_agency(self, body: dict[str, Any]) -> None:
        raw_input = (body.get("input") or "").strip()
        resolved = resolve_mcf_agency(raw_input)
        ts = now_iso()
        with get_conn() as conn:
            conn.execute(
                """
                INSERT INTO agencies (uen, name, search_term, profile_url, enabled, created_at)
                VALUES (?, ?, ?, ?, 1, ?)
                ON CONFLICT(uen) DO UPDATE SET
                    name = excluded.name,
                    search_term = excluded.search_term,
                    profile_url = excluded.profile_url,
                    enabled = 1
                """,
                (
                    resolved["uen"],
                    resolved["name"],
                    resolved["search_term"],
                    resolved["profile_url"],
                    ts,
                ),
            )
            row = conn.execute("SELECT * FROM agencies WHERE uen = ?", (resolved["uen"],)).fetchone()
        self._send_json(dict(row), status=HTTPStatus.CREATED)

    def _handle_patch_agency(self, ag_id: int, body: dict[str, Any]) -> None:
        with get_conn() as conn:
            if "enabled" in body:
                conn.execute(
                    "UPDATE agencies SET enabled = ? WHERE id = ?",
                    (1 if body["enabled"] else 0, ag_id),
                )
            row = conn.execute("SELECT * FROM agencies WHERE id = ?", (ag_id,)).fetchone()
        if not row:
            self._send_error_json("Agency not found", HTTPStatus.NOT_FOUND)
            return
        self._send_json(dict(row))

    # ---- Applications Tracker ----
    def _handle_get_applications(self, qs: dict[str, str]) -> None:
        status_filter = qs.get("status", "all")
        q_text = qs.get("q", "").strip().lower()

        if not self._is_owner_mode():
            results = []
            for d in DEMO_APPLICATIONS:
                if status_filter and status_filter != "all" and d["status"] != status_filter:
                    continue
                if q_text:
                    hay = " ".join(
                        [
                            d["job_title"],
                            d["company_or_agency"],
                            d["end_client"],
                            d["recruiter_name"],
                            d["notes"],
                        ]
                    ).lower()
                    if q_text not in hay:
                        continue
                copy_d = {k: v for k, v in d.items() if k != "events"}
                results.append(copy_d)
            self._send_json(results)
            return

        clauses = []
        params: list[Any] = []
        if status_filter and status_filter != "all":
            clauses.append("status = ?")
            params.append(status_filter)
        if q_text:
            clauses.append(
                "(LOWER(job_title) LIKE ? OR LOWER(company_or_agency) LIKE ? "
                "OR LOWER(end_client) LIKE ? OR LOWER(recruiter_name) LIKE ? OR LOWER(notes) LIKE ?)"
            )
            lv = f"%{q_text}%"
            params.extend([lv] * 5)

        where_sql = " AND ".join(clauses) if clauses else "1=1"
        with get_conn() as conn:
            rows = conn.execute(
                f"SELECT * FROM applications WHERE {where_sql} ORDER BY updated_at DESC",
                params,
            ).fetchall()
        self._send_json([dict(r) for r in rows])

    def _handle_get_application_detail(self, app_id: int) -> None:
        if not self._is_owner_mode():
            for d in DEMO_APPLICATIONS:
                if d["id"] == app_id:
                    self._send_json(d)
                    return
            self._send_error_json("Demo application not found", HTTPStatus.NOT_FOUND)
            return

        with get_conn() as conn:
            app_row = conn.execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()
            if not app_row:
                self._send_error_json("Application not found", HTTPStatus.NOT_FOUND)
                return
            events = [
                dict(e)
                for e in conn.execute(
                    "SELECT * FROM application_events WHERE application_id = ? ORDER BY id DESC",
                    (app_id,),
                ).fetchall()
            ]
        result = dict(app_row)
        result["events"] = events
        self._send_json(result)

    def _handle_create_application(self, body: dict[str, Any]) -> None:
        title = (body.get("job_title") or "").strip()
        company = (body.get("company_or_agency") or "").strip()
        if not title or not company:
            raise ValueError("Job Title and Company / Recruitment Agency are required.")

        status = body.get("status") or "Applied"
        if status not in APPLICATION_STAGES:
            status = "Applied"

        ts = now_iso()
        applied_date = (body.get("applied_date") or "").strip()
        if not applied_date and status != "Saved":
            applied_date = date.today().isoformat()

        with get_conn() as conn:
            cur = conn.execute(
                """
                INSERT INTO applications (
                    job_title, company_or_agency, end_client, source, job_url,
                    status, priority, salary_expectation, recruiter_name,
                    recruiter_contact, resume_version, applied_date,
                    next_action_date, next_action_note, notes, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    title,
                    company,
                    (body.get("end_client") or "").strip(),
                    (body.get("source") or "Direct / Other").strip(),
                    (body.get("job_url") or "").strip(),
                    status,
                    (body.get("priority") or "Medium").strip(),
                    (body.get("salary_expectation") or "").strip(),
                    (body.get("recruiter_name") or "").strip(),
                    (body.get("recruiter_contact") or "").strip(),
                    (body.get("resume_version") or "").strip(),
                    applied_date,
                    (body.get("next_action_date") or "").strip(),
                    (body.get("next_action_note") or "").strip(),
                    (body.get("notes") or "").strip(),
                    ts,
                    ts,
                ),
            )
            app_id = cur.lastrowid
            conn.execute(
                """
                INSERT INTO application_events (application_id, event_type, detail, created_at)
                VALUES (?, 'created', ?, ?)
                """,
                (app_id, f"Created application in stage '{status}'", ts),
            )
            row = conn.execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()

        self._send_json(dict(row), status=HTTPStatus.CREATED)

    def _handle_patch_application(self, app_id: int, body: dict[str, Any]) -> None:
        editable_cols = (
            "job_title",
            "company_or_agency",
            "end_client",
            "source",
            "job_url",
            "status",
            "priority",
            "salary_expectation",
            "recruiter_name",
            "recruiter_contact",
            "resume_version",
            "applied_date",
            "next_action_date",
            "next_action_note",
            "notes",
        )

        with get_conn() as conn:
            old = conn.execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()
            if not old:
                self._send_error_json("Application not found", HTTPStatus.NOT_FOUND)
                return

            sets = []
            params: list[Any] = []
            for col in editable_cols:
                if col in body:
                    val = str(body[col] if body[col] is not None else "").strip()
                    sets.append(f"{col} = ?")
                    params.append(val)

            new_status = body.get("status")
            if (
                new_status
                and new_status != "Saved"
                and not old["applied_date"]
                and "applied_date" not in body
            ):
                sets.append("applied_date = ?")
                params.append(date.today().isoformat())

            if not sets:
                self._send_json(dict(old))
                return

            ts = now_iso()
            sets.append("updated_at = ?")
            params.append(ts)
            params.append(app_id)

            conn.execute(f"UPDATE applications SET {', '.join(sets)} WHERE id = ?", params)

            if new_status and new_status != old["status"]:
                conn.execute(
                    """
                    INSERT INTO application_events (application_id, event_type, detail, created_at)
                    VALUES (?, 'status_change', ?, ?)
                    """,
                    (app_id, f"Moved from '{old['status']}' → '{new_status}'", ts),
                )

            updated = conn.execute("SELECT * FROM applications WHERE id = ?", (app_id,)).fetchone()
        self._send_json(dict(updated))

    def _handle_add_application_event(self, app_id: int, body: dict[str, Any]) -> None:
        detail = (body.get("detail") or "").strip()
        if not detail:
            raise ValueError("Activity note cannot be empty.")
        ts = now_iso()
        with get_conn() as conn:
            conn.execute(
                """
                INSERT INTO application_events (application_id, event_type, detail, created_at)
                VALUES (?, 'note', ?, ?)
                """,
                (app_id, detail, ts),
            )
            conn.execute("UPDATE applications SET updated_at = ? WHERE id = ?", (ts, app_id))
            events = [
                dict(e)
                for e in conn.execute(
                    "SELECT * FROM application_events WHERE application_id = ? ORDER BY id DESC",
                    (app_id,),
                ).fetchall()
            ]
        self._send_json(events, status=HTTPStatus.CREATED)

    def _handle_export_applications_csv(self) -> None:
        with get_conn() as conn:
            rows = conn.execute("SELECT * FROM applications ORDER BY updated_at DESC").fetchall()

        buf = io.StringIO()
        writer = csv.writer(buf)
        headers = [
            "ID",
            "Job Title",
            "Company / Agency",
            "End Client / Ministry",
            "Status",
            "Priority",
            "Source",
            "Salary Range",
            "Applied Date",
            "Next Action Date",
            "Next Action Note",
            "Recruiter Name",
            "Recruiter Contact",
            "Resume Version",
            "Job URL",
            "Notes",
            "Updated At",
        ]
        writer.writerow(headers)
        for r in rows:
            writer.writerow(
                [
                    r["id"],
                    r["job_title"],
                    r["company_or_agency"],
                    r["end_client"],
                    r["status"],
                    r["priority"],
                    r["source"],
                    r["salary_expectation"],
                    r["applied_date"],
                    r["next_action_date"],
                    r["next_action_note"],
                    r["recruiter_name"],
                    r["recruiter_contact"],
                    r["resume_version"],
                    r["job_url"],
                    r["notes"],
                    r["updated_at"],
                ]
            )

        raw = ("\ufeff" + buf.getvalue()).encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/csv; charset=utf-8")
        self.send_header(
            "Content-Disposition",
            f'attachment; filename="misty_job_applications_{date.today().isoformat()}.csv"',
        )
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    # ---- Settings & Telegram ----
    def _handle_get_settings(self) -> None:
        raw = get_settings()
        is_owner = self._is_owner_mode()
        safe = {
            "cgov_enabled": raw.get("cgov_enabled", "true"),
            "mcf_enabled": raw.get("mcf_enabled", "true"),
            "min_salary_sgd": raw.get("min_salary_sgd", "0"),
            "telegram_enabled": raw.get("telegram_enabled", "false"),
            "daily_run_time": raw.get("daily_run_time", "08:30"),
            "telegram_bot_token": raw.get("telegram_bot_token", "") if is_owner else "",
            "telegram_chat_id": raw.get("telegram_chat_id", "") if is_owner else "",
            "gemini_api_key": raw.get("gemini_api_key", "") if is_owner else "",
            "gemini_configured": bool(_get_gemini_api_key()),
            "telegram_configured": bool(raw.get("telegram_bot_token") and raw.get("telegram_chat_id")),
        }
        self._send_json(safe)

    def _handle_put_settings(self, body: dict[str, Any]) -> None:
        allowed_keys = {
            "cgov_enabled",
            "mcf_enabled",
            "match_all_if_no_keywords",
            "min_salary_sgd",
            "telegram_enabled",
            "telegram_bot_token",
            "telegram_chat_id",
            "gemini_api_key",
            "daily_run_time",
        }
        filtered = {k: v for k, v in body.items() if k in allowed_keys}

        new_pw = (body.get("new_owner_passcode") or "").strip()
        extra_headers: list[tuple[str, str]] = []
        if new_pw:
            if len(new_pw) < 4:
                raise ValueError("New passcode must be at least 4 characters.")
            if (os.environ.get("OWNER_PASSCODE") or os.environ.get("ADMIN_PASSWORD") or "").strip():
                raise ValueError("Passcode is currently locked via cloud environment variable OWNER_PASSCODE.")
            filtered["owner_passcode"] = new_pw

        update_settings(filtered)

        if new_pw:
            # Issue refreshed session cookie for new passcode
            token = _expected_session_token()
            cookie_val = f"{COOKIE_NAME}={token}; Path=/; HttpOnly; SameSite=Lax; Max-Age=2592000"
            extra_headers.append(("Set-Cookie", cookie_val))

        raw = get_settings()
        self._send_json(
            {
                "cgov_enabled": raw.get("cgov_enabled", "true"),
                "mcf_enabled": raw.get("mcf_enabled", "true"),
                "min_salary_sgd": raw.get("min_salary_sgd", "0"),
                "telegram_enabled": raw.get("telegram_enabled", "false"),
                "telegram_bot_token": raw.get("telegram_bot_token", ""),
                "telegram_chat_id": raw.get("telegram_chat_id", ""),
            },
            extra_headers=extra_headers,
        )

    def _handle_test_telegram(self, body: dict[str, Any]) -> None:
        settings = get_settings()
        token = (body.get("telegram_bot_token") or settings.get("telegram_bot_token") or "").strip()
        chat_id = (body.get("telegram_chat_id") or settings.get("telegram_chat_id") or "").strip()
        ok, msg = send_telegram_message(
            token,
            chat_id,
            "💼 <b>MistyJobsGoWhere connected!</b>\nYour daily job alerts from Careers@Gov and MyCareersFuture are ready.",
        )
        if not ok:
            raise ValueError(msg)
        self._send_json({"ok": True, "message": "Test Telegram message sent!"})


def main() -> None:
    default_host = os.environ.get("HOST", "127.0.0.1")
    default_port = int(os.environ.get("PORT", "8765"))

    parser = argparse.ArgumentParser(description="Start MistyJobsGoWhere web server.")
    parser.add_argument("--host", default=default_host, help="Host interface")
    parser.add_argument("--port", type=int, default=default_port, help="Port")
    parser.add_argument("--open-browser", action="store_true", help="Open browser automatically")
    args = parser.parse_args()

    init_db()

    # Auto-populate live Singapore job matches on cold start (e.g. Cloud Run container boot)
    with get_conn() as conn:
        existing_jobs = conn.execute("SELECT COUNT(*) FROM discovered_jobs").fetchone()[0]
    if existing_jobs == 0:
        def _startup_scan() -> None:
            if SCAN_LOCK.acquire(blocking=False):
                try:
                    print("Cold start detected — running initial live portal scan...", flush=True)
                    res = run_monitor(trigger_type="scheduled")
                    print(f"Initial scan completed: {res.get('message')}", flush=True)
                except Exception as exc:
                    print(f"Initial scan warning: {exc}", flush=True)
                finally:
                    SCAN_LOCK.release()

        threading.Thread(target=_startup_scan, daemon=True).start()

    server = ThreadingHTTPServer((args.host, args.port), CareerHubHandler)
    url = f"http://{args.host}:{args.port}"
    print(f"MistyJobsGoWhere running at {url}", flush=True)
    if args.open_browser:
        threading.Timer(0.6, lambda: webbrowser.open(url)).start()

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down server...", flush=True)
        server.server_close()


if __name__ == "__main__":
    main()
