"""Safe, read-only PyPI & npm package-registry lookup helper.

Zero new dependencies: uses only the Python standard library and ``httpx``.
"""
from __future__ import annotations

import re
from typing import Any

import httpx

_PKG_CUE_RE = re.compile(
    r"\b(pypi|pip|npm|npx|package|library|module|version of|latest [\w.-]+ version|current [\w.-]+ version)\b",
    re.IGNORECASE,
)
_PYPI_HINT_RE = re.compile(r"\b(pypi|pip|python|fastapi|pydantic|pytest|uvicorn|httpx|torch|transformers|ollama)\b", re.IGNORECASE)
_NPM_HINT_RE = re.compile(r"\b(npm|npx|node|typescript|react|vite|next|opencode|eslint)\b", re.IGNORECASE)
_PKG_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,80}$")
_STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "what", "how", "is", "are", "of", "on", "in",
    "to", "by", "me", "my", "it", "or", "an", "as", "at", "latest", "current", "newest", "new",
    "version", "release", "package", "library", "module", "pypi", "pip", "npm", "npx", "python",
    "node", "check", "find", "get", "tell", "about", "update", "install",
})
_MAX_API_BYTES = 1 * 1024 * 1024


def is_registry_query(query: str) -> bool:
    """Return True when a query asks for a package version or registry metadata."""
    return bool(query and _PKG_CUE_RE.search(query))


def extract_package_candidate(query: str) -> str | None:
    """Pick the most likely package name from a short version/registry question."""
    for token in re.findall(r"[A-Za-z0-9][A-Za-z0-9._-]{0,80}", query or ""):
        if token.lower() not in _STOPWORDS and len(token) >= 2 and _PKG_NAME_RE.fullmatch(token):
            return token.lower()
    return None


async def lookup_pypi(
    package: str,
    *,
    client: httpx.AsyncClient | None = None,
    timeout_s: float = 4.0,
) -> dict[str, Any] | None:
    """Fetch compact metadata for a PyPI package."""
    if not _PKG_NAME_RE.fullmatch(package):
        return None
    owns = client is None
    http = client or httpx.AsyncClient(timeout=timeout_s, follow_redirects=False, trust_env=False)
    try:
        resp = await http.get(
            f"https://pypi.org/pypi/{package}/json",
            headers={"Accept": "application/json", "User-Agent": "ALIE-Edge/1.0"},
        )
        if resp.status_code != 200 or len(resp.content) > _MAX_API_BYTES:
            return None
        info = (resp.json() or {}).get("info") or {}
        version = info.get("version")
        if not version:
            return None
        return {
            "registry": "pypi",
            "name": info.get("name") or package,
            "version": version,
            "summary": str(info.get("summary") or "").strip()[:180],
            "url": info.get("package_url") or f"https://pypi.org/project/{package}/",
        }
    except (httpx.HTTPError, ValueError):
        return None
    finally:
        if owns:
            await http.aclose()


async def lookup_npm(
    package: str,
    *,
    client: httpx.AsyncClient | None = None,
    timeout_s: float = 4.0,
) -> dict[str, Any] | None:
    """Fetch compact metadata for the ``latest`` dist-tag on npm."""
    if not _PKG_NAME_RE.fullmatch(package):
        return None
    owns = client is None
    http = client or httpx.AsyncClient(timeout=timeout_s, follow_redirects=False, trust_env=False)
    try:
        resp = await http.get(
            f"https://registry.npmjs.org/{package}/latest",
            headers={"Accept": "application/json", "User-Agent": "ALIE-Edge/1.0"},
        )
        if resp.status_code != 200 or len(resp.content) > _MAX_API_BYTES:
            return None
        data = resp.json() or {}
        version = data.get("version")
        if not version:
            return None
        return {
            "registry": "npm",
            "name": data.get("name") or package,
            "version": version,
            "summary": str(data.get("description") or "").strip()[:180],
            "url": f"https://www.npmjs.com/package/{package}",
        }
    except (httpx.HTTPError, ValueError):
        return None
    finally:
        if owns:
            await http.aclose()


async def lookup_package_from_query(
    query: str,
    *,
    client: httpx.AsyncClient | None = None,
    timeout_s: float = 4.0,
) -> dict[str, Any] | None:
    """Lookup the best matching package across PyPI/npm based on query cues."""
    pkg = extract_package_candidate(query)
    if not pkg:
        return None
    if _NPM_HINT_RE.search(query) and not _PYPI_HINT_RE.search(query):
        return await lookup_npm(pkg, client=client, timeout_s=timeout_s)
    res = await lookup_pypi(pkg, client=client, timeout_s=timeout_s)
    if res is not None:
        return res
    return await lookup_npm(pkg, client=client, timeout_s=timeout_s)


def format_registry_evidence(info: dict[str, Any] | None) -> str:
    """Format verified PyPI/npm metadata as compact grounded context."""
    if not info:
        return ""
    summary = f" — {info['summary']}" if info.get("summary") else ""
    return (
        f"Verified {info['registry'].upper()} registry metadata (live API, not a guess):\n"
        f"- {info['name']} latest version: {info['version']} ({info['url']}){summary}"
    )
