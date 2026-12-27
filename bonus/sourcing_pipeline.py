"""Isolated Optional Bonus Pipeline (+10 pts).

NEVER imported or executed during offline interviews or ranking.
Uses only publicly accessible, ToS-compliant REST APIs (GitHub Public REST Search API)
with zero login scraping.
"""

import json
import os
import re
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

TECH_KEYWORDS = {
    "python", "go", "golang", "rust", "c++", "c", "java", "javascript", "typescript",
    "sql", "postgres", "postgresql", "sqlite", "redis", "docker", "kubernetes",
    "react", "fastapi", "django", "flask", "node", "grpc", "raft", "distributed",
    "concurrency", "linux", "networking", "compiler", "database", "storage", "http",
}
ACTION_VERBS = re.compile(
    r"\b(build|design|implement|maintain|debug|optimize|write|deploy|scale|develop|architect)\b",
    re.I,
)
MUST_SECTION_RE = re.compile(r"(?i)(must[- ]have|required|requirements|minimum qualifications)")
GOOD_SECTION_RE = re.compile(r"(?i)(good[- ]to[- ]have|nice[- ]to[- ]have|preferred|bonus)")


def evaluate_and_extract_jd(jd_text: str) -> Dict[str, Any]:
    """JD Vagueness Gate: refuses underspecified JDs with explicit missing criteria."""
    text = (jd_text or "").strip()
    words = re.findall(r"[A-Za-z0-9_+#.-]+", text.lower())
    found_tech = sorted({w for w in words if w in TECH_KEYWORDS})
    has_scope = bool(ACTION_VERBS.search(text))
    bullets = [ln.strip("-*\u2022 \t") for ln in text.splitlines() if re.match(r"^\s*[-*\u2022]\s+\S+", ln)]

    missing: List[str] = []
    if len(words) < 25:
        missing.append("Role description is too short (<25 words) to define concrete scope.")
    if len(found_tech) < 2:
        missing.append("Missing concrete technical skills/stack (need at least 2 specific technologies).")
    if not has_scope:
        missing.append("Missing concrete engineering deliverables or responsibilities.")
    if len(bullets) < 2 and len(words) < 60:
        missing.append("Missing structured list of testable technical requirements.")

    if missing:
        return {
            "accepted": False,
            "reason": "Job description is too vague to source or verify candidates accurately.",
            "missing": missing,
            "must_have": [],
            "good_to_have": [],
        }

    must_have: List[str] = []
    good_to_have: List[str] = []
    bucket = "must"
    for line in text.splitlines():
        if GOOD_SECTION_RE.search(line):
            bucket = "good"
            continue
        if MUST_SECTION_RE.search(line):
            bucket = "must"
            continue
        m = re.match(r"^\s*[-*\u2022]\s+(\S.*)", line)
        if m:
            item = m.group(1).strip()
            if GOOD_SECTION_RE.search(item):
                good_to_have.append(item)
            elif bucket == "good":
                good_to_have.append(item)
            else:
                must_have.append(item)

    if not must_have:
        must_have = [f"Demonstrated proficiency in {t}" for t in found_tech[:4]]

    return {
        "accepted": True,
        "reason": "Job description has concrete technical requirements and engineering scope.",
        "missing": [],
        "skills": found_tech,
        "must_have": must_have,
        "good_to_have": good_to_have,
    }


def _http_get_json(url: str, headers: Optional[Dict[str, str]] = None, timeout: int = 10) -> Any:
    req_headers = {"User-Agent": "ai-interviewer-bonus-sourcer/1.0"}
    if headers:
        req_headers.update(headers)
    req = urllib.request.Request(url, headers=req_headers)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def discover_and_verify_github_candidates(
    skills: List[str],
    limit: int = 5,
    github_token: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Discover public developers via GitHub Public REST Search API and verify non-fork repo ownership."""
    if not skills:
        return []
    headers = {"Accept": "application/vnd.github+json"}
    token = github_token or os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"

    query = " ".join(skills[:3]) + " fork:false stars:>5"
    url = (
        "https://api.github.com/search/repositories?"
        + urllib.parse.urlencode({"q": query, "sort": "updated", "order": "desc", "per_page": min(15, limit * 3)})
    )
    data = _http_get_json(url, headers=headers)
    candidates: List[Dict[str, Any]] = []
    seen_users = set()

    for repo in data.get("items", []):
        owner = repo.get("owner") or {}
        login = owner.get("login")
        if not login or owner.get("type") != "User" or login in seen_users:
            continue
        seen_users.add(login)

        commits_url = f"https://api.github.com/repos/{login}/{repo['name']}/commits?per_page=20"
        try:
            commits = _http_get_json(commits_url, headers=headers)
        except Exception:
            commits = []

        authored_commits = 0
        for c in commits if isinstance(commits, list) else []:
            c_author = (c.get("author") or {}).get("login")
            if c_author and c_author.lower() == login.lower():
                authored_commits += 1

        total_checked = len(commits) if isinstance(commits, list) else 0
        authorship_ratio = round(authored_commits / max(1, total_checked), 2)
        verified = (
            not repo.get("fork", True)
            and int(repo.get("size", 0)) >= 20
            and authored_commits >= 3
            and authorship_ratio >= 0.5
        )

        candidates.append({
            "username": login,
            "profile_url": f"https://github.com/{login}",
            "sample_repo": repo.get("html_url"),
            "language": repo.get("language"),
            "stars": repo.get("stargazers_count", 0),
            "pushed_at": repo.get("pushed_at"),
            "checked_commits": total_checked,
            "authored_commits": authored_commits,
            "authorship_ratio": authorship_ratio,
            "verified": verified,
            "verification_reason": (
                f"Non-fork repo ({repo.get('size', 0)} KB), {authored_commits}/{total_checked} recent commits authored by {login}."
            ),
        })
        if len(candidates) >= limit:
            break

    return candidates


def run_sourcing_pipeline(jd_text: str, limit: int = 5) -> Dict[str, Any]:
    gate = evaluate_and_extract_jd(jd_text)
    if not gate["accepted"]:
        return gate
    candidates = discover_and_verify_github_candidates(gate["skills"], limit=limit)
    gate["candidates"] = candidates
    return gate