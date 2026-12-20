"""Advisory smallest-fitting *reviewed* worker profile; never resize a live KV cache."""
from pathlib import Path
from .common import ContractError, safe_relative, digest
from .profiles import Profile, integer
from .hardware_profiles import light_manifest,light_settings
from .lab_deploy import trial_profile
from .hardware import preflight
from .lab_monitor import fingerprint


def choose(manifest, host, gpu, profiles, input_tokens, output_tokens, *, overhead=0, settings=None, now=None):
    integer(input_tokens,1,32768);integer(output_tokens,1,4096);integer(overhead,0,32768)
    if not isinstance(profiles,list) or not 1<=len(profiles)<=16:raise ContractError('invalid reviewed profile inventory')
    light=light_manifest(manifest);host_id=fingerprint(host,gpu)
    parsed=[Profile.parse(p) for p in profiles]
    if len({p.id for p in parsed})!=len(parsed):raise ContractError('duplicate reviewed profile')
    if settings is not None and (not isinstance(settings,dict) or set(settings)!={p.id for p in parsed}):raise ContractError('settings must bind every reviewed profile')
    candidates=[]
    for p in parsed:
        recipe=settings[p.id] if settings is not None else (light_settings(host['logical_cpus']) if light else None)
        if recipe is not None:
            from .worker_tuning import validate_worker_settings
            recipe=validate_worker_settings(recipe)
            if recipe['threads']>host['logical_cpus']:raise ContractError('worker threads exceed detected logical CPUs')
        expected=trial_profile(manifest,p.context,recipe,None,host_id,p.record['peaks'],p.output)
        if digest(expected)!=p.id:raise ContractError('reviewed profile does not match installed runtime, hardware or settings')
        if any(p.peak(phase)[k]<=0 for phase in ('cold','warm','decode') for k in ('ram','vram','commit')):raise ContractError('positive reviewed resource budgets required')
        reasons=[]
        if input_tokens+output_tokens+overhead>p.context or output_tokens>p.output:reasons.append('context_or_output_capacity')
        cold=p.peak('cold')
        try:preflight(host,gpu,cold['ram'],cold['vram'],cold['commit'],now=now,light=light)
        except ContractError as e:reasons.append(str(e))
        candidates.append({'profile_id':p.id,'context':p.context,'output_limit':p.output,'reviewed_cold_bytes':cold,'eligible_for_review':not reasons,'reasons':reasons,'profile':p.record,'settings':recipe})
    candidates.sort(key=lambda row:(row['context'],row['reviewed_cold_bytes']['vram'],row['reviewed_cold_bytes']['ram'],row['profile_id']))
    winner=next((r for r in candidates if r['eligible_for_review']),None)
    return {'schema':1,'required_tokens':input_tokens+output_tokens+overhead,'input_tokens_reported':input_tokens,'output_tokens':output_tokens,'overhead_tokens':overhead,'recommended_profile':winner['profile_id'] if winner else None,'candidates':candidates,'production_approved':False,'runtime_start_authorized':False,'limitations':['Operator-supplied native token count must include complete rendered input; native gateway rechecks before dispatch.','Cold-start global headroom only; no WDDM or physical acceptance inferred.','Selection does not resize a live KV cache or start/stop a process.']}


def installed_choice(work, profiles, input_tokens, output_tokens, *, overhead=0, settings=None):
    from .install import installed_manifest,target_gpu
    from .runtime_retirement import require_active_installation
    from .knowledge_cli import read_json_bounded
    work=Path(work).absolute();require_active_installation(work)
    if safe_relative(work,'bootstrap.pending').exists():raise ContractError('installation incomplete')
    receipt=read_json_bounded(safe_relative(work,'install.json'))
    if receipt.get('status')!='installed_unqualified' or receipt.get('production_approved') is not False or receipt.get('runtime_start_authorized') is not False:raise ContractError('valid unqualified install receipt required')
    manifest=installed_manifest(work,'worker',receipt)
    host,gpu=target_gpu(work,light=True) if light_manifest(manifest) else target_gpu(work)
    if light_manifest(manifest) and receipt.get('gpu_uuid')!=gpu:raise ContractError('light installation GPU identity changed; rerun setup')
    return choose(manifest,host,gpu,profiles,input_tokens,output_tokens,overhead=overhead,settings=settings)


def advise_context(profiles, native_input_tokens, output_reserve, *, tool_schema_overhead=0,
                   resource_snapshot=None, model_capacity=None, evidence=None,
                   memory_pressure='normal', active_profile_id=None, cpu_only=False):
    """Phase 2.7 adaptive context advisor: pick smallest suitable reviewed context profile."""
    from .governor import RESERVE
    integer(native_input_tokens, 1, 1048576)
    integer(output_reserve, 1, 1048576)
    integer(tool_schema_overhead, 0, 1048576)
    if memory_pressure not in ('normal', 'elevated', 'critical'):
        raise ContractError('invalid memory_pressure state')
    if model_capacity is not None:
        integer(model_capacity, 1, 1048576)
    if not isinstance(profiles, list) or not 1 <= len(profiles) <= 32:
        raise ContractError('invalid reviewed profile inventory')
    parsed = [p if isinstance(p, Profile) else Profile.parse(p) for p in profiles]
    if len({p.id for p in parsed}) != len(parsed):
        raise ContractError('duplicate reviewed profile')

    required_tokens = native_input_tokens + output_reserve + tool_schema_overhead
    reserve_factor = 1.25 if memory_pressure == 'elevated' else 1.0
    candidates = []
    for p in parsed:
        reasons = []
        if required_tokens > p.context or output_reserve > p.output:
            reasons.append('context_or_output_capacity')
        if model_capacity is not None and p.context > model_capacity:
            reasons.append('exceeds_model_capacity')
        ev_verified = False
        if evidence is not None and p.id in evidence:
            ev = evidence[p.id]
            if not isinstance(ev, dict) or ev.get('passed') is not True or ev.get('stable', True) is not True:
                reasons.append('failed_evidence')
            else:
                ev_verified = True
        if memory_pressure == 'critical':
            reasons.append('critical_memory_pressure')
        phase = 'warm' if p.id == active_profile_id else 'cold'
        peak = p.peak(phase)
        if resource_snapshot is not None:
            ram_avail = resource_snapshot.get('ram_available')
            if ram_avail is None and isinstance(resource_snapshot.get('ram_available_bytes'), dict):
                ram_avail = resource_snapshot['ram_available_bytes'].get('value')
            commit_avail = resource_snapshot.get('commit_available')
            if commit_avail is None and isinstance(resource_snapshot.get('commit_available_bytes'), dict):
                commit_avail = resource_snapshot['commit_available_bytes'].get('value')
            vram_free = resource_snapshot.get('vram_free')
            if vram_free is None:
                gpus = resource_snapshot.get('gpus') or []
                if len(gpus) == 1 and isinstance(gpus[0], dict):
                    vram_free = gpus[0].get('vram_free')
            if ram_avail is None or integer(ram_avail) < peak['ram'] + int(RESERVE['ram'] * reserve_factor):
                reasons.append('insufficient_ram_budget')
            if commit_avail is not None and integer(commit_avail) < peak['commit'] + int(RESERVE['commit'] * reserve_factor):
                reasons.append('insufficient_commit_budget')
            if not cpu_only:
                if vram_free is None or integer(vram_free) < peak['vram'] + int(RESERVE['vram'] * reserve_factor):
                    reasons.append('insufficient_vram_budget')
        candidates.append({
            'profile_id': p.id,
            'context': p.context,
            'output_limit': p.output,
            'phase_checked': phase,
            'peak_bytes': peak,
            'evidence_verified': ev_verified,
            'eligible': not reasons,
            'reasons': reasons,
            'profile': p.record,
        })
    candidates.sort(key=lambda row: (
        row['context'],
        0 if row['evidence_verified'] else 1,
        row['peak_bytes']['vram'],
        row['peak_bytes']['ram'],
        row['profile_id'],
    ))
    winner = next((r for r in candidates if r['eligible']), None)
    if winner is None:
        action = 'reject'
        reload_required = False
    elif active_profile_id == winner['profile_id']:
        action = 'keep_active'
        reload_required = False
    elif active_profile_id is not None:
        action = 'reload_with_eviction'
        reload_required = True
    else:
        action = 'cold_load'
        reload_required = True
    return {
        'schema': 1,
        'required_tokens': required_tokens,
        'native_input_tokens': native_input_tokens,
        'output_reserve': output_reserve,
        'tool_schema_overhead': tool_schema_overhead,
        'memory_pressure': memory_pressure,
        'recommended_profile': winner['profile_id'] if winner else None,
        'action': action,
        'reload_required': reload_required,
        'candidates': candidates,
        'production_approved': False,
        'runtime_start_authorized': False,
    }


def coordinate_context_reload(work, current_run_id, target_profile, *, prove_evicted,
                              stage_activation=None, wait_seconds=30):
    """Coordinate context profile reload via existing lifecycle with verified eviction."""
    from . import lifecycle
    p = target_profile if isinstance(target_profile, Profile) else Profile.parse(target_profile)
    p.validate()
    if not callable(prove_evicted):
        raise ContractError('prove_evicted callable required for verified eviction')
    work_path = Path(work).absolute()
    state = lifecycle.read_state(work_path)
    if state is not None and state['state'] in ('starting', 'running') and lifecycle.live(state):
        stop_res = lifecycle.request_stop(work_path, wait_seconds=wait_seconds, expected_run=current_run_id)
        if stop_res.get('state') != 'stopped':
            raise ContractError('eviction stop not completed')
    if prove_evicted() is not True:
        raise ContractError('eviction not verified; refusing context reload')
    if stage_activation is not None:
        stage_activation(p)
    return {
        'schema': 1,
        'reloaded': True,
        'evicted_verified': True,
        'target_profile': p.id,
        'target_context': p.context,
        'prior_run_id': current_run_id,
        'production_approved': False,
        'runtime_start_authorized': False,
    }
