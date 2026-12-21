"""Safe Hugging Face GGUF discovery and Ollama model-slot helpers.

Zero new dependencies: uses only the Python standard library and ``httpx``.
Never downloads weights unless explicitly requested via ``pull_ollama_model``.
"""
from __future__ import annotations

from collections.abc import AsyncIterator
from dataclasses import dataclass
import json
import re
from typing import Any
from urllib.parse import urlparse

import httpx

_ALLOWED_HOSTS = frozenset({"huggingface.co", "www.huggingface.co", "hf.co"})
_SEGMENT_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,127}$")
_QUANT_RE = re.compile(
    r"(?:^|[-_.])(IQ[1-4]_(?:XXS|XS|S|M|NL)|Q[2-8]_(?:K(?:_[SML])?|0|1)|BF16|F16|F32)(?:[-_.]|\.gguf$|$)",
    re.IGNORECASE,
)
_MIB = 1024 * 1024
_GIB = 1024 * 1024 * 1024
_MAX_API_BYTES = 2 * _MIB
_VRAM_RESERVE_MIB = 1024
_KV_OVERHEAD_MIB = 512


@dataclass(frozen=True)
class HfModelRef:
    """Validated reference to a public Hugging Face model repository."""

    org: str
    repo: str
    quant: str | None = None
    filename: str | None = None
    revision: str = "main"

    @property
    def repo_id(self) -> str:
        return f"{self.org}/{self.repo}"

    @property
    def canonical_url(self) -> str:
        return f"https://huggingface.co/{self.org}/{self.repo}"

    def ollama_tag(self, quant: str | None = None) -> str:
        chosen = (quant or self.quant or "").strip()
        if chosen:
            if not _SEGMENT_RE.fullmatch(chosen):
                raise ValueError(f"Invalid quantization tag: {chosen!r}")
            return f"hf.co/{self.org}/{self.repo}:{chosen}"
        return f"hf.co/{self.org}/{self.repo}"


def _check_segment(value: str, label: str) -> str:
    cleaned = value.strip()
    if not cleaned or ".." in cleaned or not _SEGMENT_RE.fullmatch(cleaned):
        raise ValueError(f"Invalid Hugging Face {label}: {value!r}")
    return cleaned


def extract_quant(filename: str) -> str | None:
    """Infer a GGUF quantization label (e.g. ``Q4_K_M``) from a filename."""
    match = _QUANT_RE.search(filename)
    return match.group(1).upper() if match else None


def parse_hf_ref(raw: str) -> HfModelRef:
    """Parse and strictly validate a Hugging Face URL or ``hf.co/<org>/<repo>[:quant]`` ref."""
    text = (raw or "").strip()
    if not text or len(text) > 512:
        raise ValueError("Provide a valid Hugging Face model URL or hf.co/<org>/<repo> reference.")

    if text.lower().startswith("hf.co/"):
        body = text[6:].split("?", 1)[0].split("#", 1)[0].strip("/")
        quant: str | None = None
        if ":" in body:
            body, quant_raw = body.rsplit(":", 1)
            quant = _check_segment(quant_raw, "quantization")
        parts = body.split("/")
        if len(parts) != 2:
            raise ValueError("hf.co reference must have the form hf.co/<org>/<repo>[:quant].")
        return HfModelRef(
            org=_check_segment(parts[0], "organization"),
            repo=_check_segment(parts[1], "repository"),
            quant=quant,
        )

    parsed = urlparse(text)
    if parsed.scheme != "https":
        raise ValueError("Only https://huggingface.co/... URLs or hf.co/<org>/<repo> references are allowed.")
    if parsed.username or parsed.password or parsed.port is not None:
        raise ValueError("Credentials and custom ports are not allowed in Hugging Face URLs.")
    host = (parsed.hostname or "").lower()
    if host not in _ALLOWED_HOSTS:
        raise ValueError("Only huggingface.co or hf.co URLs are allowed.")

    parts = [p for p in parsed.path.split("/") if p]
    if len(parts) < 2:
        raise ValueError("Hugging Face URL must include <org>/<repo>.")

    org = _check_segment(parts[0], "organization")
    repo = _check_segment(parts[1], "repository")
    revision = "main"
    filename: str | None = None
    quant = None

    if len(parts) >= 4 and parts[2] in ("blob", "resolve", "tree"):
        revision = _check_segment(parts[3], "revision")
        if len(parts) >= 5:
            tail = parts[-1]
            if tail.lower().endswith(".gguf"):
                filename = _check_segment(tail, "filename")
                quant = extract_quant(filename)
    elif len(parts) == 3 and parts[2].lower().endswith(".gguf"):
        filename = _check_segment(parts[2], "filename")
        quant = extract_quant(filename)

    return HfModelRef(org=org, repo=repo, quant=quant, filename=filename, revision=revision)


def classify_vram_fit(
    size_bytes: int,
    total_vram_mib: float | None,
    *,
    reserve_mib: int = _VRAM_RESERVE_MIB,
    kv_overhead_mib: int = _KV_OVERHEAD_MIB,
) -> str:
    """Estimate whether a GGUF file fits in local VRAM with safety margin."""
    if size_bytes <= 0:
        return "unknown"
    if total_vram_mib is None or total_vram_mib <= 0:
        return "unknown"
    needed_mib = (size_bytes / _MIB) + kv_overhead_mib
    usable_mib = max(0.0, total_vram_mib - reserve_mib)
    if needed_mib <= usable_mib * 0.90:
        return "fits_gpu"
    if needed_mib <= total_vram_mib - 512:
        return "tight"
    if size_bytes / _MIB <= total_vram_mib * 1.6:
        return "cpu_spill"
    return "too_large"


def _parse_tree_entries(entries: list[dict[str, Any]], ref: HfModelRef, total_vram_mib: float | None) -> list[dict[str, Any]]:
    variants: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict) or entry.get("type") != "file":
            continue
        path = str(entry.get("path") or "")
        if not path.lower().endswith(".gguf") or "mmproj" in path.lower():
            continue
        if "/" in path:
            continue
        size = int(entry.get("size") or (entry.get("lfs") or {}).get("size") or 0)
        quant = extract_quant(path)
        fit = classify_vram_fit(size, total_vram_mib)
        variants.append(
            {
                "filename": path,
                "quant": quant,
                "ollama_tag": ref.ollama_tag(quant) if quant else ref.ollama_tag(),
                "size_bytes": size,
                "size_gib": round(size / _GIB, 2) if size > 0 else None,
                "vram_fit": fit,
            }
        )
    variants.sort(key=lambda item: (item["size_bytes"] <= 0, item["size_bytes"] or 0, item["filename"]))
    return variants


def _pick_recommended(variants: list[dict[str, Any]]) -> dict[str, Any] | None:
    if not variants:
        return None
    for preferred in ("Q4_K_M", "Q4_K_S", "Q4_0", "Q5_K_M"):
        for item in variants:
            if item["quant"] == preferred and item["vram_fit"] in ("fits_gpu", "tight"):
                return item
    for fit in ("fits_gpu", "tight", "cpu_spill"):
        for item in variants:
            if item["vram_fit"] == fit:
                return item
    return variants[0]


async def inspect_hf_ggufs(
    raw: str,
    *,
    total_vram_mib: float | None = None,
    client: httpx.AsyncClient | None = None,
    timeout_s: float = 15.0,
) -> dict[str, Any]:
    """Fetch public GGUF file listing from Hugging Face without downloading weights."""
    ref = parse_hf_ref(raw)
    api_url = f"https://huggingface.co/api/models/{ref.org}/{ref.repo}/tree/{ref.revision}"
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=timeout_s, follow_redirects=False, trust_env=False)
    try:
        resp = await http.get(api_url, headers={"Accept": "application/json", "User-Agent": "ALIE-Edge/1.0"})
        if resp.status_code != 200:
            raise ValueError(f"Hugging Face API returned HTTP {resp.status_code} for {ref.repo_id}.")
        if len(resp.content) > _MAX_API_BYTES:
            raise ValueError("Hugging Face API response exceeded safety limit.")
        payload = resp.json()
        if not isinstance(payload, list):
            raise ValueError("Unexpected Hugging Face API response format.")
    finally:
        if owns_client:
            await http.aclose()

    variants = _parse_tree_entries(payload, ref, total_vram_mib)
    if ref.filename:
        exact = [v for v in variants if v["filename"] == ref.filename]
        if exact:
            variants = exact
    return {
        "repo_id": ref.repo_id,
        "url": ref.canonical_url,
        "revision": ref.revision,
        "requested_quant": ref.quant,
        "total_vram_mib": round(total_vram_mib, 1) if total_vram_mib is not None else None,
        "count": len(variants),
        "recommended": _pick_recommended(variants),
        "variants": variants,
    }


_HF_QUERY_CUE_RE = re.compile(r"\b(hf|hugging\s*face|gguf|quant(?:ized|ization|s)?)\b", re.IGNORECASE)
_FOLLOWUP_REF_RE = re.compile(r"\b(that|this|those|these)\s+(?:model|repo|version|one|release)\b|\bof\s+it\b", re.IGNORECASE)
_STOPWORDS = frozenset({
    "the", "and", "for", "with", "that", "this", "what", "how", "many", "have", "does", "from",
    "are", "you", "can", "about", "there", "model", "models", "version", "versions", "new",
    "hf", "huggingface", "hugging", "face", "gguf", "quant", "quants", "check", "find", "search",
    "do", "we", "of", "on", "in", "is", "to", "by", "me", "my", "it", "or", "an", "as", "at",
})


def is_hf_query(query: str) -> bool:
    """Return True when a user query asks about Hugging Face repos, GGUFs, or quants."""
    return bool(query and _HF_QUERY_CUE_RE.search(query))


def clean_hf_search_query(query: str) -> str:
    """Strip conversational filler so the HF Hub search API hits real repos."""
    tokens = re.findall(r"[A-Za-z0-9._-]+", query or "")
    kept = [t for t in tokens if t.lower() not in _STOPWORDS and len(t) > 1]
    return " ".join(kept[:6]).strip()


def resolve_followup_query(query: str, messages: list[dict[str, Any]] | None) -> str:
    """Enrich anaphoric follow-ups like 'that model' using the prior turn topic."""
    if not query or not messages or not _FOLLOWUP_REF_RE.search(query):
        return query
    # Walk backwards looking for the most recent user message before the current one.
    user_texts: list[str] = []
    for msg in messages:
        if isinstance(msg, dict) and msg.get("role") == "user":
            content = msg.get("content")
            if isinstance(content, str) and content.strip():
                user_texts.append(content.strip())
    if len(user_texts) < 2:
        return query
    prev = user_texts[-2]
    prev_tokens = [t for t in re.findall(r"[A-Za-z0-9._-]+", prev) if t.lower() not in _STOPWORDS and len(t) > 1]
    if not prev_tokens:
        return query
    prefix = " ".join(prev_tokens[:4])
    if prefix.lower() in query.lower():
        return query
    return f"{prefix} {query}".strip()


async def search_hf_models(
    query: str,
    *,
    limit: int = 6,
    client: httpx.AsyncClient | None = None,
    timeout_s: float = 5.0,
) -> dict[str, Any]:
    """Search the public Hugging Face Hub models API (read-only, bounded)."""
    cleaned = clean_hf_search_query(query)
    if not cleaned:
        return {"query": "", "count": 0, "results": []}
    bounded = max(1, min(int(limit), 12))
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=timeout_s, follow_redirects=False, trust_env=False)
    try:
        resp = await http.get(
            "https://huggingface.co/api/models",
            params={"search": cleaned, "sort": "downloads", "direction": "-1", "limit": str(bounded)},
            headers={"Accept": "application/json", "User-Agent": "ALIE-Edge/1.0"},
        )
        if resp.status_code != 200:
            raise ValueError(f"Hugging Face search returned HTTP {resp.status_code}.")
        if len(resp.content) > _MAX_API_BYTES:
            raise ValueError("Hugging Face search response exceeded safety limit.")
        rows = resp.json()
        if not isinstance(rows, list):
            return {"query": cleaned, "count": 0, "results": []}
    finally:
        if owns_client:
            await http.aclose()

    results: list[dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        repo_id = row.get("id") or row.get("modelId")
        if not isinstance(repo_id, str) or "/" not in repo_id:
            continue
        results.append(
            {
                "id": repo_id,
                "url": f"https://huggingface.co/{repo_id}",
                "downloads": int(row.get("downloads") or 0),
                "likes": int(row.get("likes") or 0),
                "pipeline_tag": row.get("pipeline_tag"),
                "library_name": row.get("library_name"),
            }
        )
    return {"query": cleaned, "count": len(results), "results": results}


def format_hf_search_evidence(search_result: dict[str, Any]) -> str:
    """Format verified HF Hub search hits as compact, grounded context."""
    rows = search_result.get("results") or []
    if not rows:
        return ""
    lines = [
        f"Verified Hugging Face Hub search results for '{search_result.get('query', '')}' (live API, not guesses):"
    ]
    for row in rows[:6]:
        lib = f", {row['library_name']}" if row.get("library_name") else ""
        lines.append(
            f"- {row['id']} ({row['downloads']} downloads, {row['likes']} likes{lib}) — {row['url']}"
        )
    return "\n".join(lines)


def detect_total_vram_mib() -> float | None:
    """Best-effort total VRAM probe using NVML if available; never loads a model."""
    try:
        import pynvml  # type: ignore[import-untyped]

        pynvml.nvmlInit()
        try:
            handle = pynvml.nvmlDeviceGetHandleByIndex(0)
            mem = pynvml.nvmlDeviceGetMemoryInfo(handle)
            return float(mem.total) / _MIB
        finally:
            pynvml.nvmlShutdown()
    except Exception:
        return None


async def list_local_ollama_models(
    upstream_root_url: str,
    *,
    client: httpx.AsyncClient | None = None,
    timeout_s: float = 5.0,
) -> dict[str, Any]:
    """Passively list installed Ollama models (``/api/tags``) and loaded slot (``/api/ps``)."""
    root = upstream_root_url.rstrip("/")
    owns_client = client is None
    http = client or httpx.AsyncClient(timeout=timeout_s, follow_redirects=False, trust_env=False)
    try:
        tags_resp = await http.get(f"{root}/api/tags")
        tags_resp.raise_for_status()
        tags_data = tags_resp.json().get("models") or []

        loaded: list[dict[str, Any]] = []
        try:
            ps_resp = await http.get(f"{root}/api/ps")
            if ps_resp.status_code == 200:
                for row in ps_resp.json().get("models") or []:
                    if not isinstance(row, dict):
                        continue
                    size = int(row.get("size") or 0)
                    vram = int(row.get("size_vram") or 0)
                    loaded.append(
                        {
                            "name": row.get("name") or row.get("model"),
                            "context_length": row.get("context_length"),
                            "size_gib": round(size / _GIB, 2) if size > 0 else None,
                            "vram_gib": round(vram / _GIB, 2) if vram > 0 else None,
                            "vram_fraction": round(vram / size, 4) if size > 0 else None,
                        }
                    )
        except (httpx.HTTPError, ValueError):
            loaded = []

        installed: list[dict[str, Any]] = []
        for row in tags_data:
            if not isinstance(row, dict):
                continue
            size = int(row.get("size") or 0)
            installed.append(
                {
                    "name": row.get("name") or row.get("model"),
                    "size_bytes": size,
                    "size_gib": round(size / _GIB, 2) if size > 0 else None,
                    "modified_at": row.get("modified_at"),
                }
            )
        return {"installed": installed, "loaded": loaded}
    finally:
        if owns_client:
            await http.aclose()


async def stream_ollama_pull(
    upstream_root_url: str,
    model_tag: str,
    *,
    client: httpx.AsyncClient | None = None,
    timeout_s: float = 1800.0,
) -> AsyncIterator[dict[str, Any]]:
    """Stream progress events from loopback Ollama ``POST /api/pull``."""
    root = upstream_root_url.rstrip("/")
    owns_client = client is None
    http = client or httpx.AsyncClient(
        timeout=httpx.Timeout(timeout_s, connect=10.0),
        follow_redirects=False,
        trust_env=False,
    )
    try:
        async with http.stream("POST", f"{root}/api/pull", json={"model": model_tag, "stream": True}) as resp:
            if resp.status_code != 200:
                body = (await resp.aread()).decode("utf-8", errors="replace")[:300]
                raise ValueError(f"Ollama pull rejected (HTTP {resp.status_code}): {body}")
            async for line in resp.aiter_lines():
                if not line.strip():
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(event, dict):
                    continue
                if "error" in event:
                    yield {"status": "error", "error": str(event["error"])[:300]}
                    return
                total = event.get("total")
                completed = event.get("completed")
                pct = None
                if isinstance(total, int) and total > 0 and isinstance(completed, int):
                    pct = round(min(100.0, (completed / total) * 100.0), 1)
                out: dict[str, Any] = {"status": str(event.get("status") or "working"), "model": model_tag}
                if isinstance(total, int):
                    out["total"] = total
                if isinstance(completed, int):
                    out["completed"] = completed
                if pct is not None:
                    out["percent"] = pct
                yield out
    finally:
        if owns_client:
            await http.aclose()
