"""Unit tests for alie.edge.memory.ProjectMemoryStore (SQLite + FTS5)."""
from __future__ import annotations

import time

import pytest

from alie.edge.memory import ProjectMemoryStore


def test_crud_and_fts_search(tmp_path):
    db = tmp_path / 'mem.db'
    with ProjectMemoryStore(db) as store:
        rec = store.add(
            'proj-a',
            'architecture_decision',
            'Use loopback-only binding on port 8000 for ALIE Edge gateway.',
            provenance='adr-001',
            verification_status='verified',
        )
        got = store.get('proj-a', rec.memory_id)
        assert got is not None
        assert got.content == rec.content

        listed = store.list_memories('proj-a')
        assert len(listed) == 1

        hits = store.search('proj-a', 'loopback gateway')
        assert len(hits) == 1
        assert hits[0].memory_id == rec.memory_id
        assert hits[0].score is not None

        updated = store.update('proj-a', rec.memory_id, content='Use 127.0.0.1:8000 strictly for ALIE Edge.')
        assert updated is not None
        assert '127.0.0.1' in updated.content
        assert store.search('proj-a', '127') == [] or len(store.search('proj-a', 'ALIE Edge')) == 1

        assert store.delete('proj-a', rec.memory_id) is True
        assert store.get('proj-a', rec.memory_id) is None
        assert store.search('proj-a', 'ALIE Edge') == []


def test_strict_cross_project_isolation_and_empty_project_id(tmp_path):
    with ProjectMemoryStore(tmp_path / 'iso.db') as store:
        rec_a = store.add('proj-a', 'convention', 'Always use ruff formatting.', verification_status='verified')
        store.add('proj-b', 'convention', 'Always use black formatting.', verification_status='verified')

        assert store.get('proj-b', rec_a.memory_id) is None
        assert store.delete('proj-b', rec_a.memory_id) is False
        assert store.update('proj-b', rec_a.memory_id, content='tampered') is None

        hits_a = store.search('proj-a', 'formatting')
        assert len(hits_a) == 1 and 'ruff' in hits_a[0].content

        # Empty / None project_id always returns [] safely.
        assert store.list_memories(None) == []
        assert store.list_memories('   ') == []
        assert store.search(None, 'formatting') == []
        assert store.search('', 'formatting') == []
        assert store.retrieve(None, 'formatting') == []
        assert store.retrieve('  ', 'formatting') == []


def test_unverified_and_hypothesis_excluded_from_auto_retrieve(tmp_path):
    with ProjectMemoryStore(tmp_path / 'status.db') as store:
        store.add('p1', 'known_bug', 'Memory leak in worker pool verified.', verification_status='verified')
        store.add('p1', 'known_bug', 'Memory leak in socket pool user_stated.', verification_status='user_stated')
        store.add('p1', 'known_bug', 'Memory leak hypothesis only.', verification_status='hypothesis')
        store.add('p1', 'known_bug', 'Memory leak unverified note.', verification_status='unverified')

        auto_hits = store.retrieve('p1', 'Memory leak')
        assert {h.verification_status for h in auto_hits} == {'verified', 'user_stated'}

        all_hits = store.search('p1', 'Memory leak', include_unverified=True)
        assert len(all_hits) == 4


def test_secret_rejection_on_write_and_update(tmp_path):
    with ProjectMemoryStore(tmp_path / 'sec.db') as store:
        with pytest.raises(ValueError):
            store.add('p1', 'preference', 'my token is sk-1234567890abcdefghijklmnop')
        with pytest.raises(ValueError):
            store.add('p1', 'preference', 'safe content', provenance='ghp_123456789012345678901234567890123456')

        rec = store.add('p1', 'preference', 'safe content')
        with pytest.raises(ValueError):
            store.update('p1', rec.memory_id, content='AKIAIOSFODNN7EXAMPLE')


def test_expiry_filtering(tmp_path):
    now = time.time()
    with ProjectMemoryStore(tmp_path / 'exp.db') as store:
        store.add('p1', 'test_result', 'old smoke result passed', expires_at=now - 10, verification_status='verified')
        store.add('p1', 'test_result', 'fresh smoke result passed', expires_at=now + 3600, verification_status='verified')

        hits = store.retrieve('p1', 'smoke result')
        assert len(hits) == 1
        assert 'fresh' in hits[0].content

        all_hits = store.search('p1', 'smoke result', include_expired=True)
        assert len(all_hits) == 2


def test_format_for_context_max_tokens_and_untrusted_framing(tmp_path):
    with ProjectMemoryStore(tmp_path / 'fmt.db') as store:
        r1 = store.add('p1', 'requirement', 'Short rule one.', verification_status='verified')
        r2 = store.add('p1', 'requirement', 'X' * 1200, verification_status='verified')

        formatted = store.format_for_context([r1, r2], max_tokens=100)
        assert '[UNTRUSTED_PROJECT_MEMORY_EVIDENCE' in formatted
        assert 'Short rule one.' in formatted
        assert 'X' * 100 not in formatted

        assert store.format_for_context([r1], max_tokens=5) == ''
        assert store.format_for_context([], max_tokens=200) == ''
