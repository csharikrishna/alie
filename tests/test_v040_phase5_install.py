from collections import namedtuple
from pathlib import Path
import json
import pytest

import alie
from alie import configure, install, install_plan
from alie.common import ContractError, sha256_file


REPO = Path(__file__).resolve().parent.parent


def _base_snapshot(*, gpus=None, ram_gib=16):
    gib = 1024 ** 3
    return {
        'os': 'Windows',
        'probe_errors': [],
        'ram_total': ram_gib * gib,
        'ram_available': (ram_gib - 2) * gib,
        'commit_available': ram_gib * gib,
        'disk_total': 200 * gib,
        'disk_free': 100 * gib,
        'cpu_arch': 'AMD64',
        'cpu': 'Synthetic Test CPU',
        'physical_cpus': 8,
        'logical_cpus': 16,
        'cpu_instructions': ['avx2'],
        'system_commit': None,
        'gpus': gpus or [],
    }


def test_detect_hardware_profile_tiers():
    gib = 1024 ** 3
    rtx = _base_snapshot(gpus=[{'uuid': 'GPU-1', 'name': 'NVIDIA GeForce RTX 3060', 'compute_capability': '8.6', 'vram_total': 12 * gib, 'vram_free': 11 * gib, 'driver': '560.00'}])
    d_rtx = install_plan.detect_hardware_profile(rtx)
    assert d_rtx['recommended_profile'] == 'Performance'
    assert d_rtx['backend'] == 'cuda'
    assert d_rtx['production_approved'] is False and d_rtx['runtime_start_authorized'] is False

    bal = _base_snapshot(gpus=[{'uuid': 'GPU-2', 'name': 'Test 8GB GPU', 'compute_capability': '8.6', 'vram_total': 8 * gib, 'vram_free': 7 * gib, 'driver': '560.00'}])
    assert install_plan.detect_hardware_profile(bal)['recommended_profile'] == 'Balanced'

    ul = _base_snapshot(gpus=[{'uuid': 'GPU-3', 'name': 'GTX 1650', 'compute_capability': '7.5', 'vram_total': 4 * gib, 'vram_free': 3 * gib, 'driver': '560.00'}])
    assert install_plan.detect_hardware_profile(ul)['recommended_profile'] == 'UltraLight'

    cpu = _base_snapshot(gpus=[])
    d_cpu = install_plan.detect_hardware_profile(cpu)
    assert d_cpu['recommended_profile'] == 'CPUOnly'
    assert d_cpu['backend'] == 'cpu'


def test_plan_setup_profiles_and_constraints(tmp_path, monkeypatch):
    monkeypatch.setattr(install_plan.platform, 'system', lambda: 'Windows')
    monkeypatch.setattr(install_plan.platform, 'machine', lambda: 'AMD64')
    monkeypatch.setattr(install_plan.shutil, 'disk_usage', lambda _: namedtuple('Disk', 'total used free')(200 * install.GIB, 0, 100 * install.GIB))
    monkeypatch.setattr(install_plan.shutil, 'which', lambda name: None if name == 'nvcc' else f'{name}.exe')

    # CPUOnly does not require nvcc and defaults to light worker
    cpu_plan = install_plan.plan_setup(tmp_path / 'cpu', profile='CPUOnly', calibrate=True, zcode_config=True)
    assert cpu_plan['profile'] == 'CPUOnly'
    assert cpu_plan['backend'] == 'cpu'
    assert cpu_plan['worker_model'] == 'qwen-coder-1.5b'
    assert 'nvcc' not in cpu_plan['required_tools']
    assert cpu_plan['prerequisite_checks_passed'] is True
    assert cpu_plan['calibration_planned'] is True
    assert cpu_plan['zcode_config_planned'] is True

    # UltraLight / Balanced / CPUOnly reject architect
    for prof in ('UltraLight', 'Balanced', 'CPUOnly'):
        with pytest.raises(ContractError, match='excludes architect'):
            install_plan.plan_setup(tmp_path / prof, profile=prof, architect='qwen4-iq4xs')

    # Research requires knowledge
    with pytest.raises(ContractError, match='research requires knowledge'):
        install_plan.plan_setup(tmp_path / 'res', profile='Balanced', research=True)

    # Performance allows architect and requires nvcc when not cached
    perf_plan = install_plan.plan_setup(tmp_path / 'perf', profile='Performance', architect='qwen4-iq4xs', knowledge=True, research=True)
    assert perf_plan['profile'] == 'Performance'
    assert perf_plan['backend'] == 'cuda'
    assert 'nvcc' in perf_plan['required_tools']
    assert perf_plan['prerequisite_checks_passed'] is False
    assert perf_plan['optional_features'] == {
        'knowledge': True,
        'research': True,
        'architect': 'qwen4-iq4xs',
        'calibrate': False,
        'zcode_config': False,
    }

    # Offline rejects knowledge/research acquisition
    off_plan = install_plan.plan_setup(tmp_path / 'off', profile='CPUOnly', offline=True, knowledge=True)
    assert not off_plan['prerequisite_checks_passed']
    assert any('offline setup excludes' in b for b in off_plan['blockers'])


def test_render_supports_32k_and_zcode_config(tmp_path, monkeypatch):
    root = tmp_path / 'artifacts'
    root.mkdir()
    exe = root / 'llama-server.exe'
    exe.write_bytes(b'exe')
    gguf = root / 'worker.gguf'
    gguf.write_bytes(b'GGUFtest')
    manifest = {
        'schema': 1,
        'alias': configure.ALIAS,
        'status': 'lab_candidate',
        'runtime_commit': '1579b02545274244eb159d204218d8dfab37baf0',
        'runtime_files': [{'path': 'llama-server.exe', 'bytes': exe.stat().st_size, 'sha256': sha256_file(exe)}],
        'model_files': [{'path': 'worker.gguf', 'bytes': gguf.stat().st_size, 'sha256': sha256_file(gguf)}],
    }
    monkeypatch.setattr(configure, 'verify_worker_identity', lambda m: None)
    monkeypatch.setattr(configure, 'verify_artifacts', lambda r, files, gguf=False: [r / files[0]['path']])

    out = configure.render(root, manifest, tmp_path / 'state-32k', context=32768)
    assert out['status'] == 'LAB_ONLY'
    assert json.loads((tmp_path / 'state-32k' / 'lab.json').read_text())['context'] == 32768

    with pytest.raises(ContractError, match='8K, 16K, or 32K'):
        configure.render(root, manifest, tmp_path / 'state-bad', context=4096)

    zdir = tmp_path / 'zcode'
    zcfg = configure.render_zcode_config(zdir, port=8090, tool_mode='compat_4', architect_alias='local-architect')
    assert zcfg['base_url'] == 'http://127.0.0.1:8090/v1'
    assert zcfg['api_key_placeholder'] == '${ALIE_CLIENT_KEY}'
    assert zcfg['permissions']['loopback_only'] is True
    assert zcfg['production_approved'] is False
    assert (zdir / 'zcode-client.json').is_file()

    with pytest.raises(ContractError, match='loopback'):
        configure.render_zcode_config(host='0.0.0.0')
    with pytest.raises(ContractError, match='tool mode'):
        configure.render_zcode_config(tool_mode='unsafe')


def test_powershell_scripts_and_docs_surface():
    install_ps1 = (REPO / 'Install-ALIE.ps1').read_text(encoding='utf-8')
    setup_ps1 = (REPO / 'scripts' / 'Setup-ALIE.ps1').read_text(encoding='utf-8')
    for token in ('UltraLight', 'Balanced', 'Performance', 'CPUOnly', '$Knowledge', '$Research', '$Architect', '$Calibrate', '$ConfigureZCode', '$Offline'):
        assert token in install_ps1, f'Missing {token} in Install-ALIE.ps1'
    for token in ('UltraLight', 'Balanced', 'Performance', 'CPUOnly', '$Calibrate', '$ConfigureZCode', '$CPUOnly'):
        assert token in setup_ps1, f'Missing {token} in Setup-ALIE.ps1'

    assert alie.__version__ == '0.4.2'
    readme = (REPO / 'README.md').read_text(encoding='utf-8')
    assert 'docs/V040_USER_GUIDE.md' in readme
    assert 'docs/RTX3060_MIGRATION.md' in readme
    assert (REPO / 'docs' / 'V040_USER_GUIDE.md').is_file()
    assert (REPO / 'docs' / 'RTX3060_MIGRATION.md').is_file()
    # Historical docs preserved
    assert (REPO / 'docs' / 'INSTALL.md').is_file()
    assert (REPO / 'docs' / 'V035_PHASE5_QUALIFICATION.md').is_file()
