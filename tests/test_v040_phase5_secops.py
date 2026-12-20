"""Phase 5 Security & Operations tests (5.1-5.5): isolation, supply chain, updates, recovery, backup."""
import importlib.util
import json
import sqlite3
import sys
from contextlib import closing
from pathlib import Path
import pytest

from alie.agent_store import AgentStore
from alie.common import ContractError, canonical, digest, safe_relative, sha256_file
from alie.install import make_manifest, report_write
from alie.installation_backup import backup_installation, restore_installation, verify_installation
from alie.knowledge_repository import reject_configuration_credentials, reject_credentials
from alie.knowledge_web import public_url
from alie.lifecycle import ForegroundRun, reconcile
from alie.lifecycle_supervisor import _spawn, restart, start_detached
from alie.m5_release import ReleaseStore, inventory as release_inventory
from alie.parser_isolation import classify_parser_isolation
from alie.supply_chain import inventory as sbom_inventory
from alie.vulnerability_scan import scan as vuln_scan, summarize as vuln_summarize


def test_parser_isolation_classification_never_claims_full_sandbox(monkeypatch):
    info = classify_parser_isolation()
    assert info['filesystem_sandbox'] is False
    assert info['complete_sandbox'] is False
    assert info['hostile_inputs_qualified'] is False
    if sys.platform == 'win32':
        assert info['mechanism'] == 'windows_job_object'
        assert info['network_sandbox'] is False
        assert info['classification'] == 'job_object_memory_and_process_limit_only'

    # Fail closed when pywin32 is unavailable on Windows
    monkeypatch.setattr(sys, 'platform', 'win32')
    monkeypatch.setattr(importlib.util, 'find_spec', lambda name: None)
    unavail = classify_parser_isolation()
    assert unavail['supported'] is False
    with pytest.raises(ContractError, match='Job Object containment unavailable'):
        classify_parser_isolation(require_supported=True)

    # Fail closed on unsupported OS
    monkeypatch.setattr(sys, 'platform', 'darwin')
    with pytest.raises(ContractError, match='unsupported on this OS'):
        classify_parser_isolation(require_supported=True)


def test_knowledge_worker_env_and_temp_hardening(monkeypatch, tmp_path):
    from alie import knowledge_cli

    captured = {}

    def fake_run(argv, **kwargs):
        captured['argv'] = argv
        captured['env'] = kwargs['env']
        captured['cwd'] = kwargs['cwd']
        class Proc:
            returncode = 0
        kwargs['stdout'].write(canonical({'ok': True, 'result': {'ok': True}}))
        return Proc()

    monkeypatch.setenv('HF_TOKEN', 'hf_secret_do_not_inherit')
    monkeypatch.setenv('OPENAI_API_KEY', 'sk-secret-do-not-inherit')
    monkeypatch.setenv('HTTP_PROXY', 'http://127.0.0.1:9999')
    monkeypatch.setattr(knowledge_cli.subprocess, 'run', fake_run)

    res = knowledge_cli.worker({'op': 'search', 'query': 'hello', 'port': 8088, 'k': 1}, 10)
    assert res == {'ok': True}
    env = captured['env']
    assert 'HF_TOKEN' not in env
    assert 'OPENAI_API_KEY' not in env
    assert 'HTTP_PROXY' not in env
    assert env['HF_HUB_OFFLINE'] == '1'
    assert env['TRANSFORMERS_OFFLINE'] == '1'
    assert env['PYTHONNOUSERSITE'] == '1'
    assert env['TEMP'] == captured['cwd']
    assert env['USERPROFILE'] == captured['cwd']
    assert '-I' in captured['argv'] and '-B' in captured['argv']


def test_lifecycle_spawn_filters_secrets_and_passes_key_via_stdin(monkeypatch, tmp_path):
    from alie import lifecycle_supervisor

    captured = {}

    class FakeStdin:
        def __init__(self):
            self.buf = b''
            self.closed = False
        def write(self, data):
            self.buf += data
        def flush(self):
            pass
        def close(self):
            self.closed = True

    class FakeProc:
        def __init__(self, argv, **kwargs):
            captured['argv'] = argv
            captured['env'] = kwargs['env']
            self.stdin = FakeStdin()
            captured['stdin_obj'] = self.stdin

    monkeypatch.setenv('AWS_SECRET_ACCESS_KEY', 'super-secret')
    monkeypatch.setenv('ALIE_SECRET', 'do-not-inherit')
    monkeypatch.setattr(lifecycle_supervisor.subprocess, 'Popen', FakeProc)

    key = 'sk-alie-lab-' + ('a' * 43)
    _spawn(tmp_path, tmp_path / 'peaks.json', None, None, 2048, key, None)
    assert 'AWS_SECRET_ACCESS_KEY' not in captured['env']
    assert 'ALIE_SECRET' not in captured['env']
    assert captured['env']['PYTHONNOUSERSITE'] == '1'
    assert key not in ' '.join(captured['argv'])
    assert captured['stdin_obj'].buf == (key + '\n').encode('ascii')
    assert captured['stdin_obj'].closed is True


def test_untrusted_web_and_credential_guards(tmp_path):
    for bad_url in ('http://example.com', 'https://127.0.0.1/a', 'https://internal.local/a', 'https://user:pass@example.com/'):
        with pytest.raises(ContractError):
            public_url(bad_url)
    with pytest.raises(ContractError):
        reject_credentials('token sk-' + ('A' * 30))
    with pytest.raises(ContractError):
        reject_configuration_credentials('app.yaml', 'api_key: "supersecretvalue"')
    with pytest.raises(ContractError):
        safe_relative(tmp_path, 'CON.txt')


def test_supply_chain_inventory_and_vuln_scan_fail_closed(tmp_path):
    repo = Path(__file__).resolve().parent.parent
    bom = sbom_inventory(repo)
    assert bom['bomFormat'] == 'CycloneDX'
    assert bom['specVersion'] == '1.5'
    props = {p['name']: p['value'] for p in bom['metadata']['properties']}
    assert props['alie:vulnerability_scan'] == 'not executed'
    assert props['alie:native_binary_coverage'] == 'not resolved'

    with pytest.raises(ContractError, match='network authorization required'):
        vuln_scan(tmp_path / 'audit.json', allow_network=False)

    # Mismatched exit code vs findings must fail closed
    raw = json.dumps({'dependencies': [{'name': 'pkgA', 'version': '1.0', 'vulns': [{'id': 'CVE-2025-0001'}]}]}).encode()
    with pytest.raises(ContractError, match='exit and findings disagree'):
        vuln_summarize(raw, 0)
    summary = vuln_summarize(raw, 1)
    assert summary['findings'] == 1
    assert summary['production_approved'] is False
    assert summary['native_binary_coverage'] is False


def test_transactional_release_stage_smoke_and_rollback(tmp_path):
    def make_rel(root, version):
        root.mkdir()
        (root / 'pyproject.toml').write_text('[project]\nname="alie-local"\nversion="0.4.0"\n', encoding='utf-8')
        (root / 'README.md').write_text('# ALIE\n', encoding='utf-8')
        (root / 'alie').mkdir()
        (root / 'alie' / 'cli.py').write_text(f'VERSION = {version}\n', encoding='utf-8')
        return release_inventory(root)

    src1 = tmp_path / 'rel1'
    m1 = make_rel(src1, 1)
    rid1 = digest(m1)

    src2 = tmp_path / 'rel2'
    m2 = make_rel(src2, 2)
    rid2 = digest(m2)

    store = ReleaseStore(tmp_path / 'store')
    assert store.stage(src1, m1, rid1) == rid1
    assert store.select(rid1, None)['current'] == rid1

    # Stage v2 into separate staging directory, select, then simulate smoke failure -> rollback
    assert store.stage(src2, m2, rid2) == rid2
    sel = store.select(rid2, rid1)
    assert sel['current'] == rid2 and sel['previous'] == rid1

    smoke_passed = False
    if not smoke_passed:
        rolled = store.rollback(rid2)
        assert rolled['current'] == rid1
        assert rolled['previous'] == rid2

    # Tampered staged release is rejected
    (store.releases / rid2 / 'alie' / 'cli.py').write_text('TAMPERED\n', encoding='utf-8')
    with pytest.raises(ContractError):
        store.verify_staged(rid2)


def test_bounded_lifecycle_recovery_no_auto_retry_or_replay(monkeypatch, tmp_path):
    # Setup minimal valid install receipt + peaks
    work = tmp_path / 'work'; work.mkdir()
    report_write(work / 'install.json', {'schema': 1, 'status': 'installed_unqualified', 'stages': {}, 'production_approved': False, 'runtime_start_authorized': False})
    peaks = tmp_path / 'peaks.json'
    peaks_data = {p: {'ram': 1024, 'vram': 1024, 'commit': 1024, 'wddm': 1024} for p in ('cold', 'warm', 'decode')}
    peaks.write_text(json.dumps(peaks_data), encoding='utf-8')

    # Failed foreground run from a prior exited process requires explicit reconcile before restart
    run_id = 'a' * 32
    report_write(work / 'lifecycle.json', {'schema': 1, 'run_id': run_id, 'pid': 999999, 'created': 1.0, 'state': 'failed'})
    with pytest.raises(ContractError, match='no verified live managed controller'):
        restart(work, run_id, peaks=peaks)

    # Reconcile requires explicit containment_reviewed=True
    with pytest.raises(ContractError, match='explicit containment'):
        reconcile(work, run_id, containment_reviewed=False)
    rec = reconcile(work, run_id, containment_reviewed=True)
    assert rec['state'] == 'stopped'
    assert (work / f'reconciled-{run_id}.json').is_file()

    # Timeout in start_detached returns startup_unconfirmed without auto-retry
    class FakeChild:
        pid = 999999
        def poll(self):
            return None

    monkeypatch.setattr('alie.lifecycle_supervisor._spawn', lambda *a, **kw: FakeChild())
    monkeypatch.setattr('psutil.Process', lambda pid: (_ for _ in ()).throw(__import__('psutil').NoSuchProcess(pid)))
    res = start_detached(work, peaks=peaks, wait_seconds=1)
    assert res['state'] == 'startup_unconfirmed'
    assert res['production_approved'] is False


def test_installation_backup_and_detached_restore_excludes_large_models(tmp_path):
    work = tmp_path / 'work'; work.mkdir()
    art = work / 'artifacts'
    (art / 'runtime').mkdir(parents=True)
    (art / 'swap').mkdir(parents=True)
    rt_exe = art / 'runtime' / 'llama-server.exe'; rt_exe.write_bytes(b'MZ-runtime')
    sw_exe = art / 'swap' / 'llama-swap.exe'; sw_exe.write_bytes(b'MZ-swap')
    model = art / 'worker.gguf'; model.write_bytes(b'GGUF' + b'\x00' * 1024)

    rt_entry = [{'path': 'runtime/llama-server.exe', 'bytes': rt_exe.stat().st_size, 'sha256': sha256_file(rt_exe)}]
    sw_entry = [{'path': 'swap/llama-swap.exe', 'bytes': sw_exe.stat().st_size, 'sha256': sha256_file(sw_exe)}]

    wm = make_manifest('worker', rt_entry, sw_entry)
    report_write(work / 'worker.manifest.json', wm)
    report_write(work / 'install.json', {
        'schema': 1,
        'status': 'installed_unqualified',
        'worker_manifest': str(work / 'worker.manifest.json'),
        'stages': {'native_builds': {'runtime_files': rt_entry, 'swap_files': sw_entry}},
        'production_approved': False,
        'runtime_start_authorized': False,
    })
    # Create a stopped, non-live lifecycle record (prior exited process)
    report_write(work / 'lifecycle.json', {'schema': 1, 'run_id': 'd' * 32, 'pid': 999999, 'created': 1.0, 'state': 'stopped'})

    # Create a minimal valid agent DB
    agent_db = tmp_path / 'agent.sqlite'
    AgentStore(agent_db)

    backup_dir = tmp_path / 'backup-bundle'
    res = backup_installation(work, backup_dir, [{'name': 'agent', 'domain': 'agent', 'source': str(agent_db)}], offline_reviewed=True)
    verified = verify_installation(backup_dir, res['manifest_sha256'])
    assert verified['offline_reviewed'] is True

    # Large model file must NOT be duplicated in backup
    assert not any(p.name == 'worker.gguf' for p in backup_dir.rglob('*'))

    # Restore to detached staging destination
    restore_dir = tmp_path / 'detached-restore'
    restored = restore_installation(backup_dir, restore_dir, res['manifest_sha256'], offline_reviewed=True)
    assert restored['restored'] is True
    assert restored['detached_recovery_only'] is True
    assert restored['runtime_start_authorized'] is False
    assert restored['production_approved'] is False
    assert (restore_dir / 'metadata' / 'install.json').is_file()
    assert (restore_dir / 'databases' / 'agent.sqlite').is_file()
