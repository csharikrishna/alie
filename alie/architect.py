"""M3 candidate identities and offline, one-variable-at-a-time tuning plans.
No commands executed, no auto downloads and no permission to activate a runtime.
"""
from pathlib import Path
from .artifacts import verify_artifacts
from .common import ContractError, digest
from .profiles import integer, number, exact

# Publisher pointer SHA-256 + byte size, observed 2026-12-13. Candidate pins:
# revision-specific pointer retrieval and actual downloads still need M0 verification.
CATALOG = {
    'qwen4-iq4xs': {
        'source': 'https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF',
        'revision': '9bf175881f7277a5721b020e78d42b0983b07cb1',
        'lineage': 'Qwen/Qwen4-35B-A3B', 'quantization': 'UD-IQ4_XS',
        'license': 'Apache-2.0 (publisher label; review required)',
        'files': [
            {'path': 'UD-IQ4_XS/Qwen4-35B-A3B-UD-IQ4_XS-00001-of-00002.gguf', 'bytes': 20516282464, 'sha256': '9ac1d6d207656af457571f7acd06896f0af1a71c40cd14ea1c99d2c1d2bd1832'},
            {'path': 'UD-IQ4_XS/Qwen4-35B-A3B-UD-IQ4_XS-00002-of-00002.gguf', 'bytes': 11520258240, 'sha256': '419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4'},
        ],
    },
    'qwen4-iq3xxs': {
        'source': 'https://huggingface.co/unsloth/Qwen4-35B-A3B-GGUF',
        'revision': '9bf175881f7277a5721b020e78d42b0983b07cb1',
        'lineage': 'Qwen/Qwen4-35B-A3B', 'quantization': 'UD-IQ3_XXS',
        'license': 'Apache-2.0 (publisher label; review required)',
        'files': [
            {'path': 'UD-IQ3_XXS/Qwen4-35B-A3B-UD-IQ3_XXS-00001-of-00002.gguf', 'bytes': 17214963808, 'sha256': 'baf836c679dd4613b4a91948a70e9aa7ca7ce4f5195083f9e46b60b6c0cd9f30'},
            {'path': 'UD-IQ3_XXS/Qwen4-35B-A3B-UD-IQ3_XXS-00002-of-00002.gguf', 'bytes': 11520258240, 'sha256': '419b93856e79a6f2338160d98d3b6b75042c57786af92c3010405b7b808dc4b4'},
        ],
    },
    'ornith35-q4km': {
        'source': 'https://huggingface.co/ornith-ai/Ornith-1.5-35B-A3B-GGUF',
        'revision': '12393612fd4f730ff5aadc23e9b8f9648aa49ceb',
        'lineage': 'ornith-ai/Ornith-1.5-35B-A3B', 'quantization': 'Q4_K_M',
        'license': 'MIT (publisher label; review required)',
        'files': [{'path': 'Ornith-1.5-35B-Q4_K_M.gguf', 'bytes': 21713463040, 'sha256': '42739874cc2ccfdb8523b23fbe52e29b2a7555c8176737ca9ca0b5d59859d41f'}],
    },
}


def candidate(name):
    from copy import deepcopy
    if name not in CATALOG:
        raise ContractError('unknown candidate; independent manifest audit required')
    return deepcopy(CATALOG[name])


def verify_candidate(name, root: Path):
    data = candidate(name)
    verify_artifacts(root, data['files'], gguf=True)
    return {'candidate': name, 'catalog_hash': digest(data), 'bytes': sum(x['bytes'] for x in data['files']),
            'artifact_identity_pass': True, 'production_approved': False,
            'revision_pointer_reverification_required': True}


def identity_matches(name, manifest):
    data = candidate(name)
    return all(manifest.get(k) == data[k] for k in ('source', 'revision', 'lineage', 'quantization', 'files'))


# Settings describe controlled lab experiments, not approved command lines.
SETTINGS = ('context', 'cache_mib', 'cpu_share', 'kv', 'io', 'lazy', 'speculation')
BASE = {'context': 8192, 'cache_mib': 0, 'cpu_share': 0, 'kv': 'q8_0',
        'io': 'auto', 'lazy': 'auto', 'speculation': False}


def validate_settings(s):
    exact(s, SETTINGS)
    if type(s['context']) is not int or s['context'] not in (8192, 16384, 32768):
        raise ContractError('M3 context must be 8K, 16K or 32K')
    integer(s['cache_mib'], 0, 8192)
    if s['cache_mib'] % 256:
        raise ContractError('cache size must align to 256 MiB')
    if number(s['cpu_share'], 0, 1) not in (0, .5, .95):
        raise ContractError('unsupported CPU share trial')
    if not s['cache_mib'] and s['cpu_share']:
        raise ContractError('CPU miss share requires enabled cache')
    if s['kv'] not in ('q8_0', 'f16', 'q4_0') or s['io'] not in ('auto', 'mmap', 'direct') or s['lazy'] not in ('auto', 'on') or type(s['speculation']) is not bool:
        raise ContractError('unsupported tuning setting')
    return dict(s)


def tuning_plan(name, stage, cache_cap_mib=0, anchor=None, anchor_result_hash=None):
    """One variable per candidate. Later stages require a prior measured result reference.
    A result hash is a reference, NOT proof of a passed physical measurement.
    """
    from .common import require_sha
    data = candidate(name)
    integer(cache_cap_mib, 0, 8192)
    if stage == 'baseline':
        if anchor is not None or anchor_result_hash is not None:
            raise ContractError('baseline cannot have an anchor')
        trials = [dict(BASE)]
    else:
        require_sha(anchor_result_hash)
        anchor = validate_settings(anchor)
        if anchor['cache_mib'] > cache_cap_mib:
            raise ContractError('anchor exceeds measured cache cap')
        if anchor['speculation']:
            raise ContractError('speculative anchor not permitted for ordinary decode trials')
        if stage == 'cache':
            # Keep CPU share at zero while testing cache sizes.
            if anchor['cpu_share'] != 0:
                raise ContractError('cache sweep requires zero CPU share')
            choices = [x for x in (0, 512, 1024, 2048, 4096, 6144, 8192) if x <= cache_cap_mib]
            trials = [dict(anchor, cache_mib=x) for x in choices]
        elif stage == 'cpu-share':
            if not anchor['cache_mib']:
                raise ContractError('qualify a nonzero cache before CPU share sweep')
            trials = [dict(anchor, cpu_share=x) for x in (0, .5, .95)]
        elif stage == 'io':
            trials = [dict(anchor, io=x) for x in ('auto', 'mmap', 'direct')]
        elif stage == 'lazy':
            trials = [dict(anchor, lazy=x) for x in ('auto', 'on')]
        elif stage == 'kv':
            trials = [dict(anchor, kv=x) for x in ('q8_0', 'f16', 'q4_0')]
        elif stage == 'context':
            if anchor['context'] != 8192:
                raise ContractError('context expansion starts from qualified 8K anchor')
            trials = [dict(anchor, context=x) for x in (8192, 16384, 32768)]
        elif stage == 'speculation':
            trials = [dict(anchor, speculation=x) for x in (False, True)]
        else:
            raise ContractError('unknown tuning stage')
    trials = [validate_settings(x) for x in trials]
    result = {'schema': 1, 'candidate': name, 'catalog_hash': digest(data), 'stage': stage,
              'anchor_result_hash': anchor_result_hash, 'cache_cap_mib': cache_cap_mib,
              'trials': [{'settings': t, 'trial_id': digest({'candidate': digest(data), 'settings': t}),
                          'required_checks': ['source_and_capabilities', 'artifact_identity', 'preflight', 'populated_context', 'tool_parity', 'memory_trace', 'coding_fixtures', 'cleanup']}
                         for t in trials],
              'runtime_start_authorized': False,
              'notes': ['Use verified native runtime features only; stock pinned tag does not document Windows direct SSD expert streaming.',
                        'Direct I/O, lazy loading and speculation require a separate pinned feature/correctness audit.',
                        'Cache cap is operator-supplied from measured headroom, not inferred from model size.']}
    return dict(result, plan_id=digest(result))


_ARCHITECT_TIERS = frozenset({'Performance', 'Advanced', 'Extended'})


def architect_qualified(hardware_classification):
    """Determine whether hardware qualifies for local-architect without requiring it.

    GTX 1650 (UltraLight, 4 GB VRAM) and CPU-only hosts use worker-only execution
    and never require local-architect.
    """
    if not isinstance(hardware_classification, dict):
        raise ContractError('hardware classification dict required')
    tier = hardware_classification.get('primary_tier', 'Unsupported')
    backend = hardware_classification.get('backend', 'none')
    probe_errors = hardware_classification.get('gpu_probe_errors') or []
    if backend != 'cuda' or probe_errors or tier not in _ARCHITECT_TIERS:
        return {
            'schema': 1,
            'qualified': False,
            'architect_required': False,
            'recommended_mode': 'worker_only',
            'primary_tier': tier,
            'backend': backend,
            'reason': f'{tier} ({backend}) uses worker-only execution; local-architect not required or qualified',
            'production_approved': False,
        }
    return {
        'schema': 1,
        'qualified': True,
        'architect_required': False,
        'recommended_mode': 'conditional_dual',
        'primary_tier': tier,
        'backend': backend,
        'reason': f'{tier} CUDA tier meets minimum class for conditional architect escalation',
        'production_approved': False,
    }


def can_run_architect(snapshot):
    """Evaluate architect qualification directly from a hardware telemetry snapshot."""
    from .hardware_profiles import classify_hardware
    return architect_qualified(classify_hardware(snapshot))
