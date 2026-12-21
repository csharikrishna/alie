"""Safe, read-only GitHub repository search helper for ALIE Edge WEB turns.

Zero new dependencies: uses only the Python standard library and ``httpx``.
Never sends local source code, private paths, or credentials.
"""
from __future__ import annotations

import os
import re
from typing import Any

import httpx

_GH_QUERY_CUE_RE = re.compile(
    r"\b(github|gh\b|repos?|repositories|repository|open[- ]source|stars?\b|releases?\b|source\s+code)\b",
    re.IGNORECASE,
)
_STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "what", "how", "many", "have", "does", "from",
    "are", "you", "can", "about", "there", "github", "gh", "repo", "repos", "repository",
    "repositories", "open", "source", "code", "find", "search", "check", "show", "give", "link",
    "links", "url", "urls", "do", "we", "of", "on", "in", "is", "to", "by", "me", "my", "it",
    "or", "an", "as", "at", "best", "top", "list", "any", "new",
})
_MAX_API_BYTES = 2 * 1024 * 1024


def is_github_query(query: str) -> bool:
    """Return True when a user query asks about GitHub repositories or releases."""
    return bool(query and _GH_QUERY_CUE_RE.search(query))


def clean_github_search_query(query: str) -> str:
    """Strip conversational filler so GitHub Search hits relevant repos."""
    tokens = re.findall(r"[A-Za-z0-9._-]+", query or "")
    kept = [t for t in tokens if t.lower() not in _STOPWORDS and len(t) > 1]
    return " ".join(kept[:6]).strip()


async def search_github_repos(
    query: str,
    *,
    limit: int = 5,
    client: httpx.AsyncClient | None = None,
    timeout_s: float = 4.0,
) -> dict[str, Any]:
    """Search public GitHub repositories sorted by stars (read-only, bounded)."""
    cleaned = clean_github_search_query(query)
    if not cleaned:
        return {"query": "", "count": 0, "results": []}
    bounded = max(1, min(int(limit), 10))
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "ALIE-Edge/1.0",
    }
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token.strip()}"

    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=timeout_s, follow_redirects=False, trust_env=False)
    try:
        resp = await http.get(
            "https://api.github.com/search/repositories",
            params={"q": cleaned, "sort": "stars", "order": "desc", "per_page": str(bounded)},
            headers=headers,
        )
        if resp.status_code != 200:
            raise ValueError(f"GitHub search returned HTTP {resp.status_code}.")
        if len(resp.content) > _MAX_API_BYTES:
            raise ValueError("GitHub search response exceeded safety limit.")
        payload = resp.json()
        items = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(items, list):
            return {"query": cleaned, "count": 0, "results": []}
    finally:
        if owns_client:
            await http.aclose()

    results: list[dict[str, Any]] = []
    for row in items:
        if not isinstance(row, dict):
            continue
        full_name = row.get("full_name")
        html_url = row.get("html_url")
        if not isinstance(full_name, str) or not isinstance(html_url, str):
            continue
        desc = str(row.get("description") or "").strip()[:160]
        results.append(
            {
                "full_name": full_name,
                "url": html_url,
                "stars": int(row.get("stargazers_count") or 0),
                "language": row.get("language"),
                "description": desc,
            }
        )
    return {"query": cleaned, "count": len(results), "results": results}


_GH_REPO_REF_RE = re.compile(
    r"(?:https?://github\.com/|(?<![A-Za-z0-9_:/\\]))([A-Za-z0-9_.-]{1,100})/([A-Za-z0-9_.-]{1,100})(?:\.git)?(?![A-Za-z0-9_./\\])"
)
_GH_DEEP_CUE_RE = re.compile(r"\b(release|changelog|latest version|readme|install|what changed)\b", re.IGNORECASE)


def extract_github_repo_slug(query: str) -> tuple[str, str] | None:
    """Extract an explicit ``owner/repo`` slug when present in a query."""
    if not query:
        return None
    for match in _GH_REPO_REF_RE.finditer(query):
        owner, repo = match.group(1), match.group(2)
        if owner.lower() in ("http", "https", "www", "c", "d", "e", "usr", "etc", "var", "home", "users"):
            continue
        if repo.lower().endswith((".py", ".js", ".ts", ".md", ".json", ".yaml", ".yml", ".ps1", ".txt", ".gguf")):
            continue
        return owner, repo.removesuffix(".git")
    return None


def _gh_headers() -> dict[str, str]:
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "ALIE-Edge/1.0",
    }
    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token.strip()}"
    return headers


async def fetch_github_release_and_readme(
    owner: str,
    repo: str,
    *,
    client: httpx.AsyncClient | None = None,
    timeout_s: float = 4.0,
) -> dict[str, Any]:
    """Fetch latest GitHub release metadata and a compact README excerpt."""
    headers = _gh_headers()
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=timeout_s, follow_redirects=False, trust_env=False)
    out: dict[str, Any] = {"full_name": f"{owner}/{repo}", "url": f"https://github.com/{owner}/{repo}", "release": None, "readme_excerpt": ""}
    try:
        try:
            rel = await http.get(f"https://api.github.com/repos/{owner}/{repo}/releases/latest", headers=headers)
            if rel.status_code == 200 and len(rel.content) <= _MAX_API_BYTES:
                data = rel.json()
                if isinstance(data, dict):
                    out["release"] = {
                        "tag": data.get("tag_name"),
                        "name": data.get("name"),
                        "published_at": data.get("published_at"),
                        "url": data.get("html_url"),
                        "notes": str(data.get("body") or "").strip()[:500],
                    }
        except (httpx.HTTPError, ValueError):
            pass

        try:
            rm = await http.get(
                f"https://api.github.com/repos/{owner}/{repo}/readme",
                headers={**headers, "Accept": "application/vnd.github.raw+json"},
            )
            if rm.status_code == 200 and len(rm.content) <= _MAX_API_BYTES:
                text = rm.text.strip()
                out["readme_excerpt"] = re.sub(r"\s+", " ", text)[:600]
        except (httpx.HTTPError, ValueError):
            pass
    finally:
        if owns_client:
            await http.aclose()
    return out


def format_github_detail_evidence(detail: dict[str, Any]) -> str:
    """Format verified latest release + README excerpt as compact context."""
    parts: list[str] = []
    rel = detail.get("release")
    if isinstance(rel, dict) and rel.get("tag"):
        pub = str(rel.get("published_at") or "")[:10]
        parts.append(
            f"Verified GitHub latest release for {detail['full_name']}: {rel['tag']}"
            + (f" ({pub})" if pub else "")
            + (f" — {rel.get('url') or detail['url']}" if rel.get("url") or detail.get("url") else "")
            + (f"\nRelease notes excerpt: {rel['notes']}" if rel.get("notes") else "")
        )
    readme = detail.get("readme_excerpt")
    if readme:
        parts.append(f"Verified README excerpt for {detail['full_name']}:\n{readme}")
    return "\n\n".join(parts)


def wants_github_detail(query: str) -> bool:
    """Return True when a query mentions an explicit repo slug and release/README intent."""
    return bool(extract_github_repo_slug(query) and _GH_DEEP_CUE_RE.search(query or ""))


def format_github_search_evidence(search_result: dict[str, Any]) -> str:
    """Format verified GitHub Search API hits as compact, grounded context."""
    rows = search_result.get("results") or []
    if not rows:
        return ""
    lines = [
        f"Verified GitHub repository search results for '{search_result.get('query', '')}' (live API, not guesses):"
    ]
    for row in rows[:5]:
        lang = f", {row['language']}" if row.get("language") else ""
        desc = f" — {row['description']}" if row.get("description") else ""
        lines.append(f"- {row['full_name']} ({row['stars']} stars{lang}) {row['url']}{desc}")
    return "\n".join(lines)
