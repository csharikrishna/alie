"""Operational integrity witnesses; no physical hardware claims."""
import sqlite3
from pathlib import Path
import pytest
from alie.common import ContractError, canonical, digest, sha256_file
from alie import install, operations, m5_release, state_backup
from alie.knowledge_store import KnowledgeStore
from alie.agent_store import AgentStore
from test_agent_memory import config
from test_install import tiny_pack


def knowledge(tmp_path):
    p=tmp_path/'knowledge.db'; s=KnowledgeStore(p,'w')
    s.ingest('document','doc','Doc','first evidence '+ 'word '*1600,'test')
    return p

@pytest.mark.parametrize('damage', ['missing_chunk','lexical','vector'])
def test_backup_rejects_logically_corrupt_index(tmp_path,damage):
    p=knowledge(tmp_path)
    with sqlite3.connect(p) as db:
        if damage=='missing_chunk':
            cid=db.execute('SELECT id FROM chunks LIMIT 1').fetchone()[0]
            assert db.execute('SELECT count(*) FROM chunks').fetchone()[0]>1
            db.execute('DELETE FROM lexical WHERE chunk=?',(cid,));db.execute('DELETE FROM chunks WHERE id=?',(cid,))
        elif damage=='lexical':db.execute("UPDATE lexical SET body='unrelated'")
        else:db.execute('INSERT INTO embeddings SELECT id,?,2,? FROM chunks LIMIT 1',('a'*64,b'\0'*8))
    with pytest.raises(ContractError):state_backup.snapshot_state(p,tmp_path/'backup','knowledge')
    assert not (tmp_path/'backup').exists()


def test_backup_rejects_orphan_agent_history(tmp_path):
    p=tmp_path/'agents';s=AgentStore(p);s.create('w','a',config())
    with sqlite3.connect(p) as db:db.execute('DELETE FROM agent_states')
    with pytest.raises(ContractError):state_backup.snapshot_state(p,tmp_path/'backup','agent')
    assert not (tmp_path/'backup').exists()


def test_release_status_does_not_initialize_missing_store(tmp_path):
    from alie.cli import main
    p=tmp_path/'missing'
    assert main(['m5-release-status','--store',str(p)])!=0
    assert not p.exists()


def test_release_store_does_not_recreate_lost_database(tmp_path):
    store=m5_release.ReleaseStore(tmp_path/'store');store.db.unlink()
    with pytest.raises((ContractError,sqlite3.Error)):store.status()
    assert not store.db.exists()


def test_release_store_does_not_reset_orphaned_releases(tmp_path):
    p=tmp_path/'store';(p/'releases'/'old').mkdir(parents=True)
    with pytest.raises(ContractError):m5_release.ReleaseStore(p)
    assert not (p/'release-state.sqlite').exists()


def alias(path,target):
    try:path.symlink_to(target,target_is_directory=target.is_dir())
    except OSError:pytest.skip('symlink creation unavailable')


def test_unpack_core_rejects_linked_destination_ancestor(tmp_path):
    a,l,c=tiny_pack(tmp_path); outside=tmp_path/'outside';outside.mkdir();linked=tmp_path/'alias';alias(linked,outside)
    with pytest.raises(ContractError):install.unpack_core(a,linked/'core',l,c)
    assert not (outside/'core').exists()


def test_unpack_core_rejects_linked_archive(tmp_path):
    a,l,c=tiny_pack(tmp_path);linked=tmp_path/'alias.zip';alias(linked,a)
    with pytest.raises(ContractError):install.unpack_core(linked,tmp_path/'dest',l,c)
    assert not (tmp_path/'dest').exists()


def test_stage_binaries_rejects_linked_input(tmp_path):
    outside=tmp_path/'outside';outside.mkdir();exe=outside/'llama-server.exe';exe.write_bytes(b'exe');linked=tmp_path/'linked';alias(linked,outside)
    root=tmp_path/'artifacts';root.mkdir()
    with pytest.raises(ContractError):install.stage_binaries([linked/exe.name],root,'runtime')
    assert not (root/'runtime').exists()


def test_build_resume_rejects_linked_build_root(tmp_path):
    outside=tmp_path/'outside';outside.mkdir();alias(tmp_path/'builds',outside)
    calls=[]
    def builder(*args):calls.append(args);return {'status':'blocked'}
    with pytest.raises(ContractError):install.build_or_resume(tmp_path,{},install.CORE[0],tmp_path,'cuda',1,builder)
    assert not calls and not list(outside.iterdir())


def test_doctor_size_check_rejects_empty_runtime_groups(tmp_path,monkeypatch):
    work=tmp_path; art=work/'artifacts';art.mkdir(); model=art/'model.gguf';model.write_bytes(b'GGUFtest')
    manifest={'runtime_files':[],'swap_files':[],'model_files':[{'path':model.name,'bytes':model.stat().st_size,'sha256':sha256_file(model)}]}
    monkeypatch.setattr(operations,'installed_manifest',lambda *a:manifest)
    (work/'install.json').write_bytes(canonical({'schema':1,'status':'installed_unqualified','production_approved':False,'runtime_start_authorized':False}))
    result=operations.doctor(work)
    assert not any(x['check']=='worker_artifacts' and x['status']=='passed' for x in result['checks'])
    assert any(x['check']=='receipt_or_artifacts' and x['status']=='blocked' for x in result['checks'])


def test_source_import_rejects_linked_archive(tmp_path):
    from test_m6 import bundle
    from alie.source_bundle import import_bundle
    a,c,n=bundle(tmp_path);p=tmp_path/'alias.zip';alias(p,a)
    with pytest.raises(ContractError):import_bundle(p,tmp_path/'dest',c,[n])
    assert not (tmp_path/'dest').exists()


def test_source_tree_rejects_linked_parent(tmp_path):
    from alie.source_bundle import tree_inventory
    real=tmp_path/'real';(real/'source').mkdir(parents=True);(real/'source'/'file').write_text('source')
    alias(tmp_path/'alias',real)
    with pytest.raises(ContractError):tree_inventory(tmp_path/'alias'/'source')


def test_doctor_rejects_unlisted_runtime_dll(tmp_path,monkeypatch):
    root=tmp_path/'artifacts';root.mkdir();files=[]
    for name in ('runtime/llama-server.exe','swap/llama-swap.exe','model.gguf'):
        p=root/name;p.parent.mkdir(exist_ok=True);p.write_bytes(b'GGUFtest');files.append([{'path':name,'bytes':p.stat().st_size,'sha256':sha256_file(p)}])
    (root/'runtime'/'unexpected.dll').write_bytes(b'not reviewed')
    manifest=dict(zip(('runtime_files','swap_files','model_files'),files))
    monkeypatch.setattr(operations,'installed_manifest',lambda *a:manifest)
    (tmp_path/'install.json').write_bytes(canonical({'schema':1,'status':'installed_unqualified','production_approved':False,'runtime_start_authorized':False}))
    result=operations.doctor(tmp_path)
    assert not any(x['check']=='worker_artifacts' and x['status']=='passed' for x in result['checks'])
    assert any(x['check']=='receipt_or_artifacts' and x['status']=='blocked' for x in result['checks'])


def test_doctor_rejects_claimed_production_receipt(tmp_path,monkeypatch):
    (tmp_path/'install.json').write_bytes(canonical({'schema':1,'status':'installed_unqualified','production_approved':True,'runtime_start_authorized':False}))
    called=[]
    def fake(*a):called.append(a);raise ContractError('unexpected')
    monkeypatch.setattr(operations,'installed_manifest',fake)
    operations.doctor(tmp_path)
    assert not called


def test_verify_release_cli_is_read_only(tmp_path,capsys):
    from alie.cli import main
    from test_m5 import make_source
    source=tmp_path/'source';m=make_source(source,1);p=tmp_path/'manifest.json';p.write_bytes(canonical(m))
    args=['verify-release','--source',str(source),'--manifest',str(p),'--expected',digest(m)]
    assert main(args)==0
    import json
    r=json.loads(capsys.readouterr().out);assert r['verified'] is True and r['production_approved'] is False and r['files']==len(m['files'])
    (source/'alie/cli.py').write_text('corruption')
    assert main(args)==1


def test_release_store_stage_requires_live_state(tmp_path):
    from test_m5 import make_source
    source=tmp_path/'source';m=make_source(source,1);s=m5_release.ReleaseStore(tmp_path/'store');s.db.unlink()
    with pytest.raises(ContractError):s.stage(source,m,digest(m))
    assert not list(s.releases.iterdir())
