"""
Job Digest API — real listing sources.

v2 changes from the first version:
  - Added Himalayas and Jobicy (both free, no-auth, higher volume than
    RemoteOK/Remotive/WWR alone).
  - Matching switched from exact-phrase substrings to regex patterns with
    word boundaries. This catches phrasing variants ("Artificial
    Intelligence Engineer", "AI/ML Developer") that exact-phrase matching
    missed, without false-positiving on things like "ai" inside "email".
  - Added automation-engineering role patterns (Automation Engineer, RPA
    Developer, Workflow Automation, Process Automation) alongside the
    original AI/ML-focused ones.

No seen_jobs.json tracking here — that's Postgres's job now (job_listings.
source_id has a unique constraint). This endpoint always returns everything
currently matching; staleness/dedup is the pipeline's responsibility, not
the source's.

Run standalone for local testing:
    uvicorn main:app --reload --port 8000
"""

import re
import sys
from datetime import datetime, timezone

import feedparser
import requests
from fastapi import FastAPI
from pydantic import BaseModel

app = FastAPI(title="Job Digest API")

# ---------------------------------------------------------------------------
# CONFIG — edit freely. Tier value = match_score assigned to that keyword.
# Patterns use \b word boundaries so short terms (ai, ml, rpa) don't match
# inside unrelated words (email, html). A title gets its HIGHEST matching
# tier, not a sum of all matches.
# ---------------------------------------------------------------------------
TIER_PATTERNS = {
    90: [
        r'\bai\s*/?\s*ml\s+(engineer|developer|specialist)\b',
        r'\bartificial intelligence\s+(engineer|developer|specialist)\b',
        r'\bmachine learning\s+(engineer|developer|specialist)\b',
        r'\bml\s+engineer\b', r'\bllm\s+engineer\b',
        r'\bapplied ai\s+(engineer|developer)\b',
        r'\bai software engineer\b', r'\bnlp engineer\b', r'\brag engineer\b',
        r'\bai automation engineer\b', r'\bai\s+engineer\b', r'\bai\s+developer\b',
    ],
    88: [
        r'\bautomation\s+(engineer|developer|architect|specialist)\b',
        r'\bworkflow automation\b', r'\bprocess automation\b',
        r'\brpa\s+(developer|engineer|specialist)\b',
        r'\bai automation architect\b',
    ],
    75: [
        r'\bgenerative ai\b', r'\bgenai\b', r'\bgen ai\b',
        r'\bai agent(s)?\b', r'\bagentic ai\b',
    ],
    65: [
        r'\bgtm engineer\b', r'\bworkflow developer\b',
        r'\bintegration engineer\b', r'\bno-code developer\b',
        r'\blow-code developer\b', r'\bn8n\b', r'\bzapier\b',
    ],
    55: [
        r'\bai content strategist\b', r'\bcontent strategist\b',
        r'\bdeveloper advocate\b',
    ],
}

EXCLUDE_TERMS = [
    "senior", "staff", "principal", "lead ", "director", "head of",
    "10+ years", "8+ years", "unpaid", "internship",
]

WWR_RSS_FEEDS = {
    "Programming": "https://weworkremotely.com/categories/remote-programming-jobs.rss",
    "DevOps & Sysadmin": "https://weworkremotely.com/categories/remote-devops-sysadmin-jobs.rss",
}

# Himalayas' search endpoint needs a query string, so we search once per
# core term rather than pulling the whole feed and filtering locally —
# fewer results to transfer, and it's their API doing the heavy lifting.
HIMALAYAS_SEARCH_TERMS = ["ai engineer", "automation engineer", "machine learning"]


class Listing(BaseModel):
    source_id: str
    title: str
    company: str
    source: str
    match_score: float
    url: str


class DigestResponse(BaseModel):
    fetched_at: str
    count: int
    listings: list[Listing]


def compute_match_score(title: str) -> float | None:
    """Returns the highest tier score this title matches, or None if it
    doesn't match anything (or hits an exclude term)."""
    t = title.lower()
    if any(bad in t for bad in EXCLUDE_TERMS):
        return None
    best = None
    for score, patterns in TIER_PATTERNS.items():
        if any(re.search(p, t) for p in patterns):
            if best is None or score > best:
                best = score
    return best


def fetch_remoteok() -> list[dict]:
    jobs = []
    try:
        headers = {"User-Agent": "Mozilla/5.0 (job-digest-api)"}
        resp = requests.get("https://remoteok.com/api", headers=headers, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        for item in data[1:]:
            title = item.get("position", "")
            score = compute_match_score(title)
            if score is None:
                continue
            jobs.append({
                "source_id": f"remoteok:{item.get('id')}",
                "source": "RemoteOK",
                "title": title,
                "company": item.get("company", "Unknown") or "Unknown",
                "url": item.get("url", ""),
                "match_score": score,
            })
    except Exception as e:
        print(f"RemoteOK fetch failed: {e}", file=sys.stderr)
    return jobs


def fetch_remotive() -> list[dict]:
    jobs = []
    try:
        resp = requests.get(
            "https://remotive.com/api/remote-jobs",
            params={"search": "AI engineer"},
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
        for item in data.get("jobs", []):
            title = item.get("title", "")
            score = compute_match_score(title)
            if score is None:
                continue
            jobs.append({
                "source_id": f"remotive:{item.get('id')}",
                "source": "Remotive",
                "title": title,
                "company": item.get("company_name", "Unknown") or "Unknown",
                "url": item.get("url", ""),
                "match_score": score,
            })
    except Exception as e:
        print(f"Remotive fetch failed: {e}", file=sys.stderr)
    return jobs


def fetch_wwr() -> list[dict]:
    jobs = []
    for category, feed_url in WWR_RSS_FEEDS.items():
        try:
            parsed = feedparser.parse(feed_url)
            for entry in parsed.entries:
                title = entry.get("title", "")
                score = compute_match_score(title)
                if score is None:
                    continue
                company = "Unknown"
                if ":" in title:
                    company = title.split(":", 1)[0].strip()
                jobs.append({
                    "source_id": f"wwr:{entry.get('id', entry.get('link'))}",
                    "source": f"We Work Remotely ({category})",
                    "title": title,
                    "company": company,
                    "url": entry.get("link", ""),
                    "match_score": score,
                })
        except Exception as e:
            print(f"WWR ({category}) fetch failed: {e}", file=sys.stderr)
    return jobs


def fetch_himalayas() -> list[dict]:
    """Free public API, no auth. Docs: https://himalayas.app/api
    We query per search term rather than filtering the full feed locally."""
    jobs = []
    for term in HIMALAYAS_SEARCH_TERMS:
        try:
            resp = requests.get(
                "https://himalayas.app/jobs/api/search",
                params={"q": term, "sort": "recent"},
                timeout=15,
            )
            resp.raise_for_status()
            data = resp.json()
            # The endpoint may return a bare list or {"jobs": [...]} —
            # handle both since this isn't confirmed in their docs.
            items = data if isinstance(data, list) else data.get("jobs", [])
            for item in items:
                title = item.get("title", "")
                score = compute_match_score(title)
                if score is None:
                    continue
                jobs.append({
                    "source_id": f"himalayas:{item.get('guid', item.get('applicationLink', title))}",
                    "source": "Himalayas",
                    "title": title,
                    "company": item.get("companyName", "Unknown") or "Unknown",
                    "url": item.get("applicationLink", ""),
                    "match_score": score,
                })
        except Exception as e:
            print(f"Himalayas fetch ({term}) failed: {e}", file=sys.stderr)
    return jobs


def fetch_jobicy() -> list[dict]:
    """Free public API, no auth. Docs: https://jobicy.com/jobs-rss-feed
    Jobicy asks that automated polling stay to a few times a day, not
    continuous — fine for an 8am daily run."""
    jobs = []
    try:
        resp = requests.get(
            "https://jobicy.com/api/v2/remote-jobs",
            params={"count": 50, "tag": "engineer"},
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
        for item in data.get("jobs", []):
            title = item.get("jobTitle", "")
            score = compute_match_score(title)
            if score is None:
                continue
            jobs.append({
                "source_id": f"jobicy:{item.get('id')}",
                "source": "Jobicy",
                "title": title,
                "company": item.get("companyName", "Unknown") or "Unknown",
                "url": item.get("url", ""),
                "match_score": score,
            })
    except Exception as e:
        print(f"Jobicy fetch failed: {e}", file=sys.stderr)
    return jobs


def fetch_listings() -> list[dict]:
    listings = []
    listings += fetch_remoteok()
    listings += fetch_remotive()
    listings += fetch_wwr()
    listings += fetch_himalayas()
    listings += fetch_jobicy()
    return listings


@app.get("/digest", response_model=DigestResponse)
def get_digest():
    listings = fetch_listings()
    return DigestResponse(
        fetched_at=datetime.now(timezone.utc).isoformat(),
        count=len(listings),
        listings=listings,
    )


@app.get("/health")
def health():
    return {"status": "ok"}
