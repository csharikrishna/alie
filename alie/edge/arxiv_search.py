"""Safe, read-only arXiv research paper search helper.

Zero new dependencies: uses only stdlib ``xml.etree.ElementTree`` and ``httpx``.
"""
from __future__ import annotations

import re
from typing import Any
import xml.etree.ElementTree as ET

import httpx

_ARXIV_CUE_RE = re.compile(
    r"\b(arxiv|papers?|preprints?|research paper|benchmark paper|technical report)\b",
    re.IGNORECASE,
)
_STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "what", "how", "are", "of", "on", "in", "is",
    "to", "by", "me", "my", "it", "or", "an", "as", "at", "paper", "papers", "arxiv", "preprint",
    "preprints", "research", "find", "search", "latest", "recent", "about", "on", "new",
})
_ATOM_NS = {"atom": "http://www.w3.org/2005/Atom"}
_MAX_XML_BYTES = 1 * 1024 * 1024


def is_arxiv_query(query: str) -> bool:
    """Return True when a user asks for academic/ML papers or arXiv preprints."""
    return bool(query and _ARXIV_CUE_RE.search(query))


def clean_arxiv_query(query: str) -> str:
    """Strip conversational filler so arXiv search returns targeted papers."""
    tokens = re.findall(r"[A-Za-z0-9._-]+", query or "")
    kept = [t for t in tokens if t.lower() not in _STOPWORDS and len(t) > 1]
    return " ".join(kept[:6]).strip()


async def search_arxiv_papers(
    query: str,
    *,
    limit: int = 4,
    client: httpx.AsyncClient | None = None,
    timeout_s: float = 4.0,
) -> dict[str, Any]:
    """Search the public arXiv Atom API (read-only, bounded)."""
    cleaned = clean_arxiv_query(query)
    if not cleaned:
        return {"query": "", "count": 0, "results": []}
    bounded = max(1, min(int(limit), 8))
    owns = client is None
    http = client or httpx.AsyncClient(timeout=timeout_s, follow_redirects=False, trust_env=False)
    try:
        resp = await http.get(
            "https://export.arxiv.org/api/query",
            params={
                "search_query": f"all:{cleaned}",
                "start": "0",
                "max_results": str(bounded),
                "sortBy": "submittedDate",
                "sortOrder": "descending",
            },
            headers={"User-Agent": "ALIE-Edge/1.0"},
        )
        if resp.status_code != 200 or len(resp.content) > _MAX_XML_BYTES:
            return {"query": cleaned, "count": 0, "results": []}
        root = ET.fromstring(resp.text)
    except (httpx.HTTPError, ET.ParseError, ValueError):
        return {"query": cleaned, "count": 0, "results": []}
    finally:
        if owns:
            await http.aclose()

    results: list[dict[str, Any]] = []
    for entry in root.findall("atom:entry", _ATOM_NS):
        title = re.sub(r"\s+", " ", (entry.findtext("atom:title", "", _ATOM_NS) or "")).strip()
        summary = re.sub(r"\s+", " ", (entry.findtext("atom:summary", "", _ATOM_NS) or "")).strip()[:240]
        url = (entry.findtext("atom:id", "", _ATOM_NS) or "").strip()
        published = (entry.findtext("atom:published", "", _ATOM_NS) or "").strip()[:10]
        authors = [
            (a.findtext("atom:name", "", _ATOM_NS) or "").strip()
            for a in entry.findall("atom:author", _ATOM_NS)
        ]
        if title and url:
            results.append(
                {
                    "title": title,
                    "url": url,
                    "published": published,
                    "authors": [a for a in authors if a][:3],
                    "summary": summary,
                }
            )
    return {"query": cleaned, "count": len(results), "results": results}


def format_arxiv_evidence(search_result: dict[str, Any]) -> str:
    """Format verified arXiv hits as compact grounded context."""
    rows = search_result.get("results") or []
    if not rows:
        return ""
    lines = [f"Verified arXiv papers for '{search_result.get('query', '')}' (live API, not guesses):"]
    for row in rows[:4]:
        auth = ", ".join(row.get("authors") or [])
        meta = f"{row['published']}" + (f" · {auth}" if auth else "")
        lines.append(f"- {row['title']} ({meta}) — {row['url']}\n  {row['summary']}")
    return "\n".join(lines)
