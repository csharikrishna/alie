"""ALIE v0.4.0 Phase 4 (4.3, 4.4, 4.5) tests: RAG, abstention, research, and action."""
import hashlib
import os
import threading
from pathlib import Path
from types import SimpleNamespace
import pytest

from alie.agent_store import AgentStore
from alie.common import ContractError, sha256_file
from alie import knowledge_cli as cli
from alie import knowledge_mcp as mcp_mod
from alie.knowledge_eval import evaluate
from alie.knowledge_store import KnowledgeStore
from alie.research_plan import research
from alie.zcode_compat import PermissionPolicy
from test_agent_memory import config, response


def _build_eval_corpus(tmp_path):
    ext = os.environ.get('ALIE_TEST_VEC_EXTENSION')
    ext_arg = (Path(ext), sha256_file(Path(ext))) if ext else None
    store = KnowledgeStore(tmp_path / 'rag.sqlite', 'w', ext_arg)
    store.ingest(
        'code', 'auth.py', 'auth.py',
        'class BaseAuth:\n    pass\n\nclass TokenValidator(BaseAuth):\n    def verify_session_token(self, token):\n        return len(token) == 32\n',
        'python',
    )
    store.ingest(
        'code', 'router.py', 'router.py',
        'from auth import BaseAuth\n\ndef route_adaptive_query(query, budget):\n    return {"route": "adaptive", "budget": budget}\n',
        'python',
    )
    store.ingest(
        'document', 'docs/abstain.md', 'abstain.md',
        'Calibrated negative query abstention prevents returning unrelated chunks when evidence is insufficient.\n',
        'text',
    )
    store.ingest(
        'document', 'docs/tokens.md', 'tokens.md',
        'Native token accounting is distinct from byte budgeting during context admission.\n',
        'text',
    )
    return store


def test_phase43_ast_base_class_and_relationships(tmp_path):
    store = _build_eval_corpus(tmp_path)
    tools = cli.Tools(store)
    rel = tools.call('related_code', {'name': 'BaseAuth', 'k': 6})
    kinds = {r['relationship']['kind'] for r in rel['results']}
    assert 'base_class' in kinds
    assert 'definition' in kinds
    assert 'import' in kinds


def test_phase43_calibrated_abstention_and_eval_metrics(tmp_path):
    store = _build_eval_corpus(tmp_path)
    tools = cli.Tools(store)
    cases = [
        # Positive queries (exact symbol, multi-word code, multi-word doc)
        {'id': 'pos_symbol', 'query': 'verify_session_token', 'relevant_locators': ['auth.py']},
        {'id': 'pos_adaptive', 'query': 'route_adaptive_query budget', 'relevant_locators': ['router.py']},
        {'id': 'pos_abstain_doc', 'query': 'calibrated negative query abstention evidence', 'relevant_locators': ['docs/abstain.md']},
        {'id': 'pos_tokens_doc', 'query': 'native token accounting byte budgeting', 'relevant_locators': ['docs/tokens.md']},
        # Ambiguous query (matches multiple files; should return evidence, not abstain)
        {'id': 'ambig_base', 'query': 'BaseAuth', 'relevant_locators': ['auth.py', 'router.py']},
        # Negative / no-evidence queries (including ones sharing stopwords or 1 generic word)
        {'id': 'neg_nonexistent_sym', 'query': 'quantum_flux_capacitor', 'relevant_locators': []},
        {'id': 'neg_oom_domain', 'query': 'how does kubernetes ingress configure tls termination', 'relevant_locators': []},
        {'id': 'neg_single_generic_overlap', 'query': 'what is the default budget for kubernetes pods', 'relevant_locators': []},
    ]
    report = evaluate(tools, cases, ['knowledge_search', 'adaptive_search'], k=4)
    for mode in ('knowledge_search', 'adaptive_search'):
        m = report['modes'][mode]
        assert m['recall_at_k'] == 1.0
        assert m['mrr_at_k'] == 1.0
        assert m['ndcg_at_k'] >= 0.95
        assert m['abstention_accuracy'] == 1.0
        assert m['citation_correctness'] == 1.0
        assert m['native_evidence_tokens'] > 0
        assert m['mean_evidence_tokens'] > 0
        assert m['median_seconds'] >= 0
        assert m['p95_seconds'] >= m['median_seconds']
        assert m['embedding_calls'] == 0

    # Direct adaptive_search check on negative query
    neg = tools.call('adaptive_search', {'query': 'what is the default budget for kubernetes pods', 'k': 4, 'budget': 12000, 'semantic': False})
    assert neg['abstain'] is True
    assert neg['results'] == []
    assert neg['abstention_reason'] in ('no_matching_evidence', 'insufficient_evidence')
    assert neg['evidence_tokens_estimated'] == 0


def test_phase43_native_semantic_abstention_and_embedding_reuse(tmp_path, monkeypatch):
    ext = os.environ.get('ALIE_TEST_VEC_EXTENSION')
    if not ext:
        pytest.skip('reviewed native sqlite-vec test extension not supplied')
    store = _build_eval_corpus(tmp_path)
    model_id = hashlib.sha256(b'test-embed-model').hexdigest()
    spec = {'model': 'test-embed', 'sha256': model_id, 'dim': 2}
    monkeypatch.setattr('alie.knowledge_embed.embedding_identity', lambda s: model_id)

    # Index auth.py with [1, 0] and docs/abstain.md with [0, 1]
    for loc, vec in (('auth.py', [1.0, 0.0]), ('docs/abstain.md', [0.0, 1.0])):
        with store.connect() as db:
            sid = db.execute("SELECT id FROM sources WHERE locator=? AND active=1", (loc,)).fetchone()[0]
        chunks = store.active_chunks(sid)
        store.add_vectors(sid, model_id, 2, {cid: vec for cid, _ in chunks})

    def fake_worker(cmd, timeout):
        assert cmd['op'] == 'embed'
        q = cmd['items'][0]
        vec = [1.0, 0.0] if 'session' in q else [0.0, -1.0]  # orthogonal/opposite to both for negative
        return {'model': model_id, 'dim': 2, 'vectors': [vec]}

    monkeypatch.setattr(cli, 'worker', fake_worker)
    tools = cli.Tools(store, embedding=spec)

    # Positive semantic/hybrid query
    r1 = tools.call('hybrid_search', {'query': 'session', 'k': 2})
    assert r1['results'] and r1['results'][0]['locator'] == 'auth.py'
    assert tools.embedding_calls == 1

    # Repeated identical query reuses cached embedding (0 new worker calls)
    r2 = tools.call('hybrid_search', {'query': 'session', 'k': 2})
    assert r2['results'][0]['locator'] == 'auth.py'
    assert tools.embedding_calls == 1

    # Negative query with opposite/orthogonal vector abstains instead of returning unrelated chunks
    r_neg = tools.call('hybrid_search', {'query': 'unrelated_topic_xyz', 'k': 2})
    assert r_neg['abstain'] is True
    assert r_neg['results'] == []
    assert tools.embedding_calls == 2


def test_phase44_research_independence_cache_and_conflict_detection(tmp_path):
    store = KnowledgeStore(tmp_path / 'res.sqlite', 'w')
    store.ingest('document', 'local_spec.md', 'local_spec', 'ALIE gateway timeout limit is 30 seconds by default.', 'text')
    cached_src = store.ingest('web', 'https://alpha.example.org/spec', 'alpha', 'ALIE gateway timeout limit is 30 seconds.', 'utf8-v1', b'ALIE gateway timeout limit is 30 seconds.')

    fetched_urls = []
    def call(name, args):
        if name == 'knowledge_search':
            return store.search(args['query'], args['k'])
        if name == 'web_search':
            # Two URLs on alpha.example.org, one on beta.example.org
            return {'results': [
                {'url': 'https://alpha.example.org/spec', 'title': 'Alpha'},
                {'url': 'https://alpha.example.org/other', 'title': 'Alpha 2'},
                {'url': 'https://beta.example.org/spec', 'title': 'Beta'},
            ]}
        if name == 'web_fetch':
            fetched_urls.append(args['url'])
            return {
                'url': args['url'],
                'source_id': 'b' * 64,
                'evidence': [{'locator': args['url'], 'content': 'ALIE gateway timeout limit is 60 seconds.'}],
            }
        raise AssertionError(f'unexpected tool {name}')

    tools = SimpleNamespace(web=True, store=store, call=call)
    rep = research(tools, '  ALIE   gateway   timeout  ', True, pages=2, max_age=3600)
    assert rep['normalized_query'] == 'ALIE gateway timeout'
    assert rep['completion_reason'] == 'page_budget'
    # Distinct hosts prioritized: alpha (from cache) and beta (fetched), skipping alpha/other!
    assert fetched_urls == ['https://beta.example.org/spec']
    assert rep['source_independence']['independent_source_count'] == 2
    assert rep['source_independence']['unique_hosts'] == ['alpha.example.org', 'beta.example.org']
    assert rep['evidence_comparison']['cache_hits'] == 1
    assert rep['evidence_comparison']['fresh_fetches'] == 1
    assert rep['evidence_comparison']['corroboration_status'] == 'corroborated_multiple_sources'
    assert rep['evidence_comparison']['conflicts']  # 30 vs 60 discrepancy flagged without picking winner


def test_phase45_mcp_permissions_untrusted_framing_and_failure_recovery(tmp_path):
    store = KnowledgeStore(tmp_path / 'mcp.sqlite', 'w')
    store.ingest('document', 'doc.md', 'doc', 'zebratoken evidence', 'text')
    tools = cli.Tools(store, web=False)
    lock = threading.Lock()
    policy = PermissionPolicy(allowed_tools=frozenset({'knowledge_search', 'web_fetch'}), denied_tools=frozenset({'code_search'}))

    # Permitted local tool returns untrusted output framing
    res = mcp_mod.execute_mcp_tool(tools, lock, 'knowledge_search', {'query': 'zebratoken', 'k': 1}, policy=policy, enable_web=False)
    assert res['untrusted_tool_output'] is True
    assert res['trust'] == 'untrusted_evidence'
    assert res['results'][0]['locator'] == 'doc.md'

    # Denied by policy
    with pytest.raises(ContractError, match='denied by permission policy'):
        mcp_mod.execute_mcp_tool(tools, lock, 'code_search', {'query': 'zebratoken', 'k': 1}, policy=policy, enable_web=False)

    # Web tool disabled even if in allowlist
    with pytest.raises(ContractError, match='web tools disabled'):
        mcp_mod.execute_mcp_tool(tools, lock, 'web_fetch', {'url': 'https://example.org/'}, policy=policy, enable_web=False)

    # Busy lock raises explicit retryable error
    assert lock.acquire(blocking=False)
    try:
        with pytest.raises(ContractError, match='busy'):
            mcp_mod.execute_mcp_tool(tools, lock, 'knowledge_search', {'query': 'zebratoken', 'k': 1}, policy=policy, enable_web=False)
    finally:
        lock.release()


def test_phase45_managed_tool_policy_and_uncertain_reconciliation(tmp_path, monkeypatch):
    a = AgentStore(tmp_path / 'agent.sqlite')
    tool = {'type': 'function', 'function': {'name': 'web_fetch', 'parameters': {'type': 'object', 'properties': {'url': {'type': 'string'}}, 'required': ['url'], 'additionalProperties': False}}}
    a.create('w', 'a', config(tools=[tool]))
    s = a.append_user('w', 'a', 0, 'fetch page')
    i = a.begin('w', 'a', s['revision'])
    st = a.commit('w', 'a', i['checkpoint']['revision'], i['checkpoint']['operation']['id'], response(
        text=None,
        calls=[{'id': 'call1', 'type': 'function', 'function': {'name': 'web_fetch', 'arguments': '{"url":"https://example.org/page"}'}}],
        finish='tool_calls',
    ))

    store = KnowledgeStore(tmp_path / 'k.sqlite', 'w')
    t = cli.Tools(store, web=True)

    # Policy without elevated approval blocks web_fetch even if reviewed=True
    strict_policy = PermissionPolicy(allowed_tools=frozenset({'web_fetch'}), approved_elevated=frozenset(), require_explicit_approval=True)
    with pytest.raises(ContractError, match='unapproved_elevated_permission'):
        cli.managed_tool(t, a.path, 'w', 'a', st['revision'], True, policy=strict_policy)
    assert a.get('w', 'a')['status'] == 'TOOL_PENDING'

    # Approved elevated policy + simulated transport failure -> UNKNOWN
    ok_policy = PermissionPolicy(allowed_tools=frozenset({'web_fetch'}), approved_elevated=frozenset({'web_fetch'}), require_explicit_approval=True)
    monkeypatch.setattr(cli, 'worker', lambda *args: (_ for _ in ()).throw(OSError('network drop')))
    with pytest.raises(OSError):
        cli.managed_tool(t, a.path, 'w', 'a', st['revision'], True, policy=ok_policy)
    unk = a.get('w', 'a')
    assert unk['status'] == 'UNKNOWN'

    # observed_committed fails if nothing was actually committed to KnowledgeStore
    with pytest.raises(ContractError, match='no committed web source'):
        cli.reconcile_uncertain_tool(t, a.path, 'w', 'a', unk['revision'], 'observed_committed', reviewed=True)

    # Unreviewed reconciliation is rejected
    with pytest.raises(ContractError, match='approval required'):
        cli.reconcile_uncertain_tool(t, a.path, 'w', 'a', unk['revision'], 'abort', reviewed=False)

    # Explicit operator abort reconciliation transitions UNKNOWN -> READY without replay
    reconciled = cli.reconcile_uncertain_tool(t, a.path, 'w', 'a', unk['revision'], 'abort', reviewed=True, note='operator verified no commit')
    assert reconciled['status'] == 'READY'
    assert 'aborted_after_uncertain_outcome' in reconciled['messages'][-1]['content']
