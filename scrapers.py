"""Live job extractors for Careers@Gov and MyCareersFuture (Singapore)."""

from __future__ import annotations

import html as html_lib
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/131.0.0.0 Safari/537.36"
)

UEN_REGEX = re.compile(
    r"\b([0-9]{8,9}[A-Z]|[TSR][0-9]{2}[A-Z]{2}[0-9]{4}[A-Z])\b",
    re.IGNORECASE,
)


def _clean_undef(val: Any) -> str:
    if val is None or val == "$undefined":
        return ""
    return str(val).strip()


def _strip_html(raw_html: str, max_len: int = 320) -> str:
    if not raw_html:
        return ""
    txt = re.sub(r"<[^>]+>", " ", raw_html)
    txt = html_lib.unescape(txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    if len(txt) > max_len:
        return txt[: max_len - 1].rstrip() + "…"
    return txt


def _ts_ms_to_date(ts_ms: Any) -> str:
    if not isinstance(ts_ms, (int, float)) or ts_ms <= 0:
        return ""
    # Careers@Gov uses sentinel 253402214400000 (year 9999) when no closing date is set
    if ts_ms >= 4102444800000:  # >= 2100-01-01
        return ""
    try:
        dt = datetime.fromtimestamp(ts_ms / 1000.0, tz=timezone.utc).astimezone()
        return dt.strftime("%Y-%m-%d")
    except Exception:
        return ""


def fetch_careers_gov_jobs(timeout: int = 25) -> list[dict[str, Any]]:
    """Fetch all active public sector jobs from https://jobs.careers.gov.sg."""
    req = urllib.request.Request(
        "https://jobs.careers.gov.sg",
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        page_html = resp.read().decode("utf-8", errors="replace")

    scripts = re.findall(
        r'<script>self\.__next_f\.push\(\[1,"(.*?)"\]\)</script>',
        page_html,
        re.DOTALL,
    )

    raw_jobs: list[dict[str, Any]] = []
    decoder = json.JSONDecoder()
    for chunk in scripts:
        if '\\"jobs\\":[' not in chunk:
            continue
        try:
            decoded_str = json.loads(f'"{chunk}"')
            marker = '"jobs":['
            idx = decoded_str.find(marker)
            if idx != -1:
                parsed_list, _ = decoder.raw_decode(decoded_str[idx + len('"jobs":') :])
                if isinstance(parsed_list, list) and parsed_list:
                    raw_jobs = parsed_list
                    break
        except Exception:
            continue

    normalized: list[dict[str, Any]] = []
    for item in raw_jobs:
        if not item.get("isAvailable", True):
            continue
        job_id = _clean_undef(item.get("id"))
        job_source = _clean_undef(item.get("jobSource")) or "hrp"
        title = _clean_undef(item.get("name"))
        agency = _clean_undef(item.get("agency")) or "Singapore Public Service"
        if not job_id or not title:
            continue

        exp_levels = item.get("experienceLevels")
        exp_str = ", ".join(str(x) for x in exp_levels) if isinstance(exp_levels, list) else ""

        salary_range = _clean_undef(item.get("salaryRange"))
        one_liner = _clean_undef(item.get("oneLinerDesc"))
        dept = _clean_undef(item.get("department"))
        emp_type = _clean_undef(item.get("employmentType"))

        url = f"https://jobs.careers.gov.sg/jobs/{job_source}/{job_id}"

        normalized.append(
            {
                "external_key": f"cgov:{job_source}/{job_id}",
                "source": "careers_gov",
                "title": title,
                "company_or_agency": agency,
                "company_uen": "",
                "hiring_client": "",
                "department": dept,
                "employment_type": emp_type,
                "experience_level": exp_str,
                "salary_min": None,
                "salary_max": None,
                "salary_text": salary_range,
                "url": url,
                "posted_at": _ts_ms_to_date(item.get("activityTimestamp")),
                "closing_at": _ts_ms_to_date(item.get("closingTimestamp")),
                "raw_snippet": one_liner,
            }
        )

    return normalized


def _derive_search_term(company_name: str) -> str:
    cleaned = re.sub(
        r"\b(PTE\.?\s*LTD\.?|PRIVATE\s+LIMITED|LIMITED|LTD\.?|SINGAPORE|S'PORE|\(S\)|LLP)\b",
        "",
        company_name,
        flags=re.IGNORECASE,
    )
    cleaned = re.sub(r"[^A-Za-z0-9& -]+", " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned or company_name.strip()


def resolve_mcf_agency(user_input: str, timeout: int = 20) -> dict[str, str]:
    """
    Resolve a MyCareersFuture company URL, UEN, or agency name into
    {uen, name, search_term, profile_url}.
    """
    raw = user_input.strip()
    if not raw:
        raise ValueError("Please provide a MyCareersFuture company URL, UEN, or agency name.")

    uen_match = UEN_REGEX.search(raw)
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}

    if uen_match:
        uen = uen_match.group(1).upper()
        api_url = f"https://api.mycareersfuture.gov.sg/v2/companies/{urllib.parse.quote(uen)}"
        req = urllib.request.Request(api_url, headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                comp = json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            raise ValueError(f"Could not find UEN '{uen}' on MyCareersFuture (HTTP {exc.code}).") from exc

        name = (comp.get("name") or uen).strip()
        slug = re.sub(r"[^a-z0-9]+", "-", _derive_search_term(name).lower()).strip("-")
        profile_url = (
            raw
            if raw.startswith("http") and "mycareersfuture.gov.sg/companies/" in raw
            else f"https://www.mycareersfuture.gov.sg/companies/{slug}-{uen}"
        )
        return {
            "uen": uen,
            "name": name,
            "search_term": _derive_search_term(name),
            "profile_url": profile_url,
        }

    # Otherwise search by agency name via /v2/jobs to discover its UEN
    q_url = (
        "https://api.mycareersfuture.gov.sg/v2/jobs?limit=25&page=0&search="
        + urllib.parse.quote(raw)
    )
    req = urllib.request.Request(q_url, headers=headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8", errors="replace"))

    needle = raw.lower()
    for job in payload.get("results") or []:
        pc = job.get("postedCompany") or {}
        pc_name = (pc.get("name") or "").strip()
        pc_uen = (pc.get("uen") or "").strip().upper()
        if pc_uen and needle in pc_name.lower():
            slug = re.sub(r"[^a-z0-9]+", "-", _derive_search_term(pc_name).lower()).strip("-")
            return {
                "uen": pc_uen,
                "name": pc_name,
                "search_term": _derive_search_term(pc_name),
                "profile_url": f"https://www.mycareersfuture.gov.sg/companies/{slug}-{pc_uen}",
            }

    raise ValueError(
        f"Could not resolve '{raw}' to an active company on MyCareersFuture. "
        "Try pasting the full MyCareersFuture company URL or UEN (e.g. 200409964K)."
    )


def _format_mcf_salary(sal: dict[str, Any] | None) -> tuple[int | None, int | None, str]:
    if not isinstance(sal, dict):
        return None, None, ""
    s_min = sal.get("minimum")
    s_max = sal.get("maximum")
    s_type = ((sal.get("type") or {}).get("salaryType") or "Monthly").strip()
    min_int = int(s_min) if isinstance(s_min, (int, float)) and s_min > 0 else None
    max_int = int(s_max) if isinstance(s_max, (int, float)) and s_max > 0 else None

    if min_int and max_int:
        if min_int == max_int:
            txt = f"S${min_int:,} / {s_type}"
        else:
            txt = f"S${min_int:,} – S${max_int:,} / {s_type}"
    elif min_int:
        txt = f"From S${min_int:,} / {s_type}"
    elif max_int:
        txt = f"Up to S${max_int:,} / {s_type}"
    else:
        txt = ""
    return min_int, max_int, txt


def fetch_mcf_agency_jobs(
    agency: dict[str, Any],
    max_pages: int = 4,
    timeout: int = 25,
) -> list[dict[str, Any]]:
    """Fetch active MyCareersFuture job postings for a specific recruitment agency / employer."""
    target_uen = (agency.get("uen") or "").strip().upper()
    search_term = (agency.get("search_term") or agency.get("name") or "").strip()
    headers = {"User-Agent": USER_AGENT, "Accept": "application/json"}

    collected: list[dict[str, Any]] = []
    seen_uuids: set[str] = set()

    for page in range(max_pages):
        params = urllib.parse.urlencode(
            {
                "limit": 100,
                "page": page,
                "search": search_term,
                "sortBy": "new_posting_date",
            }
        )
        url = f"https://api.mycareersfuture.gov.sg/v2/jobs?{params}"
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            data = json.loads(resp.read().decode("utf-8", errors="replace"))

        results = data.get("results") or []
        if not results:
            break

        for item in results:
            uuid = (item.get("uuid") or "").strip()
            if not uuid or uuid in seen_uuids:
                continue

            posted_co = item.get("postedCompany") or {}
            posted_uen = (posted_co.get("uen") or "").strip().upper()
            posted_name = (posted_co.get("name") or agency.get("name") or "").strip()

            if target_uen and posted_uen != target_uen:
                continue

            seen_uuids.add(uuid)
            meta = item.get("metadata") or {}
            hiring_co = item.get("hiringCompany") or {}
            hiring_name = (hiring_co.get("name") or "").strip()

            cats = [
                c.get("category", "")
                for c in (item.get("categories") or [])
                if isinstance(c, dict) and c.get("category")
            ]
            emp_types = [
                e.get("employmentType", "")
                for e in (item.get("employmentTypes") or [])
                if isinstance(e, dict) and e.get("employmentType")
            ]
            pos_levels = [
                p.get("position", "")
                for p in (item.get("positionLevels") or [])
                if isinstance(p, dict) and p.get("position")
            ]
            min_exp = item.get("minimumYearsExperience")
            exp_parts = list(pos_levels)
            if isinstance(min_exp, int) and min_exp >= 0:
                exp_parts.append(f"{min_exp}+ yrs exp")

            skills = [
                s.get("skill", "")
                for s in (item.get("skills") or [])[:8]
                if isinstance(s, dict) and s.get("skill")
            ]

            sal_min, sal_max, sal_txt = _format_mcf_salary(item.get("salary"))
            desc_text = _strip_html(item.get("description") or "", max_len=260)
            if skills:
                desc_text = f"{desc_text} | Skills: {', '.join(skills)}" if desc_text else f"Skills: {', '.join(skills)}"

            job_url = (
                meta.get("jobDetailsUrl")
                or f"https://www.mycareersfuture.gov.sg/job/{uuid}"
            )

            collected.append(
                {
                    "external_key": f"mcf:{uuid}",
                    "source": "mcf",
                    "title": (item.get("title") or "Untitled Role").strip(),
                    "company_or_agency": posted_name,
                    "company_uen": posted_uen,
                    "hiring_client": hiring_name,
                    "department": ", ".join(cats[:3]),
                    "employment_type": ", ".join(emp_types),
                    "experience_level": " · ".join(exp_parts),
                    "salary_min": sal_min,
                    "salary_max": sal_max,
                    "salary_text": sal_txt,
                    "url": job_url,
                    "posted_at": (meta.get("newPostingDate") or meta.get("originalPostingDate") or ""),
                    "closing_at": (meta.get("expiryDate") or ""),
                    "raw_snippet": desc_text,
                }
            )

        total = int(data.get("total") or 0)
        if (page + 1) * 100 >= total:
            break

    return collected
