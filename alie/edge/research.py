"""Bounded parallel public web retrieval for ALIE, no model or browser required.

SearXNG (optional, operator-owned literal loopback JSON API) provides general
search. Fixed public APIs provide fallback discovery. Fetch only selected
public HTTPS pages using the existing DNS-pinned transport.
"""
from __future__ import annotations

from collections import Counter
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor, wait
import html
from html.parser import HTMLParser
import json
import math
import re
import threading
import time
from typing import Any, Callable
from urllib.parse import urlencode, urlsplit, unquote
import xml.etree.ElementTree as ET

import httpx

from ..common import ContractError
from ..knowledge_web import PinnedHTTPS, media_type, public_addresses, public_url, read_response, reject_url_credentials

MAX_WIRE = 512 * 1024


class PublicSourceUnavailable(ContractError):
    def __init__(self, status: int):
        self.status = status
        super().__init__("public source unavailable (no redirects)")
_MAX_JOBS = 6
_POOL = ThreadPoolExecutor(max_workers=_MAX_JOBS, thread_name_prefix="alie-research")
_SLOTS = threading.BoundedSemaphore(_MAX_JOBS)
_WORDS = re.compile(r"[\w.+#-]{2,}", re.UNICODE)
_STOP = frozenset("the a an and or of for to in on is are was were how what when where latest current please find search web online".split())


def validate_searxng_url(url: str) -> str:
    """Accept only an operator-owned literal loopback endpoint, no redirects."""
    try:
        p = urlsplit(url)
        if (p.scheme != "http" or p.hostname not in ("127.0.0.1", "::1") or p.port is None
                or p.username is not None or p.password is not None or p.query or p.fragment
                or p.path not in ("", "/", "/search", "/search/")):
            raise ValueError()
        return f"http://{p.netloc}/search"
    except (ValueError, TypeError) as exc:
        raise ValueError("searxng_url must be an explicit HTTP loopback IP and port, optionally /search") from exc


def _terms(text: str) -> set[str]:
    return set(_WORDS.findall(text.lower())) - _STOP


def _get_public(url: str, deadline: float) -> tuple[str, bytes]:
    normalized, host, target = public_url(url)
    reject_url_credentials(normalized)
    if time.monotonic() >= deadline:
        raise TimeoutError("research deadline")
    addresses = public_addresses(host)
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("research deadline")
    conn = PinnedHTTPS(host, addresses, remaining)
    try:
        conn.request("GET", target, headers={"User-Agent": "ALIE-Research/0.4",
                     "Accept-Encoding": "identity", "Connection": "close"})
        res = conn.getresponse()
        if res.status != 200:
            raise PublicSourceUnavailable(res.status)
        return media_type(res), read_response(res, deadline, maximum=MAX_WIRE)
    finally:
        conn.close()


def _local_json(url: str, query: str, deadline: float) -> dict:
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("research deadline")
    with httpx.Client(timeout=remaining, trust_env=False, follow_redirects=False) as client:
        with client.stream("GET", url, params={"q": query, "format": "json"},
                           headers={"Accept-Encoding": "identity"}) as res:
            res.raise_for_status()
            if res.headers.get("content-encoding", "identity").lower() != "identity":
                raise ContractError("compressed SearXNG response rejected")
            data = bytearray()
            for piece in res.iter_raw():
                if len(data) + len(piece) > MAX_WIRE or time.monotonic() >= deadline:
                    raise ContractError("SearXNG response budget exceeded")
                data.extend(piece)
    obj = json.loads(data)
    if not isinstance(obj, dict):
        raise ContractError("invalid SearXNG response")
    return obj


def _clean_text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    # Remove tags without evaluating HTML.
    return " ".join(html.unescape(re.sub(r"<[^>]*>", " ", value)).split())[:limit]


def _row(provider: str, title: Any, url: Any, snippet: Any) -> dict | None:
    if not isinstance(url, str):
        return None
    try:
        url = public_url(url)[0]
        reject_url_credentials(url)
    except ContractError:
        return None
    text = _clean_text(snippet, 700)
    if not text:
        return None
    return {"provider": provider, "title": _clean_text(title, 120), "url": url,
            "snippet": text, "evidence_kind": "snippet"}


def _collect(provider: str, query: str, deadline: float, searxng_url: str | None) -> list[dict]:
    rows = []
    if provider == "parallel":
        from .parallel_mcp import search
        for item in search(query, deadline)[:12]:
            value = _row(provider, item.get("title"), item.get("url"), item.get("snippet"))
            if value:
                value["evidence_kind"] = "provider_excerpt"
                rows.append(value)
    elif provider == "searxng":
        data = _local_json(searxng_url, query, deadline)  # type: ignore[arg-type]
        items = data.get("results")
        if isinstance(items, list):
            for item in items[:12]:
                if isinstance(item, dict):
                    rows.append(_row(provider, item.get("title"), item.get("url"), item.get("content")))
    elif provider == "wikipedia":
        url = "https://en.wikipedia.org/w/api.php?" + urlencode({
            "action": "query", "list": "search", "srsearch": query, "srlimit": 6, "format": "json"})
        _, data = _get_public(url, deadline)
        obj = json.loads(data)
        for item in obj.get("query", {}).get("search", [])[:6]:
            title = item.get("title", "")
            from urllib.parse import quote
            rows.append(_row(provider, title, "https://en.wikipedia.org/wiki/" + quote(title.replace(" ", "_")), item.get("snippet")))
    elif provider == "instant_answer":
        url = "https://api.duckduckgo.com/?" + urlencode({"q": query, "format": "json", "no_html": 1, "skip_disambig": 1})
        _, data = _get_public(url, deadline)
        obj = json.loads(data)
        rows.append(_row(provider, obj.get("Heading"), obj.get("AbstractURL"), obj.get("AbstractText")))
        for topic in (obj.get("RelatedTopics") or [])[:8]:
            if isinstance(topic, dict):
                rows.append(_row(provider, topic.get("Text", "")[:80], topic.get("FirstURL"), topic.get("Text")))
    elif provider == "news":
        url = "https://news.google.com/rss/search?" + urlencode({"q": query, "hl": "en", "gl": "US", "ceid": "US:en"})
        _, data = _get_public(url, deadline)
        if b"<!DOCTYPE" in data.upper() or b"<!ENTITY" in data.upper():
            raise ContractError("XML declarations not allowed")
        root = ET.fromstring(data)
        for item in root.findall("./channel/item")[:8]:
            title, published = item.findtext("title") or "", item.findtext("pubDate") or ""
            rows.append(_row(provider, title, item.findtext("link"), f"{published}: {title}"))
    return [row for row in rows if row is not None]


class _Paragraphs(HTMLParser):
    """Small text-only fallback; never loads scripts, links or subresources."""
    _SKIP = {"script", "style", "nav", "footer", "header", "aside", "noscript", "svg", "template"}
    _BLOCK = {"p", "li", "pre", "blockquote", "h1", "h2", "h3", "article", "section", "div", "br"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.skip: list[str] = []
        self.parts: list[str] = []
        self.blocks: list[str] = []

    def _flush(self) -> None:
        text = " ".join(" ".join(self.parts).split())
        self.parts.clear()
        if len(text) >= 50 and len(self.blocks) < 256:
            self.blocks.append(text[:2000])

    def handle_starttag(self, tag: str, attrs: list) -> None:
        if tag in self._SKIP:
            self.skip.append(tag)
        elif not self.skip and tag in self._BLOCK:
            self._flush()

    def handle_endtag(self, tag: str) -> None:
        if self.skip:
            if tag == self.skip[-1]:
                self.skip.pop()
        elif tag in self._BLOCK:
            self._flush()

    def handle_data(self, data: str) -> None:
        if not self.skip and len(self.blocks) < 256:
            self.parts.append(data[:2000])


def _select_passage(text_blocks: list[str], query: str, limit: int = 800) -> str:
    terms = _terms(query)
    ranked = []
    for i, block in enumerate(text_blocks[:256]):
        words = _terms(block)
        overlap = len(words & terms)
        if overlap:
            ranked.append((overlap / math.sqrt(max(1, len(words))), -i, block))
    if not ranked:
        return ""
    # Keep whole useful passages up to a modest cap; never add unrelated
    # boilerplate simply because space is available.
    ranked.sort(reverse=True)
    out = []
    used = 0
    for _, _, block in ranked[:3]:
        remaining = limit - used
        if remaining < 50:
            break
        block = block[:remaining]
        if block not in out:
            out.append(block)
            used += len(block) + 1
    return " ".join(out)


def _enrich(row: dict, query: str, deadline: float) -> dict:
    url = urlsplit(row["url"])
    if row.get("provider") == "wikipedia" and url.hostname == "en.wikipedia.org" and url.path.startswith("/wiki/"):
        # Plain-text extracts avoid downloading page HTML, ads and navigation.
        api = "https://en.wikipedia.org/w/api.php?" + urlencode({
            "action": "query", "prop": "extracts", "explaintext": 1, "exchars": 4000,
            "titles": unquote(url.path[len("/wiki/"):]), "format": "json", "formatversion": 2,
        })
        media, data = _get_public(api, deadline)
        if media != "application/json":
            return row
        pages = json.loads(data).get("query", {}).get("pages", [])
        extracts = [p.get("extract", "") for p in pages if isinstance(p, dict) and isinstance(p.get("extract"), str)]
        blocks = [" ".join(part.split())[:2000] for extract in extracts[:1] for part in extract.split("\n")[:256]]
        passage = _select_passage(blocks, query)
        return {**row, "snippet": passage, "evidence_kind": "page_excerpt"} if passage else row
    media, data = _get_public(row["url"], deadline)
    if media not in ("text/html", "application/xhtml+xml", "text/plain"):
        return row
    decoded = data.decode("utf-8", errors="replace")
    if media == "text/plain":
        blocks = [" ".join(p.split())[:2000] for p in re.split(r"\n\s*\n", decoded)[:256]]
    else:
        parser = _Paragraphs()
        parser.feed(decoded)
        parser.close()
        parser._flush()
        blocks = parser.blocks
    passage = _select_passage(blocks, query)
    if not passage:
        return row
    return {**row, "snippet": passage, "evidence_kind": "page_excerpt"}


def _submit(fn: Callable, *args: Any) -> Future | None:
    if not _SLOTS.acquire(blocking=False):
        return None
    try:
        future = _POOL.submit(fn, *args)
    except BaseException:
        _SLOTS.release()
        raise
    future.add_done_callback(lambda _: _SLOTS.release())
    return future


class ParallelResearch:
    """One shared deadline; independent providers, bounded jobs and lexical rank."""

    def __init__(self, *, searxng_url: str | None = None, deadline_s: float = 4.0,
                 max_sources: int = 5, page_fetch: bool = True, parallel_search: bool = False,
                 early_exit: bool = False,
                 collect: Callable = _collect, enrich: Callable = _enrich) -> None:
        self.searxng_url = validate_searxng_url(searxng_url) if searxng_url else None
        self.deadline_s = deadline_s
        self.max_sources = max_sources
        self.page_fetch = page_fetch
        self.parallel_search = parallel_search
        self.early_exit = early_exit
        self._collect = collect
        self._enrich = enrich
        self._lock = threading.Lock()
        self._counts: Counter[str] = Counter()
        self._last_ms = 0.0
        self._open_until: dict[str, float] = {}
        self._fails: Counter[str] = Counter()

    def _record(self, name: str, outcome: str) -> None:
        with self._lock:
            self._counts[f"{name}:{outcome}"] += 1
            if outcome in ("error", "timeout"):
                self._fails[name] += 1
                if self._fails[name] >= 3:
                    self._open_until[name] = time.monotonic() + 30
            elif outcome in ("ok", "empty"):
                self._fails[name] = 0
                self._open_until.pop(name, None)

    def _available(self, name: str) -> bool:
        with self._lock:
            return time.monotonic() >= self._open_until.get(name, 0)

    def _gather(self, tasks: dict[Future, str], deadline: float, *, stop_after: int | None = None, sufficient: Callable | None = None, emit: Callable | None = None) -> list:
        result = []
        pending = set(tasks)
        settle_until: float | None = None
        while pending:
            remaining = min(deadline, settle_until or deadline) - time.monotonic()
            if remaining <= 0:
                break
            done, pending = wait(pending, timeout=remaining, return_when=FIRST_COMPLETED)
            for future in done:
                name = tasks[future]
                try:
                    data = future.result()
                    if isinstance(data, list):
                        result.extend(data)
                    elif isinstance(data, dict):
                        result.append(data)
                    self._record(name, "ok" if data else "empty")
                    if emit:
                        emit({"phase": "provider", "provider": name, "status": "ok" if data else "empty",
                              "count": len(data) if isinstance(data, list) else int(bool(data))})
                except PublicSourceUnavailable as exc:
                    self._record(name, "error")
                    status = "redirect_blocked" if 300 <= exc.status < 400 else f"http_{exc.status}"
                    self._record(name, status)
                    if emit:
                        emit({"phase": "provider", "provider": name, "status": status})
                except Exception:
                    self._record(name, "error")
                    if emit:
                        emit({"phase": "provider", "provider": name, "status": "error"})
            if settle_until is None and ((stop_after and len(result) >= stop_after) or
                    (sufficient and sufficient(result, {tasks[f] for f in pending}))):
                settle_until = time.monotonic() + 0.12
        for future in pending:
            future.cancel()
            outcome = "cutoff" if settle_until is not None and settle_until < deadline else "timeout"
            self._record(tasks[future], outcome)
            if emit:
                emit({"phase": "provider", "provider": tasks[future], "status": outcome})
        return result

    def __call__(self, query: str) -> list[dict]:
        return self.research_with_progress(query, None)

    def research_with_progress(self, query: str, emit: Callable | None) -> list[dict]:
        started = time.monotonic()
        deadline = started + self.deadline_s
        discovery_deadline = started + self.deadline_s * (0.65 if self.page_fetch else 1.0)
        providers = ["wikipedia", "instant_answer", "news"]
        if self.searxng_url:
            providers.insert(0, "searxng")
        if self.parallel_search:
            providers.insert(0, "parallel")
        if emit:
            emit({"phase": "discovery", "providers": providers})
        tasks = {}
        for name in providers:
            if not self._available(name):
                self._record(name, "breaker")
                if emit:
                    emit({"phase": "provider", "provider": name, "status": "breaker"})
                continue
            task = _submit(self._collect, name, query, discovery_deadline, self.searxng_url)
            if task is not None:
                tasks[task] = name
            else:
                self._record(name, "busy")
        # Wait for the explicitly configured broad search within the same
        # shared deadline, instead of cutting it off on early news results.
        cutoff = None if self.parallel_search or self.searxng_url else self.max_sources
        terms = _terms(query)
        def sufficient(rows: list, pending: set[str]) -> bool:
            if pending & {"parallel", "searxng"}:
                return False
            # Count distinct text as well as URLs: syndicated duplicates must
            # not trigger early cutoff before the final evidence deduplicator.
            relevant, snippets = set(), set()
            for row in rows:
                snippet = " ".join(row.get("snippet", "").split()).casefold()
                url = row.get("url")
                if (url and snippet and snippet not in snippets and
                        terms & _terms(row.get("title", "") + " " + snippet)):
                    snippets.add(snippet)
                    relevant.add(url)
            hosts = {urlsplit(url).hostname for url in relevant}
            return len(relevant) >= self.max_sources and len(hosts - {None}) >= 2
        rows = self._gather(tasks, discovery_deadline, stop_after=None if self.early_exit else cutoff,
                            sufficient=sufficient if self.early_exit else None, emit=emit)
        def rank(row: dict) -> float:
            # Favor actual query overlap and general search, not arrival order.
            title_terms = _terms(row.get("title", ""))
            text_terms = _terms(row.get("snippet", ""))
            return 2 * len(terms & title_terms) + len(terms & text_terms) + (0.5 if row.get("provider") in ("searxng", "parallel") else 0)
        rows.sort(key=lambda row: (-rank(row), row.get("url", "")))
        selected = []
        seen = set()
        for row in rows:
            url = row.get("url")
            if url and url not in seen:
                seen.add(url)
                selected.append(row)
            if len(selected) >= self.max_sources:
                break
        if emit:
            emit({"phase": "ranked", "count": len(selected)})
        if self.page_fetch and time.monotonic() < deadline:
            # News RSS URLs commonly redirect; preserve headline snippets and
            # do not follow redirects. Fetch at most two other selected pages.
            candidates = [row for row in selected if row.get("provider") != "news" and row.get("evidence_kind") != "provider_excerpt"][:2]
            if emit and candidates:
                emit({"phase": "extracting", "count": len(candidates)})
            jobs = {}
            for row in candidates:
                task = _submit(self._enrich, row, query, deadline)
                if task is not None:
                    jobs[task] = "page_fetch"
            enriched = {row["url"]: row for row in self._gather(jobs, deadline, emit=emit)}
            selected = [enriched.get(row["url"], row) for row in selected]
        with self._lock:
            self._counts["research_calls"] += 1
            self._counts["sources_returned"] += len(selected)
            self._counts["page_excerpts"] += sum(row.get("evidence_kind") == "page_excerpt" for row in selected)
            self._last_ms = round((time.monotonic() - started) * 1000, 2)
        return selected

    def stats(self) -> dict[str, Any]:
        with self._lock:
            return {"providers": dict(self._counts), "last_research_ms": self._last_ms,
                    "searxng_configured": bool(self.searxng_url), "parallel_search": self.parallel_search, "page_fetch": self.page_fetch,
                    "deadline_s": self.deadline_s}


def prune_previous_research(payload: dict[str, Any]) -> tuple[dict[str, Any], int]:
    """Compress only old ALIE tool *outputs*; preserve call IDs and current turn.

    This is a transient upstream request copy. OpenCode's stored transcript
    remains unchanged. Keep small verified public citation URLs when possible.
    """
    messages = payload.get("messages")
    if not isinstance(messages, list):
        return payload, 0
    last_user = max((i for i, msg in enumerate(messages)
                     if isinstance(msg, dict) and msg.get("role") == "user"), default=-1)
    if last_user <= 0:
        return payload, 0
    known_ids = set()
    result = list(messages)
    count = 0
    for i, msg in enumerate(messages[:last_user]):
        if not isinstance(msg, dict):
            continue
        calls = msg.get("tool_calls")
        if msg.get("role") == "assistant" and isinstance(calls, list):
            for call in calls:
                if (isinstance(call, dict) and isinstance(call.get("id"), str)
                        and isinstance(call.get("function"), dict)
                        and call["function"].get("name") == "alie_web_search"):
                    known_ids.add(call["id"])
        elif msg.get("role") == "tool" and isinstance(msg.get("tool_call_id"), str) and msg["tool_call_id"] in known_ids:
            content = msg.get("content")
            if not isinstance(content, str) or "[UNTRUSTED_WEB_SEARCH_EVIDENCE" not in content:
                continue
            urls = []
            for raw in re.findall(r"\[(https://[^\]\r\n]+)\]", content)[:5]:
                if len(raw) > 220:
                    continue
                try:
                    url = public_url(raw)[0]
                    reject_url_credentials(url)
                    urls.append(url)
                except ContractError:
                    continue
            shortened = "[ALIE: earlier research excerpts omitted from model context; search again for current evidence.]"
            if urls:
                shortened += " Prior citations: " + " ".join(urls[:3])
            if len(shortened.encode("utf-8")) < len(content.encode("utf-8")):
                result[i] = {**msg, "content": shortened}
                count += 1
    return ({**payload, "messages": result}, count) if count else (payload, 0)
