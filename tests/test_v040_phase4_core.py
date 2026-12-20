"""Focused tests for ALIE v0.4.0 Phase 4 Core Intelligence (4.1, 4.2, 4.6, 4.7)."""
import pytest
from alie.common import ContractError, digest
from alie import architect, engineering_eval, memory_recall as mr, compression_review as cr, m4_workflow as wf
from alie.agent_store import AgentStore, IsolatedPrefixCache, prefix_isolation_key, task_dedup_key
from alie.agent_client import ContextRejected, ResourceRejected, run_with_retry
from test_agent_memory import config, turn, response


# ---------------------------------------------------------------------------
# Phase 4.1: Reasoning
# ---------------------------------------------------------------------------

def test_architect_never_required_on_gtx1650_or_cpu():
    ultralight = {'primary_tier': 'UltraLight', 'backend': 'cuda', 'gpu_probe_errors': []}
    cpu_only = {'primary_tier': 'CPUOnly', 'backend': 'cpu', 'gpu_probe_errors': []}
    perf = {'primary_tier': 'Performance', 'backend': 'cuda', 'gpu_probe_errors': []}

    q1 = architect.architect_qualified(ultralight)
    assert not q1['qualified'] and not q1['architect_required'] and q1['recommended_mode'] == 'worker_only'

    q2 = architect.architect_qualified(cpu_only)
    assert not q2['qualified'] and not q2['architect_required'] and q2['recommended_mode'] == 'worker_only'

    q3 = architect.architect_qualified(perf)
    assert q3['qualified'] and not q3['architect_required'] and q3['recommended_mode'] == 'conditional_dual'


def test_complexity_assessment_and_worker_only_routing():
    routine = wf.assess_complexity('Fix typo in README', ['README.md'], hardware_qualified=True)
    assert routine['complexity'] == 'routine' and routine['workflow_kind'] == 'routine'

    complex_gtx = wf.assess_complexity(
        'Refactor schema migration and security isolation',
        ['alie/agent_store.py', 'alie/requests.py', 'alie/m4_workflow.py', 'tests/test_x.py'],
        constraints=['Preserve provenance', 'No auto replay', 'Bounded budget'],
        schema_or_security_change=True,
        hardware_qualified=False,
    )
    assert complex_gtx['complexity'] == 'complex'
    assert complex_gtx['workflow_kind'] == 'complex-worker'
    assert complex_gtx['worker_only'] and not complex_gtx['architect_required']


def test_failure_classification_and_conditional_escalation():
    assert not wf.classify_failure({'status': 'unknown'})['retryable']
    assert not wf.classify_failure({'status': 'failed', 'summary': 'change outside approved scope'})['retryable']
    assert wf.classify_failure({'status': 'failed', 'summary': 'output truncated at max_tokens'})['retryable']

    retry_row = {'status': 'failed', 'phase': 'test', 'attempt': 1, 'observed_exit_codes': [1]}
    worker_esc = wf.should_escalate('complex-worker', [retry_row], architect_available=True, hardware_qualified=False)
    assert worker_esc['escalate'] and worker_esc['target_agent'] == 'alie-worker-debugger' and worker_esc['target_alias'] == 'local-worker'

    blocked_dual = wf.should_escalate('complex', [retry_row], architect_available=True, hardware_qualified=False)
    assert not blocked_dual['escalate']

    dual_esc = wf.should_escalate('complex', [retry_row], architect_available=True, hardware_qualified=True)
    assert dual_esc['escalate'] and dual_esc['target_alias'] == 'local-architect'


def test_structured_decomposition_and_evidence_grounding():
    base = 'a' * 40
    plan = wf.decompose_task(
        'task-1',
        'Implement architecture update with schema migration',
        ['alie/agent_store.py', 'tests/test_x.py'],
        base_commit=base,
        constraints=['No silent init'],
        review_criteria=['All tests pass'],
        worker_only=True,
    )
    assert plan['worker_only'] and plan['workflow_kind'] == 'complex-worker'
    assert [s['phase'] for s in plan['steps']] == ['discover', 'plan', 'implement', 'test', 'audit']
    assert plan['steps'][1]['depends_on'] == [plan['steps'][0]['step_id']]
    assert plan['steps'][2]['allowed_paths'] == ['alie/agent_store.py', 'tests/test_x.py']
    assert plan['steps'][0]['read_only'] and not plan['steps'][2]['read_only']

    ev = [{'kind': 'file', 'sha256': 'b' * 64}]
    row = {
        'schema': 1, 'task': 'task-1', 'phase': 'discover', 'alias': 'local-worker',
        'base_commit': base, 'parent_hash': None, 'status': 'passed', 'summary': 'ok',
        'files': ['alie/agent_store.py'], 'evidence': ev, 'attempt': 0, 'objective': 'obj',
        'constraints': [], 'allowed_paths': ['alie/agent_store.py'], 'attempted_changes': [],
        'test_commands': [], 'observed_exit_codes': [], 'remaining_issues': [], 'review_criteria': [],
    }
    report = wf.evidence_grounding_report([row])
    assert report['all_grounded'] and report['grounded_passes'] == 1


def test_engineering_eval_summary():
    res = {
        'alias': 'local-worker',
        'completed': True,
        'correct': 2,
        'incorrect': 1,
        'rows': [
            {'category': 'python', 'status': 'correct', 'metrics': {'finish_reason': 'stop', 'usage': {'prompt_tokens': 100, 'completion_tokens': 10}}},
            {'category': 'sql', 'status': 'correct', 'metrics': {'finish_reason': 'stop', 'usage': {'prompt_tokens': 120, 'completion_tokens': 20}}},
            {'category': 'security', 'status': 'incorrect', 'metrics': {'finish_reason': 'length', 'usage': {'prompt_tokens': 150, 'completion_tokens': 128}}},
        ],
    }
    s = engineering_eval.summarize_evaluation(res)
    assert s['truncations'] == 1
    assert s['tokens_per_successful_task'] == (100 + 10 + 120 + 20 + 150 + 128) / 2


# ---------------------------------------------------------------------------
# Phase 4.2: Memory & Deterministic Compaction
# ---------------------------------------------------------------------------

def test_selective_recall_constraints_and_context_reconstruction(tmp_path):
    store = AgentStore(tmp_path / 'agent.db')
    store.create('w', 'a', config())
    store.govern_constraints('w', 'a', 0, ['Never drop governed constraints'])
    turn(store, content='Inspect AgentStore and src/config.py. ' + 'x' * 4000, answer='Checked ' + 'y' * 4000)
    st = turn(store, content='follow up', answer='done')
    plan = store.compact_plan('w', 'a', st['revision'], 1)

    proposal = cr.propose_deterministic_compaction(plan)
    assert proposal['model_calls'] == 0 and not proposal['approved']
    assert proposal['replacement_bytes'] < proposal['archived_bytes']

    st = store.compact_apply('w', 'a', st['revision'], 1, proposal['source_hash'], proposal['summary'])
    arc = mr.recall(store, 'w', 'a', 'AgentStore', 4)
    src_id = arc['selectable_ids'][0]

    st = store.promote_memory('w', 'a', st['revision'], 'semantic', 'Old AgentStore claim', [src_id], 3, [])
    old_id = st['reviewed_memories'][-1]['id']
    st = store.promote_memory('w', 'a', st['revision'], 'semantic', 'Updated AgentStore claim', [src_id], 5, [old_id])
    st = store.promote_memory('w', 'a', st['revision'], 'procedural', 'Run AgentStore tests first', [src_id], 4, [])

    proc_only = mr.recall(store, 'w', 'a', 'AgentStore', 4, categories=('procedural',), include_constraints=True)
    assert all(r['category'] == 'procedural' for r in proc_only['results'])
    assert proc_only['governed_constraints'] == ['Never drop governed constraints']

    recon = mr.reconstruct_context(store, 'w', 'a', query='AgentStore', k=4)
    assert recon['governed_constraints'] == ['Never drop governed constraints']
    assert recon['excluded_superseded_count'] == 1
    assert recon['archived_evidence_preserved'] and not recon['approved']
    assert all(r['id'] != old_id for r in recon['selected_records'])


# ---------------------------------------------------------------------------
# Phase 4.6: Coordination, Recovery, Retry & Compute Tracking
# ---------------------------------------------------------------------------

def test_dependency_graph_reuse_recovery_and_compute_metrics(tmp_path):
    store = AgentStore(tmp_path / 'agent.db')
    store.create('w', 'worker1', config())
    store.create('w', 'worker2', config())
    store.create('w', 'reviewer', config(deps=['worker1']))

    dag = store.dependency_graph('w')
    assert set(dag['ready']) == {'worker1', 'worker2'}
    assert dag['blocked'] == {'reviewer': ['worker1']}
    assert dag['topological_order'].index('worker1') < dag['topological_order'].index('reviewer')

    tkey = task_dedup_key('Analyze module A')
    reuse = store.find_reusable_worker('w', 'local-worker', [], task_hash=tkey)
    assert len(reuse['reusable_workers']) == 2

    st = store.append_user('w', 'worker1', 0, 'Analyze module A')
    # Simulate transient busy retry via run_with_retry
    calls = []
    def flaky_transport(port, key, body, ctx_limit, op):
        calls.append(op)
        if len(calls) == 1:
            raise ResourceRejected('knowledge_resource_busy')
        return response('local-worker', 'Analysis complete')

    res = run_with_retry(store, 'w', 'worker1', st['revision'], 8090, 'k' * 40, flaky_transport, max_busy_retries=2)
    assert res['attempts'] == 2 and res['busy_retries'] == 1
    st = res['checkpoint']
    store.complete('w', 'worker1', st['revision'], {'summary': 'Done', 'evidence': ['a' * 64]})

    dedup = store.find_reusable_worker('w', 'local-worker', [], task_hash=tkey)
    assert len(dedup['dedup_matches']) == 1 and dedup['dedup_matches'][0]['agent'] == 'worker1'

    metrics = store.compute_metrics('w')
    assert metrics['done_agents'] == 1 and metrics['total_tokens'] == 110
    assert metrics['tokens_per_successful_task'] == 110.0

    # ContextRejected must NOT be retried
    st2 = store.append_user('w', 'worker2', 0, 'Too big')
    with pytest.raises(ContextRejected):
        run_with_retry(store, 'w', 'worker2', st2['revision'], 8090, 'k' * 40,
                       lambda *a: (_ for _ in ()).throw(ContextRejected('context_length_exceeded')))
    rec = store.recovery_plan('w', 'worker2')
    assert rec['action'] == 'reduce_output_budget_or_replan' and not rec['auto_replay_permitted']


# ---------------------------------------------------------------------------
# Phase 4.7: Native-Token Efficiency & Workspace/Prefix Isolation
# ---------------------------------------------------------------------------

def test_workspace_prefix_isolation_and_no_answer_reuse(tmp_path):
    store = AgentStore(tmp_path / 'agent.db')
    store.create('w', 'a', config())
    eff_a = store.prefix_efficiency('w', 'a', workspace_id='ws-alpha')
    eff_b = store.prefix_efficiency('w', 'a', workspace_id='ws-beta')
    assert eff_a['prefix_isolation_key'] != eff_b['prefix_isolation_key']
    assert eff_a['stable_prefix_bytes'] > 0

    cache = IsolatedPrefixCache(max_entries=8)
    cache.put('ws-alpha', eff_a['prefix_isolation_key'], {'prefix_bytes': eff_a['stable_prefix_bytes']})
    assert cache.get('ws-alpha', eff_a['prefix_isolation_key']) is not None
    assert cache.get('ws-beta', eff_a['prefix_isolation_key']) is None

    with pytest.raises(ContractError, match='generated answers must never be cached'):
        cache.put('ws-alpha', eff_a['prefix_isolation_key'], {'answer': 'leaked reply'})

    assert cache.invalidate_workspace('ws-alpha') == 1
    assert len(cache) == 0
