import pytest
from alie import calibration, calibration_measurements, context_probe, context_selection, controller, lifecycle
from alie.common import ContractError, read_json
from alie.governor import MIB, RESERVE
from test_m2 import profile


def _snapshot(*, ram_avail=12 * 1024 * MIB, vram_free=8 * 1024 * MIB, commit_avail=14 * 1024 * MIB,
              driver='560.94', gpu_uuid='GPU-TEST-1'):
    return {
        'ram_available': ram_avail,
        'commit_available': commit_avail,
        'gpus': [{'uuid': gpu_uuid, 'vram_free': vram_free, 'driver': driver}],
    }


def test_phase24_select_conservative_and_auto_calibrate(tmp_path):
    small = profile(context=8192)
    large = profile(context=16384)
    # Give large a cold VRAM peak that exceeds available VRAM + RESERVE so it is rejected upfront.
    large_rec = dict(large.record)
    large_rec['peaks'] = dict(large_rec['peaks'])
    large_rec['peaks']['cold'] = dict(large_rec['peaks']['cold'], vram=9 * 1024 * MIB)

    snap = _snapshot(vram_free=8 * 1024 * MIB)
    sel = calibration.select_conservative_candidate([large_rec, small.record], snap)
    assert sel['selected'].id == small.id
    assert len(sel['rejected']) == 1 and 'insufficient_vram_headroom' in sel['rejected'][0]['reasons']

    def hook(p, trial_dir, remaining):
        assert remaining > 0
        return {
            'profile_id': p.id,
            'cleanup_verified': True,
            'environment': 'controlled_fixture',
            'measurements': [
                {'case': i, 'elapsed_s': 1.0, 'prompt_tokens': 128, 'completion_tokens': 32, 'ttft_s': 0.2, 'load_time_s': 1.5}
                for i in range(3)
            ],
            'baseline_bytes': {'ram': 12 * 1024 * MIB, 'vram': 8 * 1024 * MIB, 'commit': 14 * 1024 * MIB},
            'observed_min_bytes': {'ram': 11 * 1024 * MIB, 'vram': 7 * 1024 * MIB, 'commit': 13 * 1024 * MIB},
        }

    out = tmp_path / 'cal_out'
    summary = calibration.auto_calibrate([large_rec, small.record], snap, out, hook, settings_map={small.id: {'threads': 4}})
    assert summary['completed'] is True
    assert summary['recommended_profile'] == small.id
    assert not summary['production_approved'] and not summary['runtime_start_authorized']
    assert len(summary['rejected_candidates']) == 1
    cal_prof = read_json(out / 'calibration_profile.json')
    assert cal_prof['profile_id'] == small.id

    # Invalidation checks on all 5 dimensions
    assert calibration.validate_calibration_profile(
        cal_prof, hardware_id=small.host_hash, driver_version='560.94',
        model_hash=small.record['model_hash'], runtime_hash=small.record['runtime_hash'], settings={'threads': 4}
    )['valid'] is True

    for kwargs, expected_reason in [
        ({'hardware_id': 'f' * 64}, 'hardware_changed'),
        ({'driver_version': '565.00'}, 'driver_changed'),
        ({'model_hash': 'e' * 64}, 'model_changed'),
        ({'runtime_hash': 'd' * 64}, 'runtime_changed'),
        ({'settings': {'threads': 8}}, 'settings_changed'),
    ]:
        base_kw = dict(
            hardware_id=small.host_hash, driver_version='560.94',
            model_hash=small.record['model_hash'], runtime_hash=small.record['runtime_hash'],
            settings={'threads': 4},
        )
        base_kw.update(kwargs)
        inv = calibration.validate_calibration_profile(cal_prof, **base_kw)
        assert inv['valid'] is False and expected_reason in inv['reasons']


def test_phase24_rejects_unverified_cleanup_and_reserve_breach(tmp_path):
    p1 = profile(context=8192)
    p2 = profile(context=16384)
    snap = _snapshot(ram_avail=20 * 1024 * MIB, vram_free=16 * 1024 * MIB, commit_avail=24 * 1024 * MIB)

    def hook(p, trial_dir, remaining):
        if p.id == p1.id:
            return {
                'profile_id': p.id,
                'cleanup_verified': False,  # Must be rejected!
                'measurements': [{'case': 0, 'elapsed_s': 1.0, 'prompt_tokens': 64, 'completion_tokens': 16}],
                'baseline_bytes': {'ram': 20 * 1024 * MIB, 'vram': 16 * 1024 * MIB, 'commit': 24 * 1024 * MIB},
                'observed_min_bytes': {'ram': 19 * 1024 * MIB, 'vram': 15 * 1024 * MIB, 'commit': 23 * 1024 * MIB},
            }
        return {
            'profile_id': p.id,
            'cleanup_verified': True,
            'measurements': [{'case': 0, 'elapsed_s': 1.0, 'prompt_tokens': 64, 'completion_tokens': 16}],
            'baseline_bytes': {'ram': 20 * 1024 * MIB, 'vram': 16 * 1024 * MIB, 'commit': 24 * 1024 * MIB},
            'observed_min_bytes': {'ram': RESERVE['ram'] - 1, 'vram': 15 * 1024 * MIB, 'commit': 23 * 1024 * MIB},  # Reserve breach!
        }

    out = tmp_path / 'cal_reject'
    summary = calibration.auto_calibrate([p1.record, p2.record], snap, out, hook)
    assert summary['completed'] is False
    assert summary['recommended_profile'] is None
    assert len(summary['rejected_candidates']) == 2
    assert (out / 'evidence' / f'rejected-{p1.id}.json').exists()
    assert (out / 'evidence' / f'rejected-{p2.id}.json').exists()


def test_phase25_optimize_parameters_pruning_and_pareto():
    base = {
        'schema': 1, 'gpu_layers': 16, 'threads': 4, 'batch': 512, 'ubatch': 256,
        'context': 8192, 'kv': 'q8_0', 'flash': 'auto', 'mmap': True, 'residency': 'warm',
    }
    axes = {
        'gpu_layers': [16, 24, 32],
        'threads': [4, 8, 16],  # 16 will be pruned when logical_cpus=8
        'kv': ['q8_0', 'f16'],
        'flash': ['auto', 'on'],
        'mmap': [True, False],
        'batch': [512, 1024],
        'ubatch': [256, 2048],  # 2048 > batch pruned
        'residency': ['warm', 'evict_on_idle'],
    }
    host = {'logical_cpus': 8, 'ram_available': 16 * 1024 * MIB, 'vram_free': 8 * 1024 * MIB, 'commit_available': 16 * 1024 * MIB}

    def est_mem(cfg):
        return {'ram': 2 * 1024 * MIB, 'vram': (9 * 1024 * MIB if cfg['gpu_layers'] >= 32 else 2 * 1024 * MIB), 'commit': 2 * 1024 * MIB}

    def eval_fn(cfg, remaining):
        assert remaining > 0
        if cfg['kv'] == 'f16' and cfg['flash'] == 'auto':
            return {'correctness_ok': False, 'stability_ok': True, 'reason': 'parity_fail'}
        return {
            'correctness_ok': True,
            'stability_ok': True,
            'memory_headroom_bytes': 4 * 1024 * MIB if cfg['kv'] == 'q8_0' else 3 * 1024 * MIB,
            'prompt_tps': 200.0 + cfg['gpu_layers'] * 5.0 + (20.0 if cfg['flash'] == 'on' else 0.0),
            'gen_tps': 30.0 + cfg['gpu_layers'] * 1.0 + (5.0 if cfg['mmap'] else 0.0),
            'ttft_s': 0.3 - (0.05 if cfg['flash'] == 'on' else 0.0),
            'load_time_s': 1.0 if cfg['mmap'] else 2.5,
        }

    res = calibration.optimize_parameters(base, axes, eval_fn, host_resources=host, estimate_memory_fn=est_mem, max_trials=20)
    assert res['best_config'] is not None
    assert res['trials_run'] <= 20
    assert any('pruned_memory_vram' in p['reason'] for p in res['pruned'])
    assert any('logical_cpus' in p['reason'] or 'invalid integer' in p['reason'] for p in res['pruned'])
    assert any(r['reason'] == 'parity_fail' for r in res['rejected'])
    assert all(r['pareto_front'] == 1 for r in res['pareto_frontier'])


def test_phase27_adaptive_context_selection_and_verified_reload(tmp_path):
    p8 = profile(context=8192)
    p16 = profile(context=16384)
    p32 = profile(context=32768)
    snap = _snapshot(ram_avail=16 * 1024 * MIB, vram_free=10 * 1024 * MIB, commit_avail=18 * 1024 * MIB)

    # Probe evidence marks p8 as failed, so p16 (smallest remaining) must be chosen.
    probe_ev = context_probe.probe_evidence_entry({
        'schema': 1, 'context': 8192, 'observed_input_tokens': 5000, 'completion_tokens': 100,
        'passed': False, 'fixture_hash': 'a' * 64,
    })
    advice = context_selection.advise_context(
        [p32.record, p16.record, p8.record],
        native_input_tokens=4000,
        output_reserve=512,
        tool_schema_overhead=500,
        resource_snapshot=snap,
        model_capacity=32768,
        evidence={p8.id: probe_ev},
        memory_pressure='normal',
        active_profile_id=p8.id,
    )
    assert advice['recommended_profile'] == p16.id
    assert advice['action'] == 'reload_with_eviction'
    assert advice['reload_required'] is True

    # Critical pressure rejects all loads.
    crit = context_selection.advise_context(
        [p16.record], native_input_tokens=1000, output_reserve=256,
        resource_snapshot=snap, memory_pressure='critical',
    )
    assert crit['recommended_profile'] is None and crit['action'] == 'reject'

    # Verified eviction fails closed when prove_evicted returns False.
    run = lifecycle.ForegroundRun(tmp_path)
    run.publish('stopped')
    with pytest.raises(ContractError, match='eviction not verified'):
        context_selection.coordinate_context_reload(
            tmp_path, run.record['run_id'], p16.record, prove_evicted=lambda: False
        )
    staged = []
    rel = context_selection.coordinate_context_reload(
        tmp_path, run.record['run_id'], p16.record, prove_evicted=lambda: True,
        stage_activation=lambda prof: staged.append(prof.id),
    )
    assert rel['reloaded'] is True and rel['evicted_verified'] is True and staged == [p16.id]


def test_phase28_residency_hysteresis_and_workload_scheduler():
    t = [0.0]
    policy = controller.ResidencyPolicy(enter_streak=2, exit_cooldown_s=10.0, clock=lambda: t[0])

    healthy = {'ram': RESERVE['ram'] + 2048 * MIB, 'vram': RESERVE['vram'] + 1024 * MIB, 'commit': RESERVE['commit'] + 2048 * MIB}
    tight = {'ram': RESERVE['ram'] + 100 * MIB, 'vram': RESERVE['vram'] + 1024 * MIB, 'commit': RESERVE['commit'] + 2048 * MIB}
    hysteresis_band = {'ram': RESERVE['ram'] + 600 * MIB, 'vram': RESERVE['vram'] + 1024 * MIB, 'commit': RESERVE['commit'] + 2048 * MIB}

    # Single tight sample does not flip to elevated (hysteresis enter_streak=2).
    assert policy.observe_resources(tight, now=1.0) == 'normal'
    assert policy.observe_resources(tight, now=2.0) == 'elevated'
    # Inside hysteresis band: stays elevated.
    assert policy.observe_resources(hysteresis_band, now=5.0) == 'elevated'
    # Above exit threshold, but cooldown not elapsed: stays elevated.
    assert policy.observe_resources(healthy, now=10.0) == 'elevated'
    assert policy.observe_resources(healthy, now=21.0) == 'normal'

    sched = controller.WorkloadScheduler(policy=policy, clock=lambda: t[0])
    g1 = sched.admit('inference', headroom_bytes=healthy, now=22.0)
    assert g1['admitted'] is True
    # Single active generation preserved: second inference or calibration blocked.
    g2 = sched.admit('inference', headroom_bytes=healthy, now=23.0)
    assert g2['admitted'] is False and g2['reason'] == 'single_active_generation_conflict'
    c1 = sched.admit('calibration', headroom_bytes=healthy, now=23.0)
    assert c1['admitted'] is False and c1['reason'] == 'single_active_generation_conflict'
    # Embeddings can run if not exclusive, but backup requires quiescence.
    b1 = sched.admit('backup', headroom_bytes=healthy, now=23.0)
    assert b1['admitted'] is False and b1['reason'] == 'exclusive_workload_requires_quiescence'
    e1 = sched.admit('embeddings', headroom_bytes=healthy, now=23.0)
    assert e1['admitted'] is True

    sched.release(g1['ticket_id'])
    sched.release(e1['ticket_id'])

    # Elevated pressure defers background workloads like indexing/doc_parsing/research.
    policy.observe_resources(tight, now=30.0)
    policy.observe_resources(tight, now=31.0)
    assert policy.pressure_state == 'elevated'
    idx = sched.admit('indexing', now=32.0)
    assert idx['admitted'] is False and idx['reason'] == 'elevated_pressure_defers_background'
