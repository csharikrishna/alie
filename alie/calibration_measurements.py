"""Bounded observed global resource evidence; never a WDDM or admission certificate."""
from .common import ContractError, digest
from .profiles import integer, number
from .governor import RESERVE

GLOBAL = ('ram', 'vram', 'commit')
MAX_SAMPLES = 20000
MAX_SAMPLE_GAP = 5.0


class GlobalEvidence:
    def __init__(self, profile, baseline):
        profile.validate()
        self.profile = profile
        self.baseline = self._validate(baseline)
        if any(self.baseline[k]<RESERVE[k] for k in GLOBAL):raise ContractError('calibration baseline reserve breach')
        self.minimum = {k: self.baseline[k] for k in GLOBAL}
        self.last = self.baseline['t']
        self.count = 0
        self.max_gap = 0.0

    def _validate(self, sample):
        if not isinstance(sample, dict) or sample.get('host_hash') != self.profile.host_hash:
            raise ContractError('calibration resource host mismatch')
        return {'t': number(sample.get('t')), **{k: integer(sample.get(k)) for k in GLOBAL}}

    def observe(self, sample):
        row = self._validate(sample)
        if self.count >= MAX_SAMPLES or row['t'] <= self.last or row['t']-self.last>MAX_SAMPLE_GAP:
            raise ContractError('calibration sample count or time invalid')
        self.max_gap = max(self.max_gap, row['t'] - self.last)
        self.last = row['t']
        self.count += 1
        for k in GLOBAL:
            self.minimum[k] = min(self.minimum[k], row[k])
            if row[k] < RESERVE[k]:
                raise ContractError('calibration observed reserve breach')

    def report(self):
        if not self.count:
            raise ContractError('no calibration resource samples')
        # Global deltas include unrelated activity and can miss transient peaks.
        # They can flag an underestimated ceiling, but cannot justify reducing it.
        phases=[self.profile.peak(p) for p in ('cold','warm','decode')]
        peaks = {k: max(p[k] for p in phases) for k in GLOBAL}
        decline = {k: self.baseline[k] - self.minimum[k] for k in GLOBAL}
        return {'schema': 1, 'profile_id': self.profile.id, 'source': 'global_available_memory',
                'samples': self.count, 'max_sample_gap_s': self.max_gap,
                'baseline_bytes': {k: self.baseline[k] for k in GLOBAL},
                'minimum_available_bytes': dict(self.minimum), 'observed_decline_bytes': decline,
                'reviewed_ceiling_exceeded': [k for k in GLOBAL if decline[k] > peaks[k]],
                'wddm_budget_bytes': None, 'runtime_start_authorized': False,
                'production_approved': False}


def validate_report(report, profile):
    from .profiles import exact
    exact(report, ('schema','profile_id','source','samples','max_sample_gap_s','baseline_bytes',
                   'minimum_available_bytes','observed_decline_bytes','reviewed_ceiling_exceeded',
                   'wddm_budget_bytes','runtime_start_authorized','production_approved'))
    if (type(report['schema']) is not int or report['schema'] != 1 or report['profile_id'] != profile.id
            or report['source'] != 'global_available_memory' or report['wddm_budget_bytes'] is not None
            or report['runtime_start_authorized'] is not False or report['production_approved'] is not False):
        raise ContractError('invalid calibration resource evidence identity')
    integer(report['samples'], 1, MAX_SAMPLES);number(report['max_sample_gap_s'], .000001, MAX_SAMPLE_GAP)
    for key in ('baseline_bytes','minimum_available_bytes','observed_decline_bytes'):
        exact(report[key],GLOBAL)
        for v in report[key].values():integer(v)
    exceeded=[]
    for k in GLOBAL:
        minimum=report['minimum_available_bytes'][k]
        if minimum<RESERVE[k] or report['baseline_bytes'][k]-minimum!=report['observed_decline_bytes'][k]:
            raise ContractError('invalid observed memory decline or reserve breach')
        if report['observed_decline_bytes'][k]>max(profile.peak(p)[k] for p in ('cold','warm','decode')):exceeded.append(k)
    if report['reviewed_ceiling_exceeded']!=exceeded:raise ContractError('inconsistent resource ceiling evidence')
    if exceeded:raise ContractError('observed global decline exceeds reviewed ceiling; review required')
    return digest(report)


def profile_invalidation_fingerprint(*, hardware_id, driver_version, model_hash, runtime_hash, settings):
    """Compute a deterministic fingerprint binding a calibration profile to host/driver/model/runtime/settings."""
    if not isinstance(hardware_id, str) or not hardware_id.strip():
        raise ContractError('hardware_id required for calibration fingerprint')
    if driver_version is not None and (not isinstance(driver_version, str) or not driver_version.strip()):
        raise ContractError('invalid driver_version for calibration fingerprint')
    if not isinstance(model_hash, str) or not model_hash.strip():
        raise ContractError('model_hash required for calibration fingerprint')
    if not isinstance(runtime_hash, str) or not runtime_hash.strip():
        raise ContractError('runtime_hash required for calibration fingerprint')
    return digest({
        'schema': 1,
        'hardware_id': hardware_id,
        'driver_version': driver_version,
        'model_hash': model_hash,
        'runtime_hash': runtime_hash,
        'settings': settings if settings is not None else {},
    })


def validate_prompt_and_generation(rows, context_limit, output_limit):
    """Validate bounded prompt-processing and generation measurements."""
    if not isinstance(rows, list) or not rows:
        raise ContractError('at least one calibration measurement required')
    integer(context_limit, 1, 1048576)
    integer(output_limit, 1, context_limit)
    prompt_rates = []
    gen_rates = []
    ttfts = []
    load_times = []
    total_prompt = 0
    total_completion = 0
    for i, row in enumerate(rows):
        if not isinstance(row, dict):
            raise ContractError('invalid measurement row')
        if row.get('case') != i or type(row.get('case')) is not int:
            raise ContractError('calibration measurement order mismatch')
        elapsed = number(row.get('elapsed_s'), 1e-6, 600)
        prompt = integer(row.get('prompt_tokens'), 1, context_limit)
        completion = integer(row.get('completion_tokens'), 1, output_limit)
        if prompt + completion > context_limit:
            raise ContractError('calibration context overflow')
        ttft = number(row['ttft_s'], 1e-6, elapsed) if 'ttft_s' in row and row['ttft_s'] is not None else elapsed
        load_s = number(row['load_time_s'], 0.0, 600) if 'load_time_s' in row and row['load_time_s'] is not None else 0.0
        prompt_tps = number(row['prompt_tps'], 1e-6, 1e9) if 'prompt_tps' in row and row['prompt_tps'] is not None else (prompt / ttft)
        gen_time = max(1e-6, elapsed - ttft) if ttft < elapsed else elapsed
        gen_tps = number(row['gen_tps'], 1e-6, 1e9) if 'gen_tps' in row and row['gen_tps'] is not None else (completion / gen_time)
        prompt_rates.append(prompt_tps)
        gen_rates.append(gen_tps)
        ttfts.append(ttft)
        load_times.append(load_s)
        total_prompt += prompt
        total_completion += completion
    import statistics
    return {
        'cases': len(rows),
        'total_prompt_tokens': total_prompt,
        'total_completion_tokens': total_completion,
        'median_prompt_tps': statistics.median(prompt_rates),
        'median_gen_tps': statistics.median(gen_rates),
        'median_ttft_s': statistics.median(ttfts),
        'max_load_time_s': max(load_times),
    }


def evaluate_stability_and_reserves(observed_min_bytes, baseline_bytes, reviewed_peaks=None, *,
                                    errors=0, ooms=0, cleanup_verified=False, cpu_only=False):
    """Evaluate resource reserve compliance, ceiling adherence, and run stability."""
    keys = ('ram', 'commit') if cpu_only else GLOBAL
    reasons = []
    if cleanup_verified is not True:
        reasons.append('cleanup_not_verified')
    if integer(errors, 0) > 0:
        reasons.append('runtime_errors_observed')
    if integer(ooms, 0) > 0:
        reasons.append('oom_observed')
    reserves_ok = True
    ceilings_ok = True
    observed_decline = {}
    for k in keys:
        base_v = integer(baseline_bytes.get(k)) if isinstance(baseline_bytes, dict) and k in baseline_bytes else None
        min_v = integer(observed_min_bytes.get(k)) if isinstance(observed_min_bytes, dict) and k in observed_min_bytes else None
        if base_v is None or min_v is None:
            reserves_ok = False
            reasons.append(f'missing_resource_{k}')
            continue
        if min_v < RESERVE[k]:
            reserves_ok = False
            reasons.append(f'reserve_breach_{k}')
        if min_v > base_v:
            reasons.append(f'invalid_decline_{k}')
            ceilings_ok = False
            continue
        decline = base_v - min_v
        observed_decline[k] = decline
        if reviewed_peaks is not None and k in reviewed_peaks:
            if decline > integer(reviewed_peaks[k]):
                ceilings_ok = False
                reasons.append(f'ceiling_exceeded_{k}')
    return {
        'stable': not reasons,
        'reserves_ok': reserves_ok,
        'ceilings_ok': ceilings_ok,
        'cleanup_verified': cleanup_verified is True,
        'observed_decline_bytes': observed_decline,
        'reasons': reasons,
    }


def check_profile_invalidation(calibration_profile, *, hardware_id, driver_version, model_hash, runtime_hash, settings):
    """Return invalidation status and exact reasons when hardware/driver/model/runtime/settings change."""
    if not isinstance(calibration_profile, dict):
        raise ContractError('invalid calibration profile')
    keys = calibration_profile.get('invalidation_keys')
    if not isinstance(keys, dict):
        return {'valid': False, 'reasons': ['missing_invalidation_keys']}
    reasons = []
    if keys.get('hardware_id') != hardware_id:
        reasons.append('hardware_changed')
    if keys.get('driver_version') != driver_version:
        reasons.append('driver_changed')
    if keys.get('model_hash') != model_hash:
        reasons.append('model_changed')
    if keys.get('runtime_hash') != runtime_hash:
        reasons.append('runtime_changed')
    if keys.get('settings') != (settings if settings is not None else {}):
        reasons.append('settings_changed')
    expected_fp = profile_invalidation_fingerprint(
        hardware_id=hardware_id,
        driver_version=driver_version,
        model_hash=model_hash,
        runtime_hash=runtime_hash,
        settings=settings,
    )
    if calibration_profile.get('fingerprint') != expected_fp:
        if 'fingerprint_mismatch' not in reasons:
            reasons.append('fingerprint_mismatch')
    return {'valid': not reasons, 'reasons': reasons, 'expected_fingerprint': expected_fp}
