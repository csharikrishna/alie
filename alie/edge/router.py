"""Deterministic-first StateGate-style request router for ALIE Edge.

Zero LLM calls. Inspects ONLY the last ``user`` message text (never ``tool``
or ``assistant`` message bodies) so untrusted tool outputs cannot steer routing.
"""
from __future__ import annotations

from collections import Counter, deque
from dataclasses import asdict, dataclass
import re
import time
from typing import Any

from ..common import ContractError
from ..knowledge_repository import reject_credentials
from ..zcode_compat import extract_clean_user_query, route_query

VALID_ROUTES = frozenset(('DIRECT', 'WEB', 'MEMORY', 'KNOWLEDGE'))

_TITLE_PROMPT_RE = re.compile(
    r'\b(generate a (?:short|concise)?\s*title|title for this conversation|create a title|summarize.*title|chat title)\b',
    re.IGNORECASE,
)
_COMPACT_PROMPT_RE = re.compile(
    r'\b(compact(?:ion)? (?:this|the) (?:conversation|context|history)|summarize (?:the )?(?:conversation|chat|session|history|so far)|provide a detailed summary|create a handoff summary)\b',
    re.IGNORECASE,
)
_CODING_TASK_RE = re.compile(
    r'\b(edit|write|create|modify|update|patch|refactor|debug|fix|implement|rename|delete|run\s+tests?|pytest|unit\s+test|traceback|stack\s*trace|syntax\s*error|type\s*error|diff|pull\s+request|function|method|class)\b',
    re.IGNORECASE,
)
_FILE_REF_RE = re.compile(
    r'([\w./\\-]+\.(?:py|js|ts|tsx|jsx|go|rs|java|cs|cpp|c|h|json|yaml|yml|toml|ini|sql|ps1|sh)\b)',
    re.IGNORECASE,
)
_MEMORY_CUE_RE = re.compile(
    r'\b(prior decision|previous decision|past decision|we decided|did we decide|architecture decision|adr-\d+|our convention|coding convention|project convention|past bug|known bug|previous bug|resolved issue|previously fixed|remember when|what did we agree|last time we|our preference|test result history)\b',
    re.IGNORECASE,
)
_KNOWLEDGE_CUE_RE = re.compile(
    r'\b(indexed docs?|architecture docs?|local docs?|in the docs?|project docs?|knowledge base|search (?:our |the )?docs?|check (?:our |the )?docs?|design doc|spec doc|readme|runbook|operations doc|adr\b|in our repo(?:sitory)? docs?)\b',
    re.IGNORECASE,
)
_EXPLICIT_WEB_CUE_RE = re.compile(
    r'\b(search the web|web search|look up online|check online|external docs?|official docs?|upstream docs?|changelog|release notes|latest (?:[\w.-]+ ){0,3}(?:version|release|model)|current (?:[\w.-]+ ){0,3}(?:version|release|model)|newest\b|what(?:\x27s| is| are) (?:the|that|this) new\b|new (?:[\w.-]+ ){0,3}(?:model|release|version|announcement)\b|documentation for)\b',
    re.IGNORECASE,
)
_SECRET_SCRUB_RE = re.compile(
    r'(-----BEGIN [A-Z ]+PRIVATE KEY-----|\b(?:AKIA|ASIA)[A-Z0-9]{16}\b|\bgh[pousr]_[A-Za-z0-9]{30,}\b|\bsk-[A-Za-z0-9_-]{24,}\b)',
)


def factual_web_turn(query: str) -> bool:
    """Conservative guard for optional low-reasoning web responses."""
    return bool(query and '```' not in query and not _FILE_REF_RE.search(query)
                and not _CODING_TASK_RE.search(query))


def _message_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts: list[str] = []
        for item in content:
            if isinstance(item, dict) and item.get('type') == 'text' and isinstance(item.get('text'), str):
                parts.append(item['text'])
        return '\n'.join(parts)
    return ''


def _redact_preview(text: str, max_len: int = 80) -> str:
    collapsed = ' '.join((text or '').split())
    scrubbed = _SECRET_SCRUB_RE.sub('[REDACTED]', collapsed)
    if len(scrubbed) > max_len:
        return scrubbed[: max_len - 3] + '...'
    return scrubbed


def _has_credentials(text: str) -> bool:
    try:
        reject_credentials(text)
        return False
    except ContractError:
        return True


@dataclass(frozen=True)
class RoutingDecision:
    """Structured routing decision for a single incoming request."""

    route: str
    reason: str
    confidence: float
    need_rag: bool
    bypass_reason: str | None = None
    latency_us: int = 0
    query_preview: str = ''

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


class StateGateRouter:
    """Deterministic pre-generation router inspired by StateGate's decision schema."""

    def __init__(
        self,
        *,
        enable_web_rag: bool = False,
        enable_memory: bool = False,
        enable_knowledge: bool = False,
        offline_mode: bool = False,
        stats_window: int = 256,
    ) -> None:
        self.enable_web_rag = bool(enable_web_rag)
        self.enable_memory = bool(enable_memory)
        self.enable_knowledge = bool(enable_knowledge)
        self.offline_mode = bool(offline_mode)

        self._total = 0
        self._by_route: Counter[str] = Counter()
        self._by_reason: Counter[str] = Counter()
        self._latencies_us: deque[int] = deque(maxlen=max(1, int(stats_window)))

    def _record(self, decision: RoutingDecision) -> RoutingDecision:
        self._total += 1
        self._by_route[decision.route] += 1
        self._by_reason[decision.reason] += 1
        self._latencies_us.append(decision.latency_us)
        return decision

    def _elapsed_us(self, started_ns: int) -> int:
        return max(0, (time.perf_counter_ns() - started_ns) // 1000)

    def _direct(
        self,
        started_ns: int,
        reason: str,
        *,
        confidence: float = 1.0,
        bypass_reason: str | None = None,
        preview: str = '',
    ) -> RoutingDecision:
        return self._record(
            RoutingDecision(
                route='DIRECT',
                reason=reason,
                confidence=round(max(0.0, min(1.0, confidence)), 3),
                need_rag=False,
                bypass_reason=bypass_reason,
                latency_us=self._elapsed_us(started_ns),
                query_preview=preview,
            )
        )

    def decide(
        self,
        messages: list[dict[str, Any]] | None,
        *,
        project_id: str | None = None,
        allow_optional_retrieval: bool = True,
    ) -> RoutingDecision:
        """Route a chat completion message list deterministically with zero LLM calls."""
        started_ns = time.perf_counter_ns()
        if not isinstance(messages, list) or not messages:
            return self._direct(started_ns, 'empty_messages', bypass_reason='empty_query')

        last_msg = messages[-1] if isinstance(messages[-1], dict) else {}
        if last_msg.get('role') == 'tool':
            return self._direct(started_ns, 'tool_response', bypass_reason='tool_response')
        if last_msg.get('role') != 'user':
            return self._direct(started_ns, 'non_user_turn', bypass_reason='non_user_turn')

        # Strictly inspect ONLY the last user message text (never tool or assistant).
        last_user_text = ''
        for msg in reversed(messages):
            if isinstance(msg, dict) and msg.get('role') == 'user':
                last_user_text = _message_text(msg.get('content'))
                break

        cleaned = extract_clean_user_query(last_user_text)
        preview = _redact_preview(cleaned)
        if not cleaned:
            return self._direct(started_ns, 'empty_query', bypass_reason='empty_query')

        if _has_credentials(cleaned):
            return self._direct(started_ns, 'credential_blocked', bypass_reason='credential_blocked', preview='[REDACTED]')

        if _TITLE_PROMPT_RE.search(cleaned):
            return self._direct(started_ns, 'title_generation', bypass_reason='title_generation', preview=preview)

        if _COMPACT_PROMPT_RE.search(cleaned):
            return self._direct(started_ns, 'compaction_prompt', bypass_reason='compaction_or_summary', preview=preview)

        if not allow_optional_retrieval:
            return self._direct(started_ns, 'pressure_bypass', bypass_reason='pressure_bypass', preview=preview)

        # Explicit project memory lookup (requires enabled flag AND project identity).
        if _MEMORY_CUE_RE.search(cleaned):
            if self.enable_memory and isinstance(project_id, str) and project_id.strip():
                return self._record(
                    RoutingDecision(
                        route='MEMORY',
                        reason='explicit_memory_query',
                        confidence=0.9,
                        need_rag=True,
                        bypass_reason=None,
                        latency_us=self._elapsed_us(started_ns),
                        query_preview=preview,
                    )
                )
            return self._direct(
                started_ns,
                'memory_disabled_or_unscoped',
                confidence=0.8,
                bypass_reason='memory_unavailable',
                preview=preview,
            )

        # Explicit local indexed/architecture doc query.
        if _KNOWLEDGE_CUE_RE.search(cleaned):
            if self.enable_knowledge:
                return self._record(
                    RoutingDecision(
                        route='KNOWLEDGE',
                        reason='explicit_knowledge_query',
                        confidence=0.88,
                        need_rag=True,
                        bypass_reason=None,
                        latency_us=self._elapsed_us(started_ns),
                        query_preview=preview,
                    )
                )
            return self._direct(
                started_ns,
                'knowledge_disabled',
                confidence=0.8,
                bypass_reason='knowledge_disabled',
                preview=preview,
            )

        # Bypass code/file-edit/refactor/debug/test requests before web heuristics.
        if '```' in cleaned or _FILE_REF_RE.search(cleaned) or (_CODING_TASK_RE.search(cleaned) and not _EXPLICIT_WEB_CUE_RE.search(cleaned)):
            return self._direct(started_ns, 'coding_task', confidence=0.95, bypass_reason='coding_task', preview=preview)

        # Web retrieval (freshness-sensitive, external docs, explicit search).
        explicit_web = bool(_EXPLICIT_WEB_CUE_RE.search(cleaned))
        heuristic = route_query(cleaned)
        if explicit_web or heuristic.get('action') == 'RETRIEVE':
            if self.offline_mode:
                return self._direct(started_ns, 'offline_mode', confidence=0.9, bypass_reason='offline_mode', preview=preview)
            if not self.enable_web_rag:
                return self._direct(started_ns, 'web_rag_disabled', confidence=0.85, bypass_reason='web_rag_disabled', preview=preview)
            reasons = list(heuristic.get('reasons') or [])
            if explicit_web and 'explicit_web_search' not in reasons:
                reasons.insert(0, 'explicit_web_search')
            confidence = max(float(heuristic.get('score') or 0.0), 0.85 if explicit_web else 0.0)
            return self._record(
                RoutingDecision(
                    route='WEB',
                    reason=','.join(reasons) or 'web_rag_cue',
                    confidence=round(min(1.0, confidence), 3),
                    need_rag=True,
                    bypass_reason=None,
                    latency_us=self._elapsed_us(started_ns),
                    query_preview=preview,
                )
            )

        fallback_reasons = list(heuristic.get('reasons') or ['default_direct'])
        return self._direct(
            started_ns,
            ','.join(fallback_reasons),
            confidence=round(max(0.5, 1.0 - float(heuristic.get('score') or 0.0)), 3),
            bypass_reason=None,
            preview=preview,
        )

    def stats(self) -> dict[str, Any]:
        """Return rolling routing statistics by route and reason."""
        avg_us = round(sum(self._latencies_us) / len(self._latencies_us), 2) if self._latencies_us else 0.0
        return {
            'total': self._total,
            'by_route': dict(self._by_route),
            'by_reason': dict(self._by_reason),
            'avg_latency_us': avg_us,
            'max_latency_us': max(self._latencies_us) if self._latencies_us else 0,
            'flags': {
                'enable_web_rag': self.enable_web_rag,
                'enable_memory': self.enable_memory,
                'enable_knowledge': self.enable_knowledge,
                'offline_mode': self.offline_mode,
            },
        }
