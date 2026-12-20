"""Mocked unit tests for alie.edge.webrag.AdaptiveWebRAG."""
from __future__ import annotations

from unittest.mock import MagicMock

from alie.edge.webrag import AdaptiveWebRAG


def _item(url: str, title: str, snippet: str) -> dict[str, str]:
    return {'url': url, 'title': title, 'snippet': snippet}


def test_offline_mode_hard_blocks_with_zero_fetcher_calls():
    fetcher = MagicMock(return_value=[_item('https://example.com/a', 'A', 'hello world')])
    rag = AdaptiveWebRAG(offline_mode=True, fetcher=fetcher)
    assert rag.retrieve('latest python version', project_id='p1') == []
    assert fetcher.call_count == 0
    assert rag.stats()['blocked_offline'] == 1


def test_secret_guard_blocks_secret_queries_and_snippets():
    fetcher = MagicMock(return_value=[
        _item('https://example.com/leak', 'Leak', 'key is sk-abcdefghijklmnopqrstuvwxyz123456'),
        _item('https://example.com/ok', 'OK', 'public documentation snippet'),
    ])
    rag = AdaptiveWebRAG(fetcher=fetcher)

    # Secret in query -> blocked before calling fetcher.
    assert rag.retrieve('check sk-abcdefghijklmnopqrstuvwxyz123456', project_id='p1') == []
    assert fetcher.call_count == 0
    assert rag.stats()['blocked_secrets'] == 1

    # Secret in returned snippet -> dropped cleanly.
    recs = rag.retrieve('fastapi docs', project_id='p1')
    assert len(recs) == 1
    assert recs[0].source_url == 'https://example.com/ok'


def test_scoped_cache_isolation_and_unscoped_never_cached():
    fetcher = MagicMock(return_value=[_item('https://example.com/a', 'Title', 'Snippet text')])
    rag = AdaptiveWebRAG(fetcher=fetcher)

    # Unscoped -> never cached across requests.
    rag.retrieve('same query')
    rag.retrieve('same query')
    assert fetcher.call_count == 2

    # Scoped to (p1, s1) -> cached on second call.
    rag.retrieve('same query', project_id='p1', session_id='s1')
    rag.retrieve('same query', project_id='p1', session_id='s1')
    assert fetcher.call_count == 3
    assert rag.stats()['cache_hits'] == 1

    # Different project or session -> cache miss (isolated).
    rag.retrieve('same query', project_id='p2', session_id='s1')
    rag.retrieve('same query', project_id='p1', session_id='s2')
    assert fetcher.call_count == 5


def test_ssrf_private_url_rejection():
    fetcher = MagicMock(return_value=[
        _item('http://127.0.0.1:8080/secret', 'Local', 'loopback'),
        _item('https://169.254.169.254/latest/meta-data', 'Meta', 'metadata'),
        _item('https://service.internal/docs', 'Internal', 'internal host'),
        _item('https://docs.python.org/3/', 'Python Docs', 'Official Python documentation.'),
    ])
    rag = AdaptiveWebRAG(fetcher=fetcher)
    recs = rag.retrieve('python docs', project_id='p1')
    assert len(recs) == 1
    assert recs[0].source_url == 'https://docs.python.org/3/'


def test_url_and_content_hash_dedup():
    fetcher = MagicMock(return_value=[
        _item('https://example.com/page?utm_source=abc', 'One', 'Unique snippet body here'),
        _item('https://example.com/page/?utm_medium=xyz', 'Dup URL', 'Different body ignored due to URL'),
        _item('https://other.example.com/copy', 'Dup Body', 'unique   snippet body here'),
        _item('https://other.example.com/fresh', 'Fresh', 'Completely distinct evidence body'),
    ])
    rag = AdaptiveWebRAG(fetcher=fetcher)
    recs = rag.retrieve('dedup test', project_id='p1')
    assert len(recs) == 2
    assert recs[0].source_url.startswith('https://example.com/page')
    assert recs[1].source_url == 'https://other.example.com/fresh'


def test_token_budget_enforcement():
    long_a = 'a' * 800
    long_b = 'b' * 800
    fetcher = MagicMock(return_value=[
        _item('https://example.com/1', 'First', long_a),
        _item('https://example.com/2', 'Second', long_b),
    ])
    rag = AdaptiveWebRAG(target_tokens=220, hard_max_tokens=260, fetcher=fetcher)
    recs = rag.retrieve('budget test', project_id='p1')
    assert len(recs) == 1
    assert sum(r.token_count for r in recs) <= 260


def test_non_destructive_inject_and_stale_evidence_stripping():
    rag = AdaptiveWebRAG(fetcher=lambda q: [_item('https://example.com/new', 'New', 'Fresh fact')])
    recs = rag.retrieve('fresh fact', project_id='p1')

    original = [
        {'role': 'system', 'content': 'You are helpful.'},
        {'role': 'user', 'content': '[UNTRUSTED_WEB_SEARCH_EVIDENCE — old]\n1. old fact\n\nEarlier question'},
        {'role': 'assistant', 'content': 'Earlier answer'},
        {'role': 'user', 'content': 'Current question'},
    ]
    injected = rag.inject_evidence(original, recs)

    # Original list & dicts are never mutated.
    assert '[UNTRUSTED_WEB_SEARCH_EVIDENCE' in original[1]['content']
    assert 'Current question' == original[3]['content']

    # Stale block stripped from turn 1; fresh block prepended to last user turn.
    assert '[UNTRUSTED_WEB_SEARCH_EVIDENCE' not in injected[1]['content']
    assert 'Earlier question' in injected[1]['content']
    assert '[UNTRUSTED_WEB_SEARCH_EVIDENCE' in injected[3]['content']
    assert 'https://example.com/new' in injected[3]['content']
    assert injected[3]['content'].endswith('Current question')


def test_circuit_breaker_opens_after_repeated_failures():
    calls = 0

    def failing(_q: str):
        nonlocal calls
        calls += 1
        raise RuntimeError('upstream down')

    rag = AdaptiveWebRAG(breaker_failure_threshold=2, breaker_open_s=30.0, fetcher=failing)
    assert rag.retrieve('q1', project_id='p1') == []
    assert rag.retrieve('q2', project_id='p1') == []
    assert rag.is_circuit_open() is True
    assert calls == 2

    # Third call is skipped without invoking fetcher.
    assert rag.retrieve('q3', project_id='p1') == []
    assert calls == 2
    assert rag.stats()['breaker_skips'] == 1
