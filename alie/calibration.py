"""Deterministic calibration planning and supervised, advisory lab trial execution."""
from .common import ContractError, digest
from .profiles import Profile, assess, rank


def plan(profiles, baseline_id):
    if not isinstance(profiles,list) or not profiles or len(profiles)>16:raise ContractError('calibration candidate count out of bounds')
    parsed=[Profile.parse(x) for x in profiles]
    ids={p.id for p in parsed}
    if len(ids)!=len(parsed) or baseline_id not in ids:raise ContractError('invalid baseline or duplicate profile')
    base=next(p for p in parsed if p.id==baseline_id)
    from .hardware_profiles import light_hash,LIGHT_CONTEXTS
    light=base.record['model_hash']==light_hash()
    if base.alias!='local-worker' or (base.context not in LIGHT_CONTEXTS if light else base.context!=8192):raise ContractError('unsupported worker calibration baseline')
    for p in parsed:
        if p.alias!=base.alias or p.host_hash!=base.host_hash or p.record['model_hash']!=base.record['model_hash'] or p.record['runtime_hash']!=base.record['runtime_hash'] or p.output!=base.output:
            raise ContractError('calibration requires same hardware, model, runtime and output')
    ordered=[base]+sorted((p for p in parsed if p.id!=base.id),key=lambda p:(p.context,p.id))
    return {'schema':1,'plan_id':digest({'baseline':baseline_id,'profiles':[p.id for p in ordered]}),
            'mode':'offline_plan_only','baseline':baseline_id,'trials':[{'profile_id':p.id,'context':p.context,
              'required_predecessor':baseline_id if p.id!=base.id else None,
              'stages':['artifact_and_containment','cold_and_warm_memory','token_and_tool_parity','populated_context','coding_fixtures','reconciliation'],
              'stop_on_failure':True} for p in ordered], 'runtime_start_authorized':False}

# Executable calibration uses the existing supervised lab, not a second inference
# engine. All results are advisory: global samples cannot establish WDDM peaks.
from pathlib import Path
import statistics
import time
import secrets
from .common import atomic_write, canonical, safe_relative, reject_link, read_json
from .profiles import exact, integer, number


def _trial_rows(rows, profile):
    if not isinstance(rows, list) or len(rows) != 3:
        raise ContractError('three complete calibration measurements required')
    rates=[]; prompts=[]; completions=[]
    for i, row in enumerate(rows):
        exact(row, ('case','elapsed_s','prompt_tokens','completion_tokens'))
        if row['case'] != i or type(row['case']) is not int:
            raise ContractError('calibration measurement order mismatch')
        elapsed=number(row['elapsed_s'], .000001, 300)
        prompt=integer(row['prompt_tokens'],1,profile.context)
        completion=integer(row['completion_tokens'],1,min(profile.output,64))
        if prompt+completion>profile.context:raise ContractError('calibration context overflow')
        rates.append(completion/elapsed);prompts.append(prompt);completions.append(completion)
    return {'median_end_to_end_tps':statistics.median(rates),'cold_request_s':rows[0]['elapsed_s'],'prompt_tokens':prompts,'completion_tokens':completions}


def execute(profiles, baseline_id, output, trial, *, deadline_seconds=1800, clock=time.monotonic):
    """Run reviewed profiles sequentially; checkpoint each attempt, fail closed.

    The trusted trial adapter must honor the remaining deadline and verify cleanup.
    No arbitrary executable or command from profile input is ever accepted.
    """
    integer(deadline_seconds,1,7200)
    if not isinstance(profiles,list):raise ContractError('invalid calibration profiles')
    planned=plan(profiles,baseline_id)
    parsed={p.id:p for p in map(Profile.parse,profiles)}
    base=parsed[baseline_id]
    for p in parsed.values():
        if p.record['runtime_hash']!=base.record['runtime_hash'] or p.output!=base.output:
            raise ContractError('calibration runtime and output must match')
        if any(p.peak(phase)[k]<=0 for phase in ('cold','warm','decode') for k in ('ram','vram','commit')):
            raise ContractError('positive reviewed resource ceilings required')
    out=Path(output).absolute()
    for p in (out,*out.parents):reject_link(p)
    out.mkdir(parents=True,exist_ok=False,mode=0o700)
    report={'schema':1,'mode':'LAB_ONLY','plan_id':planned['plan_id'],'completed':False,
            'trials':[],'recommended_profile':None,'production_approved':False,'runtime_start_authorized':False,
            'limitations':['Reviewed admission ceilings required; global telemetry is not WDDM evidence.',
                           'Three short requests measure end-to-end throughput, not coding quality or populated-context stability.',
                           'Results cannot activate a profile.']}
    def save():atomic_write(out/'summary.json',canonical(report))
    start=clock();save()
    try:
        for step in planned['trials']:
            remaining=deadline_seconds-(clock()-start)
            if remaining<=0:raise ContractError('calibration deadline exceeded')
            p=parsed[step['profile_id']]
            row={'profile_id':p.id,'context':p.context,'status':'running'}
            report['trials'].append(row);save()
            try:
                result=trial(p,out/('trial-'+p.id),remaining)
                fields=('profile_id','measurements','cleanup_verified','environment')
                if isinstance(result,dict) and 'resource_evidence' in result:fields+=('resource_evidence',)
                exact(result,fields)
                if result['profile_id']!=p.id or result['cleanup_verified'] is not True or result['environment'] not in ('controlled_fixture','windows_lab'):
                    raise ContractError('calibration identity or cleanup not verified')
                metrics=_trial_rows(result['measurements'],p)
                if len(report['trials'])>1:
                    first=report['trials'][0]
                    if result['environment']!=first['environment'] or metrics['prompt_tokens']!=first['prompt_tokens']:
                        raise ContractError('non-comparable calibration environment or prompt token counts')
                if 'resource_evidence' in result:
                    from .calibration_measurements import validate_report
                    metrics['resource_evidence_hash']=validate_report(result['resource_evidence'],p)
                elif result['environment']=='windows_lab':raise ContractError('physical calibration resource evidence missing')
                if clock()-start>deadline_seconds:raise ContractError('calibration deadline exceeded')
                atomic_write(out/(p.id+'.json'),canonical(result))
                row.update(status='passed',environment=result['environment'],**metrics)
            except BaseException:
                row['status']='failed_or_interrupted';raise
            finally:save()
        if len({r['environment'] for r in report['trials']})!=1:raise ContractError('mixed calibration environments')
        # Same short workload; favor throughput, not larger context as a proxy for quality.
        winner=min(report['trials'],key=lambda r:(-r['median_end_to_end_tps'],r['cold_request_s'],r['context'],r['profile_id']))
        chosen=parsed[winner['profile_id']]
        atomic_write(out/'recommended.profile.json',canonical(chosen.record))
        atomic_write(out/'recommended.peaks.json',canonical(chosen.record['peaks']))
        report.update(completed=True,recommended_profile=winner['profile_id'])
    except BaseException as e:
        report['error_type']=type(e).__name__
        if isinstance(e,ContractError):report['detail']=str(e)[:200]
        if not isinstance(e,Exception):raise
    finally:save()
    return report


async def exercise(service):
    """Use the native tokenizer, ledger, watchdog and existing lab protocol."""
    from .requests import normalize_body
    rows=[]
    async def discard(_):pass
    for i in range(3):
        body=normalize_body({'model':service.profile.alias,'messages':[{'role':'user','content':f'Calibration case {i}: explain why software tests are useful in one short paragraph.'}],
                             'max_tokens':min(64,service.profile.output),'stream':False,'temperature':0},service.profile)
        start=time.perf_counter();response=await service.execute(body,discard)
        usage=response['usage']
        rows.append({'case':i,'elapsed_s':time.perf_counter()-start,'prompt_tokens':usage['prompt_tokens'],'completion_tokens':usage['completion_tokens']})
    return rows


def run_installed(work, profiles, baseline_id, output, deadline_seconds=1800, *, worker_settings=None):
    """Real Windows lab adapter, explicit reviewed-budget path; no auto-promotion."""
    from .install import setup_lock, installed_manifest, target_gpu
    from .lab_monitor import fingerprint
    from .lab_deploy import run_windows, trial_profile
    from .hardware import preflight
    import platform
    if platform.system()!='Windows':raise ContractError('physical calibration adapter requires native Windows')
    if not isinstance(profiles,list) or not 1<=len(profiles)<=16:raise ContractError('invalid calibration profiles')
    plan(profiles,baseline_id)
    work=Path(work).absolute()
    with setup_lock(work):
        from .runtime_retirement import require_active_installation
        require_active_installation(work)
        if safe_relative(work,'bootstrap.pending').exists():raise ContractError('installation incomplete')
        receipt=read_json(safe_relative(work,'install.json'))
        if receipt.get('status')!='installed_unqualified' or receipt.get('production_approved') is not False or receipt.get('runtime_start_authorized') is not False:
            raise ContractError('valid unqualified install receipt required')
        manifest=installed_manifest(work,'worker',receipt)
        from .hardware_profiles import light_manifest,light_settings,LIGHT_CONTEXTS
        light=light_manifest(manifest)
        host,gpu=target_gpu(work,light=True) if light else target_gpu(work);host_id=fingerprint(host,gpu)
        if light and receipt.get('gpu_uuid')!=gpu:raise ContractError('light installation GPU identity changed; rerun setup')
        from .worker_tuning import validate_worker_settings
        if worker_settings is None:worker_settings={Profile.parse(r).id:light_settings(host['logical_cpus']) for r in profiles} if light else {}
        elif not isinstance(worker_settings,dict) or set(worker_settings)!={Profile.parse(record).id for record in profiles}:raise ContractError('worker tuning settings must cover all profiles')
        for record in profiles:
            p=Profile.parse(record);settings=worker_settings.get(p.id)
            if worker_settings:
                settings=validate_worker_settings(settings)
                if settings['threads']>host['logical_cpus']:raise ContractError('worker threads exceed detected logical CPUs')
                if (p.context not in LIGHT_CONTEXTS if light else p.context!=8192):raise ContractError('unsupported tuning context')
            if p.id!=Profile.parse(trial_profile(manifest,p.context,settings,None,host_id,p.record['peaks'],p.output)).id:
                raise ContractError('calibration profile is not bound to installed artifacts and host')
        if worker_settings:
            base=worker_settings[baseline_id]
            changed={k for row in worker_settings.values() for k in base if row[k]!=base[k]}
            if len(changed)>1 or (changed and len({r['context'] for r in profiles})!=1):raise ContractError('worker tuning must vary only one parameter')
        def trial(p,state,remaining):
            from .hardware import snapshot
            s=snapshot(work);peak=p.peak('cold');preflight(s,gpu,peak['ram'],peak['vram'],peak['commit'],**({'light':True} if light else {}))
            if remaining<40:raise ContractError('insufficient calibration deadline for startup and cleanup')
            from .calibration_measurements import GlobalEvidence
            collector=None
            def record_sample(kind,sample):
                nonlocal collector
                if kind=='baseline':collector=GlobalEvidence(p,sample)
                elif collector is None:raise ContractError('calibration baseline missing')
                else:collector.observe(sample)
            result=run_windows(work/'artifacts',manifest,state,p.record,gpu,'sk-alie-lab-'+secrets.token_urlsafe(32),p.context,worker_settings.get(p.id),
                               calibration_exercise=exercise,calibration_timeout=min(remaining-35,900),calibration_evidence=record_sample)
            if collector is None:raise ContractError('calibration resource evidence missing')
            return {'profile_id':p.id,'measurements':result,'cleanup_verified':True,'environment':'windows_lab','resource_evidence':collector.report()}
        report=execute(profiles,baseline_id,output,trial,deadline_seconds=deadline_seconds)
        if report['completed'] and worker_settings:
            atomic_write(Path(output)/'recommended.worker-settings.json',canonical(worker_settings[report['recommended_profile']]))
        return report


def installed_profiles(work, reviewed, contexts=None, output=None):
    """Build immutable lab profile records from reviewed ceilings and real host identity.
    This performs no model loading or qualification and never guesses missing peaks.
    """
    from .install import installed_manifest,target_gpu
    from .lab_monitor import fingerprint
    from .lab_deploy import trial_profile
    work=Path(work).absolute()
    from .runtime_retirement import require_active_installation
    require_active_installation(work)
    if safe_relative(work,'bootstrap.pending').exists():raise ContractError('installation incomplete')
    receipt=read_json(safe_relative(work,'install.json'))
    if receipt.get('status')!='installed_unqualified' or receipt.get('production_approved') is not False or receipt.get('runtime_start_authorized') is not False:
        raise ContractError('valid unqualified install receipt required')
    manifest=installed_manifest(work,'worker',receipt)
    from .hardware_profiles import light_manifest,light_settings,LIGHT_CONTEXTS
    light=light_manifest(manifest)
    from .hardware_profiles import LEGACY_CONTEXTS
    if contexts is None:contexts=(1024,2048,4096) if light else (8192,16384)
    allowed=LIGHT_CONTEXTS if light else LEGACY_CONTEXTS
    if not isinstance(contexts,(list,tuple)) or not 1<=len(contexts)<=3 or any(type(c) is not int or c not in allowed for c in contexts) or len(set(contexts))!=len(contexts) or (not light and 8192 not in contexts):
        raise ContractError('invalid worker calibration context tiers')
    if output is None:output=1024 if (not light or max(contexts)>=8192) else 512
    integer(output,1,1024 if (light and max(contexts)>=8192) else (512 if light else 4096))
    if not isinstance(reviewed,dict) or set(reviewed)!={str(c) for c in contexts}:
        raise ContractError('reviewed ceilings required for every context tier')
    host,gpu=target_gpu(work,light=True) if light else target_gpu(work);host_id=fingerprint(host,gpu)
    if light and receipt.get('gpu_uuid')!=gpu:raise ContractError('light installation GPU identity changed; rerun setup')
    settings=light_settings(host['logical_cpus']) if light else None
    records=[trial_profile(manifest,c,settings,None,host_id,reviewed[str(c)],output) for c in sorted(contexts)]
    # Do not generate a plan that the execution boundary will reject.
    for record in records:
        p=Profile.parse(record)
        if any(p.peak(phase)[k]<=0 for phase in ('cold','warm','decode') for k in ('ram','vram','commit')):raise ContractError('positive reviewed resource ceilings required')
    return {'profiles':records,'baseline':Profile.parse(records[0]).id,'runtime_start_authorized':False,'production_approved':False}


def _snapshot_headroom(hardware_snapshot, *, gpu_uuid=None, cpu_only=False):
    if not isinstance(hardware_snapshot, dict):
        raise ContractError('invalid hardware snapshot')
    ram_avail = hardware_snapshot.get('ram_available')
    if ram_avail is None and isinstance(hardware_snapshot.get('ram_available_bytes'), dict):
        ram_avail = hardware_snapshot['ram_available_bytes'].get('value')
    commit_avail = hardware_snapshot.get('commit_available')
    if commit_avail is None and isinstance(hardware_snapshot.get('commit_available_bytes'), dict):
        commit_avail = hardware_snapshot['commit_available_bytes'].get('value')
    vram_free = None
    driver = None
    if not cpu_only:
        gpus = hardware_snapshot.get('gpus') or []
        if gpu_uuid is not None:
            matches = [g for g in gpus if isinstance(g, dict) and g.get('uuid') == gpu_uuid]
            if len(matches) == 1:
                vram_free = matches[0].get('vram_free')
                driver = matches[0].get('driver')
        elif len(gpus) == 1 and isinstance(gpus[0], dict):
            vram_free = gpus[0].get('vram_free')
            driver = gpus[0].get('driver')
    return {'ram': ram_avail, 'vram': vram_free, 'commit': commit_avail, 'driver': driver}


def select_conservative_candidate(profiles, hardware_snapshot, *, gpu_uuid=None, cpu_only=False):
    """Inspect hardware/resources and select the most conservative safe reviewed candidate."""
    from .governor import RESERVE
    if not isinstance(profiles, list) or not profiles:
        raise ContractError('invalid calibration profiles')
    parsed = [p if isinstance(p, Profile) else Profile.parse(p) for p in profiles]
    headroom = _snapshot_headroom(hardware_snapshot, gpu_uuid=gpu_uuid, cpu_only=cpu_only)
    safe = []
    rejected = []
    for p in parsed:
        reasons = []
        if any(p.peak(phase)[k] <= 0 for phase in ('cold', 'warm', 'decode') for k in ('ram', 'vram', 'commit')):
            reasons.append('non_positive_peaks')
        cold = p.peak('cold')
        if headroom['ram'] is None or integer(headroom['ram']) < cold['ram'] + RESERVE['ram']:
            reasons.append('insufficient_ram_headroom')
        if headroom['commit'] is not None and integer(headroom['commit']) < cold['commit'] + RESERVE['commit']:
            reasons.append('insufficient_commit_headroom')
        if not cpu_only:
            if headroom['vram'] is None:
                reasons.append('gpu_vram_unavailable')
            elif integer(headroom['vram']) < cold['vram'] + RESERVE['vram']:
                reasons.append('insufficient_vram_headroom')
        if reasons:
            rejected.append({'profile_id': p.id, 'context': p.context, 'reasons': reasons})
        else:
            safe.append(p)
    safe.sort(key=lambda p: (p.context, p.peak('cold')['vram'], p.peak('cold')['ram'], p.id))
    if not safe:
        raise ContractError('no safe reviewed calibration candidate')
    return {'selected': safe[0], 'ordered': safe, 'rejected': rejected, 'headroom': headroom}


def auto_calibrate(profiles, hardware_snapshot, output, measure_hook, *, settings_map=None,
                   driver_version=None, cpu_only=False, gpu_uuid=None,
                   deadline_seconds=1800, clock=time.monotonic):
    """Phase 2.4 automatic safe resource calibration with bounded measurements and profile invalidation."""
    from .calibration_measurements import (
        validate_prompt_and_generation,
        evaluate_stability_and_reserves,
        profile_invalidation_fingerprint,
        validate_report,
    )
    integer(deadline_seconds, 1, 7200)
    if not callable(measure_hook):
        raise ContractError('measure_hook callable required')
    selection = select_conservative_candidate(profiles, hardware_snapshot, gpu_uuid=gpu_uuid, cpu_only=cpu_only)
    ordered = selection['ordered']
    rejected = list(selection['rejected'])
    headroom = selection['headroom']
    if driver_version is None:
        driver_version = headroom.get('driver')
    out = Path(output).absolute()
    for p in (out, *out.parents):
        reject_link(p)
    out.mkdir(parents=True, exist_ok=False, mode=0o700)
    evidence_dir = out / 'evidence'
    evidence_dir.mkdir(mode=0o700)
    start = clock()
    passed_trials = []
    for p in ordered:
        remaining = deadline_seconds - (clock() - start)
        if remaining <= 0:
            rejected.append({'profile_id': p.id, 'context': p.context, 'reasons': ['calibration_deadline_exceeded']})
            break
        trial_dir = out / f'trial-{p.id}'
        try:
            result = measure_hook(p, trial_dir, remaining)
            if not isinstance(result, dict):
                raise ContractError('invalid measurement result')
            if result.get('profile_id') != p.id:
                raise ContractError('calibration profile identity mismatch')
            cleanup_ok = result.get('cleanup_verified') is True
            metrics = validate_prompt_and_generation(result.get('measurements'), p.context, p.output)
            phase_peaks = {
                k: max(p.peak(ph)[k] for ph in ('cold', 'warm', 'decode'))
                for k in ('ram', 'vram', 'commit')
            }
            if 'resource_evidence' in result:
                ev_hash = validate_report(result['resource_evidence'], p)
                obs_min = result['resource_evidence']['minimum_available_bytes']
                obs_base = result['resource_evidence']['baseline_bytes']
            else:
                obs_min = result.get('observed_min_bytes') or {}
                obs_base = result.get('baseline_bytes') or {}
                ev_hash = digest({'baseline': obs_base, 'minimum': obs_min})
            stability = evaluate_stability_and_reserves(
                obs_min,
                obs_base,
                reviewed_peaks=phase_peaks,
                errors=result.get('errors', 0),
                ooms=result.get('ooms', 0),
                cleanup_verified=cleanup_ok,
                cpu_only=cpu_only,
            )
            if not stability['stable']:
                raise ContractError('unstable or unsafe candidate: ' + ','.join(stability['reasons']))
            row = {
                'profile_id': p.id,
                'context': p.context,
                'metrics': metrics,
                'stability': stability,
                'observed_resources': {'baseline_bytes': obs_base, 'minimum_bytes': obs_min},
                'evidence_hash': ev_hash,
                'environment': result.get('environment', 'controlled_fixture'),
            }
            atomic_write(evidence_dir / f'{p.id}.json', canonical(row))
            passed_trials.append((p, row))
        except (ContractError, KeyError, TypeError, ValueError) as e:
            rej = {'profile_id': p.id, 'context': p.context, 'reasons': [str(e)[:200]]}
            rejected.append(rej)
            atomic_write(evidence_dir / f'rejected-{p.id}.json', canonical(rej))
    if not passed_trials:
        summary = {
            'schema': 1,
            'mode': 'LAB_ONLY',
            'completed': False,
            'recommended_profile': None,
            'passed_count': 0,
            'rejected_candidates': rejected,
            'production_approved': False,
            'runtime_start_authorized': False,
        }
        atomic_write(out / 'summary.json', canonical(summary))
        return summary
    winner_p, winner_row = min(
        passed_trials,
        key=lambda item: (
            -item[1]['metrics']['median_gen_tps'],
            -item[1]['metrics']['median_prompt_tps'],
            item[1]['metrics']['median_ttft_s'],
            item[0].context,
            item[0].id,
        ),
    )
    chosen_settings = (settings_map or {}).get(winner_p.id, {})
    fp = profile_invalidation_fingerprint(
        hardware_id=winner_p.host_hash,
        driver_version=driver_version,
        model_hash=winner_p.record['model_hash'],
        runtime_hash=winner_p.record['runtime_hash'],
        settings=chosen_settings,
    )
    cal_profile = {
        'schema': 1,
        'mode': 'LAB_ONLY',
        'profile_id': winner_p.id,
        'profile': winner_p.record,
        'settings': chosen_settings,
        'fingerprint': fp,
        'invalidation_keys': {
            'hardware_id': winner_p.host_hash,
            'driver_version': driver_version,
            'model_hash': winner_p.record['model_hash'],
            'runtime_hash': winner_p.record['runtime_hash'],
            'settings': chosen_settings,
        },
        'metrics': winner_row['metrics'],
        'observed_resources': winner_row['observed_resources'],
        'stability': winner_row['stability'],
        'evidence_hash': winner_row['evidence_hash'],
        'production_approved': False,
        'runtime_start_authorized': False,
    }
    atomic_write(out / 'calibration_profile.json', canonical(cal_profile))
    summary = {
        'schema': 1,
        'mode': 'LAB_ONLY',
        'completed': True,
        'recommended_profile': winner_p.id,
        'calibration_profile': cal_profile,
        'passed_count': len(passed_trials),
        'rejected_candidates': rejected,
        'production_approved': False,
        'runtime_start_authorized': False,
    }
    atomic_write(out / 'summary.json', canonical(summary))
    return summary


def validate_calibration_profile(calibration_profile, *, hardware_id, driver_version,
                                 model_hash, runtime_hash, settings=None):
    """Verify a calibration profile has not been invalidated by hardware/driver/model/runtime/settings changes."""
    from .calibration_measurements import check_profile_invalidation
    return check_profile_invalidation(
        calibration_profile,
        hardware_id=hardware_id,
        driver_version=driver_version,
        model_hash=model_hash,
        runtime_hash=runtime_hash,
        settings=settings,
    )


TUNABLE_AXES = ('gpu_layers', 'threads', 'kv', 'flash', 'mmap', 'batch', 'ubatch', 'context', 'residency')


def validate_tuning_config(config, *, logical_cpus=None):
    """Validate bounded Phase 2.5 tuning parameters."""
    from .hardware_profiles import CONTEXTS
    exact(config, ('schema', 'gpu_layers', 'threads', 'batch', 'ubatch', 'context', 'kv', 'flash', 'mmap', 'residency'))
    integer(config['schema'], 1, 1)
    integer(config['gpu_layers'], 0, 99)
    max_threads = integer(logical_cpus, 1, 1024) if logical_cpus is not None else 64
    integer(config['threads'], 1, min(64, max_threads))
    batch = integer(config['batch'], 128, 2048)
    ubatch = integer(config['ubatch'], 64, batch)
    if batch % 64 or ubatch % 64:
        raise ContractError('batch and ubatch must be multiples of 64')
    ctx = integer(config['context'], 1024, 32768)
    if ctx not in CONTEXTS:
        raise ContractError('unsupported tuning context tier')
    if config['kv'] not in ('q8_0', 'f16', 'q4_0'):
        raise ContractError('unsupported KV cache precision')
    if config['flash'] not in ('auto', 'on', 'off'):
        raise ContractError('unsupported flash attention setting')
    if type(config['mmap']) is not bool:
        raise ContractError('mmap must be boolean')
    if config['residency'] not in ('warm', 'cold', 'evict_on_idle'):
        raise ContractError('unsupported residency policy')
    return dict(config)


def _dominates(a, b):
    """Return True if candidate a Pareto-dominates candidate b."""
    # Maximize headroom, prompt_tps, gen_tps; minimize ttft_s, load_time_s.
    ge_all = (
        a['memory_headroom_bytes'] >= b['memory_headroom_bytes']
        and a['prompt_tps'] >= b['prompt_tps']
        and a['gen_tps'] >= b['gen_tps']
        and a['ttft_s'] <= b['ttft_s']
        and a['load_time_s'] <= b['load_time_s']
    )
    gt_one = (
        a['memory_headroom_bytes'] > b['memory_headroom_bytes']
        or a['prompt_tps'] > b['prompt_tps']
        or a['gen_tps'] > b['gen_tps']
        or a['ttft_s'] < b['ttft_s']
        or a['load_time_s'] < b['load_time_s']
    )
    return ge_all and gt_one


def pareto_rank(evaluated):
    """Filter to correct & stable candidates and compute deterministic Pareto fronts."""
    eligible = [
        dict(row) for row in evaluated
        if row.get('correctness_ok') is True and row.get('stability_ok') is True
    ]
    remaining = list(eligible)
    ranked = []
    front = 1
    while remaining:
        non_dominated = []
        dominated = []
        for cand in remaining:
            if any(_dominates(other, cand) for other in remaining if other is not cand):
                dominated.append(cand)
            else:
                non_dominated.append(cand)
        for cand in non_dominated:
            cand['pareto_front'] = front
            ranked.append(cand)
        remaining = dominated
        front += 1
    ranked.sort(key=lambda r: (
        r['pareto_front'],
        -r['gen_tps'],
        -r['prompt_tps'],
        r['ttft_s'],
        -r['memory_headroom_bytes'],
        r['load_time_s'],
        r['config_hash'],
    ))
    return ranked


def optimize_parameters(base_config, search_axes, evaluate_fn, *, host_resources=None,
                        estimate_memory_fn=None, max_trials=24, deadline_seconds=600,
                        clock=time.monotonic):
    """Phase 2.5 bounded deterministic parameter optimization with progressive search, pruning, and Pareto ranking."""
    from .governor import RESERVE
    integer(max_trials, 1, 64)
    integer(deadline_seconds, 1, 3600)
    if not callable(evaluate_fn):
        raise ContractError('evaluate_fn callable required')
    if not isinstance(search_axes, dict) or not search_axes:
        raise ContractError('search_axes mapping required')
    logical_cpus = host_resources.get('logical_cpus') if isinstance(host_resources, dict) else None
    anchor = validate_tuning_config(base_config, logical_cpus=logical_cpus)
    start = clock()
    seen = set()
    evaluated = []
    pruned = []
    rejected = []
    trials_run = 0

    def _try_candidate(cfg):
        nonlocal trials_run
        cfg_hash = digest(cfg)
        if cfg_hash in seen:
            return
        seen.add(cfg_hash)
        try:
            validated = validate_tuning_config(cfg, logical_cpus=logical_cpus)
        except ContractError as e:
            pruned.append({'config_hash': cfg_hash, 'config': cfg, 'reason': str(e)})
            return
        if estimate_memory_fn is not None and isinstance(host_resources, dict):
            est = estimate_memory_fn(validated)
            for k in ('ram', 'vram', 'commit'):
                avail_key = {'ram': 'ram_available', 'vram': 'vram_free', 'commit': 'commit_available'}[k]
                if k in est and host_resources.get(avail_key) is not None:
                    if integer(est[k]) + RESERVE[k] > integer(host_resources[avail_key]):
                        pruned.append({'config_hash': cfg_hash, 'config': validated, 'reason': f'pruned_memory_{k}'})
                        return
        remaining = deadline_seconds - (clock() - start)
        if trials_run >= max_trials or remaining <= 0:
            pruned.append({'config_hash': cfg_hash, 'config': validated, 'reason': 'budget_or_deadline_exhausted'})
            return
        trials_run += 1
        res = evaluate_fn(validated, remaining)
        row = {
            'config_hash': cfg_hash,
            'config': validated,
            'correctness_ok': bool(res.get('correctness_ok')),
            'stability_ok': bool(res.get('stability_ok')),
            'memory_headroom_bytes': integer(res.get('memory_headroom_bytes', 0)),
            'prompt_tps': number(res.get('prompt_tps', 0.0), 0.0, 1e9),
            'gen_tps': number(res.get('gen_tps', 0.0), 0.0, 1e9),
            'ttft_s': number(res.get('ttft_s', 1e6), 1e-6, 1e6),
            'load_time_s': number(res.get('load_time_s', 0.0), 0.0, 1e6),
        }
        if not row['correctness_ok'] or not row['stability_ok']:
            rejected.append({
                'config_hash': cfg_hash,
                'config': validated,
                'reason': res.get('reason', 'correctness_or_stability_failed'),
            })
        else:
            evaluated.append(row)

    _try_candidate(anchor)
    for axis in TUNABLE_AXES:
        if axis not in search_axes:
            continue
        values = search_axes[axis]
        if not isinstance(values, (list, tuple)):
            raise ContractError(f'invalid search values for {axis}')
        for val in values:
            if trials_run >= max_trials or (clock() - start) >= deadline_seconds:
                break
            cand = dict(anchor)
            cand[axis] = val
            _try_candidate(cand)
        ranked_so_far = pareto_rank(evaluated)
        if ranked_so_far:
            anchor = dict(ranked_so_far[0]['config'])

    ranked = pareto_rank(evaluated)
    frontier = [r for r in ranked if r['pareto_front'] == 1]
    return {
        'schema': 1,
        'mode': 'LAB_ONLY',
        'best_config': ranked[0]['config'] if ranked else None,
        'pareto_frontier': frontier,
        'ranked': ranked,
        'pruned': pruned,
        'rejected': rejected,
        'trials_run': trials_run,
        'production_approved': False,
        'runtime_start_authorized': False,
    }
