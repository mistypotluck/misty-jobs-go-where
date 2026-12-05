"""Daily job monitor runner, keyword matcher, and Telegram Bot notifier."""

from __future__ import annotations

import argparse
import html as html_lib
import json
import sys
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from db import get_conn, get_settings, init_db, now_iso
from scrapers import fetch_careers_gov_jobs, fetch_mcf_agency_jobs


def _scope_matches(rule_scope: str, job_source: str) -> bool:
    return rule_scope in ("both", "", job_source)


def match_job(
    job: dict[str, Any],
    keywords: list[dict[str, Any]],
    min_salary_sgd: int = 0,
    match_all_if_no_keywords: bool = True,
) -> tuple[bool, list[str]]:
    """
    Evaluate whether a scraped job matches active watch rules.
    Returns (matched, list_of_matched_keyword_phrases).
    """
    source = job["source"]
    enabled_kw = [k for k in keywords if k.get("enabled") and _scope_matches(k.get("source_scope", "both"), source)]

    includes = [k["phrase"] for k in enabled_kw if k["kind"] == "include"]
    excludes = [k["phrase"] for k in enabled_kw if k["kind"] == "exclude"]
    cgov_agencies = [k["phrase"] for k in enabled_kw if k["kind"] == "cgov_agency"]

    # Optional Careers@Gov specific agency whitelist
    if source == "careers_gov" and cgov_agencies:
        agency_lower = (job.get("company_or_agency") or "").lower()
        if not any(ag.lower() in agency_lower for ag in cgov_agencies):
            return False, []

    # Salary floor check (only reject if job explicitly states max salary below floor)
    if min_salary_sgd > 0:
        sal_max = job.get("salary_max")
        sal_min = job.get("salary_min")
        effective = sal_max or sal_min
        if isinstance(effective, int) and effective > 0 and effective < min_salary_sgd:
            return False, []

    searchable = " | ".join(
        [
            job.get("title") or "",
            job.get("department") or "",
            job.get("hiring_client") or "",
            job.get("raw_snippet") or "",
        ]
    ).lower()

    title_lower = (job.get("title") or "").lower()

    # Check exclusions primarily against job title so broad words like "Intern" don't false-trigger on descriptions
    for ex in excludes:
        ex_l = ex.lower().strip()
        if ex_l and ex_l in title_lower:
            return False, []

    if not includes:
        return (True, ["All roles"]) if match_all_if_no_keywords else (False, [])

    matched_phrases: list[str] = []
    for inc in includes:
        inc_l = inc.lower().strip()
        if inc_l and inc_l in searchable:
            matched_phrases.append(inc)

    return (len(matched_phrases) > 0, matched_phrases)


def send_telegram_message(bot_token: str, chat_id: str, html_text: str, timeout: int = 15) -> tuple[bool, str]:
    token = bot_token.strip()
    cid = chat_id.strip()
    if not token or not cid:
        return False, "Telegram Bot Token or Chat ID is missing."

    url = f"https://api.telegram.org/bot{token}/sendMessage"
    payload = json.dumps(
        {
            "chat_id": cid,
            "text": html_text,
            "parse_mode": "HTML",
            "disable_web_page_preview": True,
        }
    ).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=payload,
        headers={"Content-Type": "application/json", "User-Agent": "SGCareerHub/1.0"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = json.loads(resp.read().decode("utf-8", errors="replace"))
            if body.get("ok"):
                return True, "Sent"
            return False, str(body.get("description") or "Unknown Telegram error")
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        try:
            desc = json.loads(err_body).get("description", err_body)
        except Exception:
            desc = err_body
        return False, f"Telegram HTTP {exc.code}: {desc}"
    except Exception as exc:
        return False, str(exc)


def send_telegram_digest(
    bot_token: str,
    chat_id: str,
    jobs: list[dict[str, Any]],
) -> tuple[int, str]:
    """Send formatted Telegram digest in chunks of up to 12 jobs per message."""
    if not jobs:
        return 0, "No jobs to alert."

    chunk_size = 12
    sent_jobs = 0
    total_jobs = len(jobs)

    for start in range(0, total_jobs, chunk_size):
        batch = jobs[start : start + chunk_size]
        part_label = (
            f" (Part {start // chunk_size + 1}/{(total_jobs + chunk_size - 1) // chunk_size})"
            if total_jobs > chunk_size
            else ""
        )
        lines = [
            f"💼 <b>MistyJobsGoWhere Daily Alert{part_label}</b>",
            f"Found <b>{total_jobs}</b> matching role{'s' if total_jobs != 1 else ''}:",
            "",
        ]
        for idx, j in enumerate(batch, start=start + 1):
            badge = "🏛 Careers@Gov" if j["source"] == "careers_gov" else "🏢 MCF Agency"
            title_esc = html_lib.escape(j["title"])
            org_esc = html_lib.escape(j["company_or_agency"])
            client_part = f" (Client: {html_lib.escape(j['hiring_client'])})" if j.get("hiring_client") else ""
            sal_part = f"\n   💰 {html_lib.escape(j['salary_text'])}" if j.get("salary_text") else ""
            kws = j.get("matched_keywords") or []
            if isinstance(kws, str):
                try:
                    kws = json.loads(kws)
                except Exception:
                    kws = []
            kw_part = f"\n   🏷 Matched: <i>{html_lib.escape(', '.join(kws[:4]))}</i>" if kws else ""
            url_esc = html_lib.escape(j["url"], quote=True)

            lines.append(
                f"{idx}. <a href=\"{url_esc}\"><b>{title_esc}</b></a>\n"
                f"   {badge} · {org_esc}{client_part}{sal_part}{kw_part}"
            )
            lines.append("")

        ok, msg = send_telegram_message(bot_token, chat_id, "\n".join(lines).strip())
        if not ok:
            return sent_jobs, msg
        sent_jobs += len(batch)

    return sent_jobs, "OK"


def run_monitor(trigger_type: str = "manual") -> dict[str, Any]:
    """Execute a full scan across Careers@Gov and enabled MyCareersFuture agencies."""
    init_db()
    settings = get_settings()
    started = now_iso()

    with get_conn() as conn:
        cur = conn.execute(
            """
            INSERT INTO monitor_runs (started_at, trigger_type, status)
            VALUES (?, ?, 'running')
            """,
            (started, trigger_type),
        )
        run_id = cur.lastrowid
        keywords = [dict(r) for r in conn.execute("SELECT * FROM watch_keywords").fetchall()]
        agencies = [
            dict(r)
            for r in conn.execute("SELECT * FROM agencies WHERE enabled = 1 ORDER BY id ASC").fetchall()
        ]

    cgov_enabled = settings.get("cgov_enabled", "true").lower() == "true"
    mcf_enabled = settings.get("mcf_enabled", "true").lower() == "true"
    match_all_empty = settings.get("match_all_if_no_keywords", "true").lower() == "true"
    try:
        min_salary = int(settings.get("min_salary_sgd") or 0)
    except ValueError:
        min_salary = 0

    all_scraped: list[dict[str, Any]] = []
    cgov_scanned = 0
    mcf_scanned = 0
    errors: list[str] = []

    cgov_ok = False
    mcf_ok = True

    if cgov_enabled:
        try:
            cgov_jobs = fetch_careers_gov_jobs()
            cgov_scanned = len(cgov_jobs)
            all_scraped.extend(cgov_jobs)
            cgov_ok = True
        except Exception as exc:
            errors.append(f"Careers@Gov error: {exc}")

    if mcf_enabled and agencies:
        any_mcf_ok = False
        for ag in agencies:
            try:
                ag_jobs = fetch_mcf_agency_jobs(ag)
                mcf_scanned += len(ag_jobs)
                all_scraped.extend(ag_jobs)
                any_mcf_ok = True
                with get_conn() as conn:
                    conn.execute(
                        """
                        UPDATE agencies
                        SET active_job_count = ?, last_checked_at = ?
                        WHERE id = ?
                        """,
                        (len(ag_jobs), now_iso(), ag["id"]),
                    )
            except Exception as exc:
                mcf_ok = False
                errors.append(f"MCF ({ag['name']}) error: {exc}")
        if not any_mcf_ok:
            mcf_ok = False

    matched_count = 0
    new_count = 0
    matched_keys_by_source: dict[str, set[str]] = {"careers_gov": set(), "mcf": set()}
    ts_now = now_iso()

    with get_conn() as conn:
        existing_rows = {
            r["external_key"]: r["is_active_match"]
            for r in conn.execute(
                "SELECT external_key, is_active_match FROM discovered_jobs"
            ).fetchall()
        }

        for job in all_scraped:
            is_match, matched_kws = match_job(
                job,
                keywords=keywords,
                min_salary_sgd=min_salary,
                match_all_if_no_keywords=match_all_empty,
            )
            if not is_match:
                continue

            matched_count += 1
            ext_key = job["external_key"]
            matched_keys_by_source[job["source"]].add(ext_key)
            kw_json = json.dumps(matched_kws)

            if ext_key not in existing_rows:
                new_count += 1
                existing_rows[ext_key] = 1
                conn.execute(
                    """
                    INSERT INTO discovered_jobs (
                        external_key, source, title, company_or_agency, company_uen,
                        hiring_client, department, employment_type, experience_level,
                        salary_min, salary_max, salary_text, url, posted_at, closing_at,
                        matched_keywords, raw_snippet, first_seen_at, last_seen_at,
                        is_new, is_active_match
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 1, 1)
                    """,
                    (
                        ext_key,
                        job["source"],
                        job["title"],
                        job["company_or_agency"],
                        job["company_uen"],
                        job["hiring_client"],
                        job["department"],
                        job["employment_type"],
                        job["experience_level"],
                        job["salary_min"],
                        job["salary_max"],
                        job["salary_text"],
                        job["url"],
                        job["posted_at"],
                        job["closing_at"],
                        kw_json,
                        job["raw_snippet"],
                        ts_now,
                        ts_now,
                    ),
                )
            else:
                was_inactive = existing_rows[ext_key] == 0
                if was_inactive:
                    new_count += 1
                conn.execute(
                    """
                    UPDATE discovered_jobs
                    SET last_seen_at = ?,
                        is_active_match = 1,
                        is_new = CASE WHEN ? = 1 THEN 1 ELSE is_new END,
                        first_seen_at = CASE WHEN ? = 1 THEN ? ELSE first_seen_at END,
                        matched_keywords = ?,
                        salary_min = COALESCE(?, salary_min),
                        salary_max = COALESCE(?, salary_max),
                        salary_text = CASE WHEN ? != '' THEN ? ELSE salary_text END,
                        closing_at = CASE WHEN ? != '' THEN ? ELSE closing_at END
                    WHERE external_key = ?
                    """,
                    (
                        ts_now,
                        1 if was_inactive else 0,
                        1 if was_inactive else 0,
                        ts_now,
                        kw_json,
                        job["salary_min"],
                        job["salary_max"],
                        job["salary_text"],
                        job["salary_text"],
                        job["closing_at"],
                        job["closing_at"],
                        ext_key,
                    ),
                )

        # Deactivate stale matches from previous rule configurations so the feed always reflects current rules
        if not cgov_enabled:
            conn.execute("UPDATE discovered_jobs SET is_active_match = 0 WHERE source = 'careers_gov'")
        elif cgov_ok:
            conn.execute(
                "UPDATE discovered_jobs SET is_active_match = 0 WHERE source = 'careers_gov' AND last_seen_at != ?",
                (ts_now,),
            )

        if not mcf_enabled or not agencies:
            conn.execute("UPDATE discovered_jobs SET is_active_match = 0 WHERE source = 'mcf'")
        elif mcf_ok:
            conn.execute(
                "UPDATE discovered_jobs SET is_active_match = 0 WHERE source = 'mcf' AND last_seen_at != ?",
                (ts_now,),
            )

    # Telegram alert if configured
    telegram_sent = 0
    tg_enabled = settings.get("telegram_enabled", "false").lower() == "true"
    tg_token = settings.get("telegram_bot_token", "").strip()
    tg_chat = settings.get("telegram_chat_id", "").strip()

    if tg_enabled and tg_token and tg_chat:
        with get_conn() as conn:
            unalerted = [
                dict(r)
                for r in conn.execute(
                    """
                    SELECT * FROM discovered_jobs
                    WHERE alerted_telegram = 0 AND is_dismissed = 0 AND is_active_match = 1
                    ORDER BY first_seen_at DESC
                    LIMIT 36
                    """
                ).fetchall()
            ]
        if unalerted:
            sent_n, tg_msg = send_telegram_digest(tg_token, tg_chat, unalerted)
            telegram_sent = sent_n
            if sent_n > 0:
                alerted_ids = [j["id"] for j in unalerted[:sent_n]]
                placeholders = ",".join("?" for _ in alerted_ids)
                with get_conn() as conn:
                    conn.execute(
                        f"UPDATE discovered_jobs SET alerted_telegram = 1 WHERE id IN ({placeholders})",
                        alerted_ids,
                    )
            if tg_msg != "OK":
                errors.append(f"Telegram error: {tg_msg}")

    finished = now_iso()
    status = "completed_with_warnings" if errors else "completed"
    summary_msg = "; ".join(errors) if errors else f"Scanned {cgov_scanned + mcf_scanned} jobs, {matched_count} matched ({new_count} new)."

    with get_conn() as conn:
        conn.execute(
            """
            UPDATE monitor_runs
            SET finished_at = ?, status = ?, cgov_scanned = ?, mcf_scanned = ?,
                matched_count = ?, new_count = ?, telegram_sent = ?, message = ?
            WHERE id = ?
            """,
            (
                finished,
                status,
                cgov_scanned,
                mcf_scanned,
                matched_count,
                new_count,
                telegram_sent,
                summary_msg,
                run_id,
            ),
        )

    return {
        "run_id": run_id,
        "started_at": started,
        "finished_at": finished,
        "status": status,
        "cgov_scanned": cgov_scanned,
        "mcf_scanned": mcf_scanned,
        "matched_count": matched_count,
        "new_count": new_count,
        "telegram_sent": telegram_sent,
        "message": summary_msg,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Run SG Career Switcher daily job monitor.")
    parser.add_argument(
        "--trigger",
        default="scheduled",
        choices=["manual", "scheduled"],
        help="Trigger source recorded in run logs.",
    )
    args = parser.parse_args()
    result = run_monitor(trigger_type=args.trigger)
    print(json.dumps(result, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
