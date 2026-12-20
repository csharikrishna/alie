"""Installation publication recovery and offline operational lifecycle contracts."""
import os
import sqlite3
from pathlib import Path
from contextlib import closing
from collections import namedtuple
from types import SimpleNamespace
import pytest
from alie import install, lifecycle
from alie.common import ContractError, canonical, read_json, sha256_file
from alie.agent_store import AgentStore
from alie.knowledge_store import KnowledgeStore
from alie.ledger import Ledger
from test_v0163_phase12 import setup_fixture


def test_resume_after_native_publish_before_receipt(setup_fixture,monkeypatch):
    f=setup_fixture;original=install.report_write
    def fail(path,data):
        if 'runtime_checkpoint' in data.get('stages',{}):raise OSError('simulated process death before receipt publication')
        original(path,data)
    monkeypatch.setattr(install,'report_write',fail)
    with pytest.raises(OSError):install.install(f.repo,f.work)
    assert (f.work/'artifacts/runtime/llama-server.exe').is_file()
    r=read_json(f.work/'install.json');assert 'runtime_intent' in r['stages'] and 'runtime_checkpoint' not in r['stages']
    monkeypatch.setattr(install,'report_write',original)
    assert install.install(f.repo,f.work)['status']=='installed_unqualified'
    assert f.calls==list(install.CORE)


def test_resume_before_native_publish(setup_fixture,monkeypatch):
    f=setup_fixture;original=install.stage_binaries
    def fail(*args,**kwargs):raise OSError('injected publication failure')
    monkeypatch.setattr(install,'stage_binaries',fail)
    with pytest.raises(OSError):install.install(f.repo,f.work)
    assert 'runtime_intent' in read_json(f.work/'install.json')['stages']
    assert not (f.work/'artifacts/runtime').exists()
    monkeypatch.setattr(install,'stage_binaries',original)
    assert install.install(f.repo,f.work)['status']=='installed_unqualified'


def test_untracked_native_runtime_is_not_adopted(setup_fixture):
    f=setup_fixture
    (f.work/'install.json').write_bytes(canonical({'schema':1,'status':'blocked','stages':{},'production_approved':False,'runtime_start_authorized':False}))
    p=f.work/'artifacts/runtime';p.mkdir();(p/'llama-server.exe').write_bytes((f.repo/'llama-server.exe').read_bytes())
    with pytest.raises(ContractError,match='publication intent'):install.install(f.repo,f.work)
    assert not f.calls


def test_planner_reuses_installed_binaries(setup_fixture,monkeypatch):
    from alie import install_plan
    f=setup_fixture;install.install(f.repo,f.work)
    monkeypatch.setattr(install_plan,'model_record',lambda _:f.record)
    monkeypatch.setattr(install_plan,'target_gpu',lambda _:(f.host,'GPU-test'))
    monkeypatch.setattr(install.shutil,'which',lambda _:None)
    monkeypatch.setattr(install.shutil,'disk_usage',lambda _:namedtuple('Disk','total used free')(100*install.GIB,0,3*install.GIB))
    before=sha256_file(f.work/'install.json')
    r=install_plan.plan_setup(f.work,offline=True,repo=f.repo)
    assert r['prerequisite_checks_passed'] and r['build_reserve_bytes']==2*install.GIB and all(r['native_reuse'].values())
    assert sha256_file(f.work/'install.json')==before


@pytest.mark.parametrize('domain',['agent','knowledge'])
def test_migration_copy_preserves_source_and_is_readable(tmp_path,domain):
    from alie.migrations import migrate_copy
    src=tmp_path/'source.db';dst=tmp_path/'migrated.db'
    if domain=='agent':AgentStore(src)
    else:KnowledgeStore(src,'workspace').ingest('document','manual','Manual','The calibration evidence is preserved.','text-v1')
    original=sha256_file(src)
    r=migrate_copy(src,dst,domain,offline_reviewed=True)
    assert r['from_version']==0 and r['to_version']==1 and sha256_file(src)==original and sha256_file(dst)==r['sha256']
    with closing(sqlite3.connect(dst)) as db:assert db.execute('PRAGMA user_version').fetchone()==(1,)
    if domain=='agent':AgentStore(dst)
    else:assert any('calibration evidence is preserved' in row['content'] for row in KnowledgeStore(dst,'workspace').search('calibration')['results'])
    with pytest.raises(ContractError):migrate_copy(dst,tmp_path/'again',domain,offline_reviewed=True)
    assert not (tmp_path/'again').exists()


def test_migration_failure_does_not_publish(tmp_path,monkeypatch):
    from alie import migrations
    src=tmp_path/'source';AgentStore(src);original=sha256_file(src)
    monkeypatch.setitem(migrations.STEPS,'agent',('CREATE INDEX invalid ON nonexistent(x)',))
    with pytest.raises(sqlite3.Error):migrations.migrate_copy(src,tmp_path/'dest','agent',offline_reviewed=True)
    assert sha256_file(src)==original and not (tmp_path/'dest').exists()


@pytest.mark.parametrize('kind',['agent','knowledge','ledger'])
def test_future_version_rejected(tmp_path,kind):
    path=tmp_path/'db'
    ctor={'agent':AgentStore,'knowledge':lambda p:KnowledgeStore(p,'w'),'ledger':Ledger}[kind]
    ctor(path)
    with closing(sqlite3.connect(path)) as db:db.execute('PRAGMA user_version=99');db.commit()
    with pytest.raises(ContractError,match='schema version'):ctor(path)


@pytest.mark.parametrize('kind',['agent','knowledge','ledger'])
def test_disappeared_database_not_recreated(tmp_path,kind):
    path=tmp_path/'db'
    ctor={'agent':AgentStore,'knowledge':lambda p:KnowledgeStore(p,'w'),'ledger':Ledger}[kind]
    store=ctor(path);path.unlink()
    with pytest.raises((ContractError,sqlite3.Error)):
        with (store.connect() if kind=='knowledge' else store.tx() if kind=='agent' else store.read()):pass
    assert not path.exists()


def test_migrated_index_required(tmp_path):
    from alie.migrations import migrate_copy
    src=tmp_path/'src';dst=tmp_path/'dst';AgentStore(src)
    migrate_copy(src,dst,'agent',offline_reviewed=True)
    with closing(sqlite3.connect(dst)) as db:db.execute('DROP INDEX agent_revision_unique');db.commit()
    with pytest.raises(ContractError,match='migration index'):AgentStore(dst)


def test_backup_rejects_case_alias_inventory(tmp_path):
    from alie.backup_set import create_set,verify_set
    src=tmp_path/'src';AgentStore(src);root=tmp_path/'bundle'
    r=create_set(root,[{'name':'agent','domain':'agent','source':str(src)}],offline_reviewed=True)
    alias=root/'AGENT.sqlite'
    if alias.exists():pytest.skip('case insensitive filesystem')
    alias.write_bytes(b'unlisted')
    with pytest.raises(ContractError,match='unexpected'):verify_set(root,r['manifest_sha256'])


def test_lifecycle_reconcile_dead_controller(tmp_path,monkeypatch):
    r=lifecycle.ForegroundRun(tmp_path);r.record['created']-=100;r.publish('failed')
    monkeypatch.setattr(lifecycle.psutil,'net_connections',lambda **_:[])
    with pytest.raises(ContractError):lifecycle.reconcile(tmp_path,r.record['run_id'])
    result=lifecycle.reconcile(tmp_path,r.record['run_id'],containment_reviewed=True)
    assert result['state']=='stopped' and not result['runtime_start_authorized']
    assert read_json(tmp_path/('reconciled-'+r.record['run_id']+'.json'))['prior']['state']=='failed'
    assert lifecycle.ForegroundRun(tmp_path).record['run_id']!=r.record['run_id']


def test_lifecycle_reconcile_blocks_live_process_or_listener(tmp_path,monkeypatch):
    r=lifecycle.ForegroundRun(tmp_path);r.publish('failed')
    with pytest.raises(ContractError,match='still present'):lifecycle.reconcile(tmp_path,r.record['run_id'],containment_reviewed=True)
    r.record['created']-=100
    # Write a dead-controller fixture without weakening the transition contract.
    (tmp_path/'lifecycle.json').write_bytes(canonical(r.record))
    monkeypatch.setattr(lifecycle.psutil,'net_connections',lambda **_:[SimpleNamespace(status=lifecycle.psutil.CONN_LISTEN,laddr=SimpleNamespace(port=8090))])
    with pytest.raises(ContractError,match='listener'):lifecycle.reconcile(tmp_path,r.record['run_id'],containment_reviewed=True)
    assert lifecycle.read_state(tmp_path)['state']=='failed'


def test_hardlinked_lifecycle_rejected(tmp_path):
    r=lifecycle.ForegroundRun(tmp_path)
    try:os.link(r.path,tmp_path/'alias')
    except OSError:pytest.skip('hard links unavailable')
    with pytest.raises(ContractError,match='lifecycle file'):lifecycle.status(tmp_path)


def test_native_bundle_reuse_without_build_tools(setup_fixture,monkeypatch,tmp_path):
    from alie import native_bundle
    import shutil
    f=setup_fixture;install.install(f.repo,f.work)
    monkeypatch.setattr(native_bundle,'target_gpu',lambda _:(f.host,'GPU-test'))
    bundle=tmp_path/'native';r=native_bundle.export_bundle(f.repo,f.work,bundle,offline_reviewed=True)
    new=tmp_path/'new';(new/'artifacts').mkdir(parents=True);shutil.copyfile(f.model,new/'artifacts'/f.model.name)
    # Source restoration fixture uses the existing reviewed catalog.
    monkeypatch.setattr(install.shutil,'which',lambda _:None)
    result=install.install(f.repo,new,offline=True,native_bundle=bundle,native_bundle_digest=r['manifest_sha256'])
    assert result['status']=='installed_unqualified' and f.calls==list(install.CORE)
    assert not result['runtime_start_authorized']


def test_native_bundle_rejects_changed_identity_and_bytes(setup_fixture,monkeypatch,tmp_path):
    from alie import native_bundle
    from alie.lab_monitor import fingerprint
    f=setup_fixture;install.install(f.repo,f.work)
    monkeypatch.setattr(native_bundle,'target_gpu',lambda _:(f.host,'GPU-test'))
    root=tmp_path/'native';r=native_bundle.export_bundle(f.repo,f.work,root,offline_reviewed=True)
    catalog=read_json(f.repo/'config/upstream-restored.json')
    with pytest.raises(ContractError,match='identity'):native_bundle.verify_bundle(root,'0'*64,fingerprint(f.host,'GPU-test'),catalog)
    with pytest.raises(ContractError,match='identity'):native_bundle.verify_bundle(root,r['manifest_sha256'],'0'*64,catalog)
    (root/'runtime/llama-server.exe').write_bytes(b'tampered')
    with pytest.raises(ContractError):native_bundle.verify_bundle(root,r['manifest_sha256'],fingerprint(f.host,'GPU-test'),catalog)


def test_installation_recovery_detached_bundle(setup_fixture,tmp_path):
    from alie.installation_backup import backup_installation,verify_installation,restore_installation
    f=setup_fixture;install.install(f.repo,f.work)
    db=f.work/'agent.db';AgentStore(db)
    entries=[{'name':'agents','domain':'agent','source':str(db)}]
    root=tmp_path/'backup';r=backup_installation(f.work,root,entries,offline_reviewed=True)
    m=verify_installation(root,r['manifest_sha256']);assert len(m['metadata'])==2
    restored=tmp_path/'restore';result=restore_installation(root,restored,r['manifest_sha256'],offline_reviewed=True)
    assert result['detached_recovery_only'] and not result['runtime_start_authorized']
    assert not (restored/'install.json').exists() and not (restored/'artifacts').exists()
    AgentStore(restored/'databases/agents.sqlite')
    (root/'metadata/install.json').write_bytes(b'{}')
    with pytest.raises(ContractError):verify_installation(root,r['manifest_sha256'])


def test_installation_backup_refuses_active_controller(setup_fixture,tmp_path):
    from alie.installation_backup import backup_installation
    f=setup_fixture;install.install(f.repo,f.work)
    lifecycle.ForegroundRun(f.work)
    with pytest.raises(ContractError,match='quiescent'):backup_installation(f.work,tmp_path/'backup',[],offline_reviewed=True)
    assert not (tmp_path/'backup').exists()


def test_release_rejects_hardlinked_artifact(tmp_path):
    from alie.m5_release import inventory,verify
    from alie.common import digest
    from test_m5 import make_source
    root=tmp_path/'source';make_source(root,1);m=inventory(root)
    try:os.link(root/'README.md',tmp_path/'alias')
    except OSError:pytest.skip('hard links unavailable')
    with pytest.raises(ContractError):verify(root,m,digest(m))


def test_native_bundle_setup_plan_no_compilers(setup_fixture,tmp_path,monkeypatch):
    from alie import native_bundle,install_plan
    f=setup_fixture;install.install(f.repo,f.work)
    monkeypatch.setattr(native_bundle,'target_gpu',lambda _:(f.host,'GPU-test'))
    monkeypatch.setattr(install_plan,'target_gpu',lambda _:(f.host,'GPU-test'))
    monkeypatch.setattr(install_plan,'model_record',lambda _:f.record)
    root=tmp_path/'bundle';r=native_bundle.export_bundle(f.repo,f.work,root,offline_reviewed=True)
    monkeypatch.setattr(install.shutil,'which',lambda _:None)
    work=tmp_path/'new';plan=install_plan.plan_setup(work,repo=f.repo,native_bundle=root,native_bundle_digest=r['manifest_sha256'])
    assert plan['native_bundle_verified'] and not plan['required_tools'] and not work.exists()
