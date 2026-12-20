"""Offline M3 paired qualification. No self-reported document can enable live inference.
The lab must supply independently produced, content-hashed evidence; this module
checks consistency and derives metrics, not authenticity of physical measurements.
"""
from .common import ContractError, digest, require_sha
from .profiles import Profile, assess, exact, integer, number, budget
from .governor import RESERVE
from .architect import validate_settings

CATEGORIES = ('architecture', 'cross_module', 'debugging', 'concurrency', 'security', 'regression')
TRACE_PHASES = ('cold', 'warm', 'prefill', 'decode', 'cleanup')


def suite(data):
    exact(data, ('schema', 'harness_hash', 'repo_hash', 'sampling_hash', 'tasks'))
    if type(data['schema']) is not int or data['schema'] != 1:
        raise ContractError('unsupported M3 suite schema')
    for k in ('harness_hash', 'repo_hash', 'sampling_hash'):
        require_sha(data[k])
    if not isinstance(data['tasks'], list) or not 12 <= len(data['tasks']) <= 128:
        raise ContractError('M3 requires 12-128 paired tasks')
    tasks = {}
    for t in data['tasks']:
        exact(t, ('id', 'category', 'critical', 'fixture_hash'))
        require_sha(t['id']); require_sha(t['fixture_hash'])
        if t['id'] in tasks or t['category'] not in CATEGORIES or type(t['critical']) is not bool:
            raise ContractError('invalid or duplicate task')
        tasks[t['id']] = t
    if set(t['category'] for t in tasks.values()) != set(CATEGORIES) or not any(t['critical'] for t in tasks.values()):
        raise ContractError('missing category or critical fixture coverage')
    return tasks


def trace(samples):
    if not isinstance(samples, list) or not 6 <= len(samples) <= 40000:
        raise ContractError('invalid trace size')
    prev = None; last_phase = -1; seen = set(); minima = None; reasons = set()
    for s in samples:
        exact(s, ('t_s', 'phase', 'headroom_bytes', 'shared_gpu_bytes', 'complete', 'host_hash'))
        require_sha(s['host_hash'])
        t = number(s['t_s']); phase = s['phase']
        if phase not in TRACE_PHASES:
            raise ContractError('trace phase order')
        current=TRACE_PHASES.index(phase)
        # Multiple prefill/decode cycles are expected in a long coding session.
        # No return to cold or warm after generation, and cleanup is terminal.
        if current<last_phase and not (last_phase==3 and current==2):
            raise ContractError('trace phase order')
        last_phase=current; seen.add(phase)
        if prev is not None and not 0 < t-prev <= 2:
            raise ContractError('trace timestamp gap or reversal')
        prev = t
        if s['complete'] is not True:
            reasons.add('incomplete telemetry')
        free = budget(s['headroom_bytes'])
        minima = free if minima is None else {k:min(minima[k], free[k]) for k in RESERVE}
        # Shared GPU memory is measured above the workstation baseline.
        if integer(s['shared_gpu_bytes']) > 256*1024**2:
            reasons.add('shared GPU spill above provisional 256 MiB limit')
    if seen != set(TRACE_PHASES) or len({s['host_hash'] for s in samples}) != 1:
        raise ContractError('incomplete or mixed-host trace')
    for k, limit in RESERVE.items():
        if minima[k] < limit:
            reasons.add('reserve breached: '+k)
    return {'minimum_headroom_bytes': minima, 'duration_s': prev-number(samples[0]['t_s']),
            'samples':len(samples), 'reasons': sorted(reasons)}


def run_result(profile: Profile, data, tasks, suite_hash):
    profile.validate()
    exact(data, ('schema','profile_id','suite_hash','environment','settings','report','task_results','trace','ordinary_decode','populated_input_tokens','build_load','soak_s','switch_s','evidence_bundle_hash'))
    if type(data['schema']) is not int or data['schema'] != 1 or data['profile_id'] != profile.id or data['suite_hash'] != suite_hash:
        raise ContractError('M3 run identity mismatch')
    require_sha(data['evidence_bundle_hash'])
    settings=validate_settings(data['settings'])
    if settings['context'] != profile.context:
        raise ContractError('settings/context mismatch')
    report=data['report']; base=assess(profile,report)
    if data['environment'] != report['environment']:
        raise ContractError('mixed evidence environment')
    # M2 architect gate is intentionally superseded only inside this advisory M3 evaluator.
    reasons=[r for r in base['reasons'] if r!='M3 architect advantage gate not implemented']
    # v1.3 sets the provisional 15 TPS threshold for the worker; the architect
    # is quality-first, with measured positive ordinary decode and task time.
    if profile.alias=='local-architect':
        reasons=[r for r in reasons if r!='provisional decode target']
        if base['metrics']['decode_tps']<=0:reasons.append('missing ordinary decode rate')
    if report['fixture_hash'] != suite_hash:
        raise ContractError('report fixture does not match suite')
    if data['ordinary_decode'] is not True or settings['speculation']:
        reasons.append('ordinary non-speculative comparison required')
    if data['build_load'] is not True:
        reasons.append('development build load not tested')
    if integer(data['populated_input_tokens'],1,profile.context) < profile.context-profile.output:
        reasons.append('populated context target not reached')
    if data['populated_input_tokens']+profile.output>profile.context:
        reasons.append('populated input plus output exceeds context')
    if number(data['soak_s']) < 1800:
        reasons.append('30 minute M3 lab soak missing')
    switch=number(data['switch_s'])
    if not switch:
        reasons.append('missing switch measurement')
    rows=data['task_results']
    if not isinstance(rows,list) or len(rows)!=len(tasks):
        raise ContractError('paired challenge result coverage mismatch')
    outcomes={}; wall=0.0
    for row in rows:
        exact(row, ('id','passed','evidence_hash','wall_s','fabricated_actions','duplicate_actions'))
        tid=require_sha(row['id']); require_sha(row['evidence_hash'])
        if tid not in tasks or tid in outcomes or type(row['passed']) is not bool:
            raise ContractError('unknown or duplicate task result')
        outcomes[tid]=row['passed']; elapsed=number(row['wall_s'])
        if not elapsed: raise ContractError('missing task time')
        wall+=elapsed
        if integer(row['fabricated_actions']) or integer(row['duplicate_actions']):
            reasons.append('fabricated or duplicate actions')
    if not isinstance(data['trace'],list) or any(not isinstance(s,dict) or s.get('host_hash')!=profile.host_hash for s in data['trace']):
        raise ContractError('trace host mismatch')
    resource=trace(data['trace']); reasons.extend(resource['reasons'])
    if resource['duration_s'] < 1800:
        reasons.append('30 minute continuous resource trace missing')
    if resource['duration_s'] < data['soak_s']:
        reasons.append('trace does not cover claimed soak')
    # M2 task counts represent routine qualification; paired difficult tasks are separate.
    return {'profile_id':profile.id,'run_hash':digest(data),'settings':settings,'outcomes':outcomes,
            'challenge_passed':sum(outcomes.values()),'challenge_wall_s':wall,'switch_s':switch,
            'resource':resource,'reasons':sorted(set(reasons)), 'report':base['metrics']}


def compare(worker: Profile, worker_data, architect: Profile, architect_data, suite_data):
    """Compare two models on the same workload, requiring safe 16K architect and
    at least 2 net extra challenge successes; no regression on critical fixtures.
    All thresholds are provisional project policy, not a scientific proof of superiority.
    """
    if worker.alias!='local-worker' or architect.alias!='local-architect' or worker.host_hash!=architect.host_hash or worker.context!=architect.context or worker.output!=architect.output or worker.record['model_hash']==architect.record['model_hash']:
        raise ContractError('incomparable worker/architect profiles')
    tasks=suite(suite_data); sh=digest(suite_data)
    w=run_result(worker,worker_data,tasks,sh); a=run_result(architect,architect_data,tasks,sh)
    if worker_data['environment']!=architect_data['environment']:
        raise ContractError('incomparable environments')
    if any(worker_data['report'][k]!=architect_data['report'][k] for k in ('prompts','tool_trials','task_trials')):
        raise ContractError('incomparable routine coverage')
    reasons=['worker: '+r for r in w['reasons']]+['architect: '+r for r in a['reasons']]
    if architect.context<16384:reasons.append('architect requires at least qualified 16K context')
    wins=[k for k in tasks if a['outcomes'][k] and not w['outcomes'][k]]
    losses=[k for k in tasks if w['outcomes'][k] and not a['outcomes'][k]]
    if len(wins)-len(losses)<2:reasons.append('insufficient paired task advantage')
    if any(tasks[k]['critical'] and not a['outcomes'][k] for k in tasks):reasons.append('critical architect fixture failed')
    return {'schema':1,'suite_hash':sh,'worker':w,'architect':a,'wins':wins,'losses':losses,
            'advisory_gate_pass':not reasons,'reasons':reasons,'production_approved':False,
            'runtime_start_authorized':False,'operator_review_required':True,
            'recommended_alias':'local-architect' if not reasons else (None if w['reasons'] else 'local-worker'),
            'warning':'Recorded evidence only; physical provenance and full M0-M2 integration must be independently verified.'}


def rank_trials(entries, suite_data, axis, registry=None):
    """Select advisory winners within a controlled trial matrix. Exact weights
    for runtime and settings trials. Quantization comparisons require validated
    same-lineage, same-revision model manifests in the separate registry path.
    """
    if axis not in ('runtime','runtime_bundle','context','cache_mib','cpu_share','kv','io','lazy','quantization'):
        raise ContractError('unsupported ranking axis')
    if not isinstance(entries,list) or not 2<=len(entries)<=16:
        raise ContractError('invalid trial count')
    if axis=='quantization' and registry is None:raise ContractError('quantization comparison requires registry')
    tasks=suite(suite_data);sh=digest(suite_data);rows=[];keys=set();values=set();ids=set()
    for p,r in entries:
        if p.id in ids:raise ContractError('duplicate trial profile')
        ids.add(p.id)
        if p.alias!='local-architect':raise ContractError('architect trial required')
        result=run_result(p,r,tasks,sh)
        settings=result['settings']
        model_key=p.record['model_hash']
        if axis=='quantization':
            from .architect import CATALOG,identity_matches
            if registry.get('profiles',p.id)!=p.record:raise ContractError('unregistered profile')
            m=registry.get('models',model_key)
            if not any(identity_matches(name,m) for name in CATALOG):raise ContractError('unreviewed quantization candidate')
            model_key=(m['source'],m['revision'],m['lineage'],m['template_hash'],m['tokenizer_hash'])
        key=(p.host_hash,model_key,p.output,r['environment'],
             r['report']['prompts'],r['report']['tool_trials'],r['report']['task_trials'],
             p.record['runtime_hash'] if axis not in ('runtime','runtime_bundle') else None,
             digest({'context':settings['context']} if axis=='runtime_bundle' else {k:v for k,v in settings.items() if k!=axis}))
        keys.add(key)
        value=(digest({'runtime':p.record['runtime_hash'],'config':p.record['config_hash'],'settings':settings}) if axis=='runtime_bundle' else p.record['runtime_hash']) if axis in ('runtime','runtime_bundle') else (m['quantization'] if axis=='quantization' else settings[axis])
        if value in values:raise ContractError('duplicate axis setting')
        values.add(value)
        # No critical failure can be selected even if the ordinary lab metrics pass.
        if any(t['critical'] and not result['outcomes'][k] for k,t in tasks.items()):
            result['reasons'].append('critical challenge fixture failed')
        result['axis_value']=value
        rows.append(result)
    if len(keys)!=1:raise ContractError('trial matrix changes more than one controlled axis')
    rows.sort(key=lambda r:(bool(r['reasons']),-r['challenge_passed'],-r['report']['tool_valid'],r['challenge_wall_s'],r['report']['peak_ram'],r['report']['peak_vram'],r['report']['ttft_p95_s'],-r['report']['decode_tps'],r['profile_id']))
    return {'axis':axis,'suite_hash':sh,'ranking':rows,
            'interpretation':'whole runtime recipe comparison, not isolated engine effect' if axis=='runtime_bundle' else 'controlled single-axis comparison',
            'recommended_profile':next((r['profile_id'] for r in rows if not r['reasons']),None),
            'production_approved':False,'runtime_start_authorized':False}
