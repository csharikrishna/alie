import json, zipfile, stat, hashlib
from pathlib import Path
import pytest, yaml
from alie.common import ContractError, digest, sha256_file
from alie.source_bundle import import_bundle, tree_inventory, verify_snapshot, source_gaps
from alie.m5_release import ReleaseStore
from alie.m5_checks import security_evidence_valid, SECURITY_STATUSES
from test_m5 import make_source
from test_core import artifact


def bundle(tmp_path, extra=()):
    zpath=tmp_path/'bundle.zip';n='llama.cpp-pinned';manifest=[{'name':n,'actual_commit':'a'*40}]
    with zipfile.ZipFile(zpath,'w') as z:
        z.writestr('./SOURCE_MANIFEST.json','\ufeff'+json.dumps(manifest))
        z.writestr('./'+n+'/CMakeLists.txt','project(test)')
        for key,value in extra:z.writestr(key,value)
    raw=b'project(test)';row={'name':n,'commit':'a'*40,'files':1,'bytes':len(raw),'tree_sha256':digest([['CMakeLists.txt',len(raw),hashlib.sha256(raw).hexdigest()]])}
    return zpath,{'schema':1,'archive_sha256':sha256_file(zpath),'manifest_sha256':digest(manifest),'snapshots':{n:row}},n


def test_reviewed_archive_import_and_tampering(tmp_path):
    p,cat,n=bundle(tmp_path);dest=tmp_path/'sources';result=import_bundle(p,dest,cat,[n])
    assert result['snapshots'][0]['known_missing']==['src/models','tools/mtmd/models/models.h']
    assert not result['build_verified'] and not result['snapshots'][0]['commit_independently_verified']
    assert verify_snapshot(dest/n,cat['snapshots'][n])['files']==1
    (dest/n/'CMakeLists.txt').write_text('tampered')
    with pytest.raises(ContractError):verify_snapshot(dest/n,cat['snapshots'][n])
    with pytest.raises(ContractError):import_bundle(p,dest,cat,[n])
    with p.open('ab') as f:f.write(b'tampered')
    with pytest.raises(ContractError):import_bundle(p,tmp_path/'other',cat,[n])


@pytest.mark.parametrize('name',['../escape.txt','llama.cpp-pinned/../escape.txt','llama.cpp-pinned/.git/config','llama.cpp-pinned/CON.txt','llama.cpp-pinned/cmakelists.txt','unknown/extra.txt'])
def test_archive_rejects_unsafe_or_unexpected_paths(tmp_path,name):
    p,cat,n=bundle(tmp_path,[(name,'bad')])
    with pytest.raises(ContractError):import_bundle(p,tmp_path/'out',cat,[n])
    assert not (tmp_path/'out').exists()


def test_archive_symlink_refused(tmp_path):
    f=zipfile.ZipInfo('llama.cpp-pinned/link');f.create_system=3;f.external_attr=(stat.S_IFLNK|0o777)<<16
    p,cat,n=bundle(tmp_path,[(f,'CMakeLists.txt')])
    with pytest.raises(ContractError):import_bundle(p,tmp_path/'out',cat,[n])


@pytest.mark.parametrize('extra',['alie/injected.pyd','alie/injected.so','alie/__pycache__/cli.pyc','unexpected.txt'])
def test_exact_staged_inventory(tmp_path,extra):
    root=tmp_path/'source';m=make_source(root,1);store=ReleaseStore(tmp_path/'store');rid=store.stage(root,m,digest(m));p=store.releases/rid/extra;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'bad')
    with pytest.raises(ContractError):store.select(rid,None)


def test_security_evidence_requires_full_status_set():
    rows=[dict(case=k,passed=True,**({'status':min(v)} if v is not None else {})) for k,v in SECURITY_STATUSES.items()]
    report={'schema':1,'completed':True,'production_approved':False,'checks':rows}
    assert security_evidence_valid(report)
    assert not security_evidence_valid(dict(report,checks=rows[:-1]))
    assert not security_evidence_valid(dict(report,checks=[*rows[:-1],rows[0]]))
    assert not security_evidence_valid(dict(report,checks=[dict(rows[0],status=200),*rows[1:]]))


@pytest.mark.parametrize('io,value',[('mmap','0'),('direct','1')])
def test_source_backed_current_direct_io_recipe(tmp_path,monkeypatch,io,value):
    from alie import lab_deploy as d
    from alie.architect import BASE
    root=tmp_path/'artifacts';root.mkdir();n=artifact(root,'native/llama-server.exe',b'fake');s=artifact(root,'swap/llama-swap.exe',b'fake');a=artifact(root,'architect.gguf',b'GGUFfake')
    manifest={'schema':1,'runtime_commit':d.CURRENT_PIN,'swap_commit':d.SWAP_PIN,'runtime_files':[n],'swap_files':[s],'model_files':[a],'model_source':'synthetic','model_revision':'a'*40,'quantization':'Q4_K_M'}
    monkeypatch.setattr(d,'candidate',lambda _: {'files':[a],'source':'synthetic','revision':'a'*40,'quantization':'Q4_K_M'})
    settings=dict(BASE,io=io,cache_mib=1024)
    out=tmp_path/'state';d.render_trial(root,manifest,out,8192,settings,'synthetic')
    cfg=yaml.safe_load((out/'swap.yaml').read_text());auth=yaml.safe_load((out/'auth.yaml').read_text())
    assert cfg['models']['local-architect']['env']==['LLAMA_MOE_CACHE_DIRECT_IO='+value]
    assert cfg['globalConcurrencyLimit']==1 and cfg['captureBuffer']==0 and cfg['metricsMaxInMemory']==64
    assert auth['keys'][0]['grants']==['inference','upstream','operator',{'model':'local-architect'}]
    assert '--slots' in cfg['models']['local-architect']['cmd']
    with pytest.raises(ContractError):d.render_trial(root,dict(manifest,runtime_commit=d.PIN),tmp_path/'bad',8192,settings,'synthetic')
    with pytest.raises(ContractError):d.render_trial(root,manifest,tmp_path/'bad2',8192,dict(settings,cache_mib=0),'synthetic')
