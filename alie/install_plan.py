"""Read-only prerequisite plan using the existing reviewed model catalog."""
import platform
import shutil
from pathlib import Path
from .common import ContractError, safe_relative, reject_link
from .artifacts import verify_artifacts
from .model_fetch import model_record
from .install import GIB, CORE, _previous_receipt, _verified_runtime_stage, native_checkpoint_binding, target_gpu
from .common import read_json
from .lab_monitor import fingerprint


INSTALL_PROFILES = {
    'UltraLight': {
        'worker_model': 'qwen-coder-1.5b',
        'backend': 'cuda',
        'contexts': (1024, 2048, 4096),
        'allow_architect': False,
        'description': 'Low-VRAM (4 GB, SM75+) 1.5B worker with 1K-4K contexts',
    },
    'Balanced': {
        'worker_model': 'worker',
        'backend': 'cuda',
        'contexts': (8192, 16384),
        'allow_architect': False,
        'description': 'Balanced 9B worker with 8K-16K contexts',
    },
    'Performance': {
        'worker_model': 'worker',
        'backend': 'cuda',
        'contexts': (8192, 16384, 32768),
        'allow_architect': True,
        'description': 'Performance 9B worker (12+ GB VRAM / RTX 3060+) with 8K-32K contexts and optional architect',
    },
    'CPUOnly': {
        'worker_model': 'qwen-coder-1.5b',
        'backend': 'cpu',
        'contexts': (1024, 2048, 4096, 8192),
        'allow_architect': False,
        'description': 'Genuine CPU-only 1.5B worker with 1K-8K contexts (no GPU/CUDA required)',
    },
}


def detect_hardware_profile(snapshot=None, path=None):
    """Detect hardware capabilities and recommend an installation profile without hardcoding machine paths."""
    from .hardware import snapshot as collect_snapshot
    from .hardware_profiles import classify_hardware
    snap = collect_snapshot(path or Path.cwd()) if snapshot is None else snapshot
    hw = classify_hardware(snap)
    tier = hw.get('primary_tier', 'Unsupported')
    tier_map = {
        'Extended': 'Performance',
        'Advanced': 'Performance',
        'Performance': 'Performance',
        'Balanced': 'Balanced',
        'Lightweight': 'UltraLight',
        'UltraLight': 'UltraLight',
        'CPUOnly': 'CPUOnly',
    }
    recommended = tier_map.get(tier, 'Unsupported')
    return {
        'schema': 1,
        'recommended_profile': recommended,
        'primary_tier': tier,
        'backend': hw.get('backend', 'none'),
        'hardware_classification': hw,
        'requires_calibration': True,
        'production_approved': False,
        'runtime_start_authorized': False,
    }


def plan_setup(work, architect=None, *, offline=False, repo=None, native_bundle=None, native_bundle_digest=None,
               worker_model='worker', profile=None, knowledge=False, research=False, calibrate=False, zcode_config=False):
    from .hardware_profiles import LIGHT_MODEL
    if profile is not None:
        if profile not in INSTALL_PROFILES:
            raise ContractError(f'unsupported installation profile: {profile}')
        p_spec = INSTALL_PROFILES[profile]
        if worker_model == 'worker' and profile in ('UltraLight', 'CPUOnly'):
            worker_model = p_spec['worker_model']
        if architect and not p_spec['allow_architect']:
            raise ContractError(f'{profile} profile excludes architect candidates')
    if research and not knowledge:
        raise ContractError('research requires knowledge')
    cpu_only = profile == 'CPUOnly'
    if worker_model not in ('worker', LIGHT_MODEL):
        raise ContractError('unsupported worker model')
    light = worker_model == LIGHT_MODEL
    if light and not cpu_only and (architect or native_bundle):
        raise ContractError('light worker excludes architect and legacy native bundles')
    if cpu_only and (architect or native_bundle):
        raise ContractError('CPUOnly profile excludes architect and CUDA native bundles')
    if type(offline) is not bool:
        raise ContractError('invalid offline selection')
    if (native_bundle is None) != (native_bundle_digest is None):
        raise ContractError('provide both native bundle and independently trusted digest')
    work = Path(work).absolute()
    for part in (work, *work.parents):
        reject_link(part)
    if work.exists() and not work.is_dir():
        raise ContractError('installation path is not a directory')
    artifact = safe_relative(work, 'artifacts')
    models = []; pending = 0
    for name in (worker_model, *([architect] if architect else [])):
        data = model_record(name)
        for item in data['files']:
            path = safe_relative(artifact, item['path'])
            state = 'missing'
            if path.exists():
                try:
                    verify_artifacts(artifact, [item], gguf=False); state = 'verified'
                except (ContractError, OSError):
                    state = 'invalid'
            if state == 'missing':
                pending += item['bytes']
            models.append({'candidate': name, 'file': item['path'], 'bytes': item['bytes'], 'state': state})
    existing = next(p for p in (work, *work.parents) if p.exists())
    free = shutil.disk_usage(existing).free
    tools = {name: shutil.which(name) is not None for name in ('cmake', 'nvcc', 'go', 'git')}
    blockers = []
    from .runtime_retirement import MARKER
    if safe_relative(work, MARKER).exists():
        blockers.append('native runtime retired or retirement incomplete; restore explicitly')
    if platform.system() != 'Windows' or platform.machine().lower() not in ('amd64', 'x86_64'):
        blockers.append('native Windows x64 required')
    if light and not cpu_only and platform.system() == 'Windows':
        try:
            target_gpu(existing, light=True)
        except (ContractError, OSError, ValueError, KeyError):
            blockers.append('SM75 low-VRAM hardware telemetry unavailable or incompatible')
    native_reuse = {d: False for d in ('runtime', 'swap')}
    if repo is not None and work.is_dir() and platform.system() == 'Windows':
        try:
            receipt = _previous_receipt(work)
            if receipt:
                catalog = read_json(safe_relative(Path(repo), 'config/upstream-restored.json'))
                if receipt.get('worker_model', 'worker') != worker_model:
                    raise ContractError('worker selection changed')
                if not cpu_only:
                    host, gpu = target_gpu(work, light=True) if light else target_gpu(work)
                    host_id = fingerprint(host, gpu)
                    for directory, name, backend in (('runtime', CORE[0], 'cuda'), ('swap', CORE[1], 'cpu')):
                        stages = receipt['stages']; checkpoint = stages.get(directory + '_checkpoint'); intent = stages.get(directory + '_intent')
                        if checkpoint is not None and intent is not None and checkpoint != intent:
                            raise ContractError('native checkpoint and publication intent disagree')
                        row = checkpoint if checkpoint is not None else intent
                        if row is not None:
                            if row['binding'] != native_checkpoint_binding(host_id, catalog, name, backend, **({'cuda_arch': 75} if light and backend == 'cuda' else {})):
                                raise ContractError('native checkpoint identity changed')
                            if safe_relative(artifact, directory).exists():
                                _verified_runtime_stage(artifact, directory, row['files']); native_reuse[directory] = True
                            elif checkpoint is not None:
                                raise ContractError('completed native runtime missing')
                        elif safe_relative(artifact, directory).exists():
                            raise ContractError('native runtime missing publication intent')
        except (ContractError, OSError, KeyError, TypeError, ValueError):
            blockers.append('existing installation state requires review')
    imported = {}
    if native_bundle is not None:
        try:
            from .native_bundle import verify_bundle
            if repo is None:
                raise ContractError('reviewed catalog required')
            catalog = read_json(safe_relative(Path(repo), 'config/upstream-restored.json'))
            host, gpu = target_gpu(existing); host_id = fingerprint(host, gpu)
            imported = verify_bundle(native_bundle, native_bundle_digest, host_id, catalog)
        except (ContractError, OSError, KeyError, TypeError, ValueError):
            blockers.append('native bundle requires review')
    if cpu_only:
        required = (() if native_reuse['runtime'] or 'runtime' in imported else ('cmake',)) + (() if native_reuse['swap'] or 'swap' in imported else ('go',))
    else:
        required = (() if native_reuse['runtime'] or 'runtime' in imported else ('cmake', 'nvcc')) + (() if native_reuse['swap'] or 'swap' in imported else ('go',))
    if knowledge and not tools['git']:
        required = required + ('git',)
    if any(not tools[t] for t in required):
        blockers.append('build toolchains missing')
    reserve = (2 if all(native_reuse.values()) and safe_relative(work, 'source').is_dir() else 12) * GIB
    if imported and safe_relative(work, 'source').is_dir():
        reserve = 2 * GIB + sum(f['bytes'] for d in imported if not native_reuse[d] for f in imported[d]['files'])
    if any(m['state'] == 'invalid' for m in models):
        blockers.append('invalid local artifact; inspect before retrying')
    if offline and (knowledge or research):
        blockers.append('offline setup excludes optional knowledge/research acquisition')
    if offline and pending:
        blockers.append('offline model artifacts missing')
    if free < pending + reserve:
        blockers.append('insufficient space for missing weights and provisional build reserve')
    return {
        'schema': 1,
        'profile': profile,
        'worker_model': worker_model,
        'backend': 'cpu' if cpu_only else 'cuda',
        'offline': offline,
        'models': models,
        'missing_weight_bytes': pending,
        'build_reserve_bytes': reserve,
        'native_reuse': native_reuse,
        'native_bundle_verified': bool(imported),
        'required_tools': list(required),
        'disk_free_bytes': free,
        'tools': tools,
        'optional_features': {
            'knowledge': bool(knowledge),
            'research': bool(research),
            'architect': architect,
            'calibrate': bool(calibrate),
            'zcode_config': bool(zcode_config),
        },
        'calibration_planned': bool(calibrate),
        'zcode_config_planned': bool(zcode_config),
        'blockers': blockers,
        'prerequisite_checks_passed': not blockers,
        'hardware_and_native_precheck_pending': True,
        'runtime_start_authorized': False,
        'production_approved': False,
    }
