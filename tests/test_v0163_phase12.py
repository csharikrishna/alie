"""Phase 1/2 witnesses and controlled installation recovery integrations."""
import asyncio
from collections import namedtuple
import os
from pathlib import Path
import threading
import time
from types import SimpleNamespace
import pytest
from alie import install, model_fetch, lab_deploy
from alie.artifacts import verify_artifacts
from alie.common import ContractError, canonical, read_json, sha256_file
from alie.calibration_measurements import GlobalEvidence, validate_report
from alie.lab_monitor import Watchdog, fingerprint
from alie.worker_tuning import candidates
from test_m2 import profile
from test_v0162_revalidation import sample


@pytest.fixture
def setup_fixture(tmp_path, monkeypatch):
    repo=tmp_path/'repo';repo.mkdir();work=tmp_path/'work';work.mkdir()
    artifact=work/'artifacts';artifact.mkdir(); model=artifact/'worker.gguf';model.write_bytes(b'GGUFsynthetic')
    record={'source':'https://huggingface.co/test/model','revision':'a'*40,'quantization':'Q6_K','files':[{'path':model.name,'bytes':model.stat().st_size,'sha256':sha256_file(model)}]}
    monkeypatch.setattr(install,'model_record',lambda n:record)
    monkeypatch.setattr(install.platform,'system',lambda:'Windows');monkeypatch.setattr(install.platform,'machine',lambda:'AMD64')
    host={'os':'Windows','release':'test','cpu':'test','logical_cpus':4,'ram_total':16*install.GIB,'gpus':[{'uuid':'GPU-test','name':'RTX 3060','driver':'test','vram_total':12*install.GIB}]}
    monkeypatch.setattr(install,'target_gpu',lambda _:(host,'GPU-test'))
    monkeypatch.setattr(install.shutil,'which',lambda _: 'tool')
    monkeypatch.setattr(install.shutil,'disk_usage',lambda _:namedtuple('Disk','total used free')(100*install.GIB,0,100*install.GIB))
    catalog={'snapshots':{'fixture':{'tree_sha256':'a'*64}}}
    (repo/'config').mkdir();(repo/'config/upstream-restored.json').write_bytes(canonical(catalog))
    (work/'source').mkdir()
    monkeypatch.setattr(install,'restore_core',lambda *args:(work/'source',catalog))
    for n in ('llama-server.exe','llama-swap.exe'):(repo/n).write_bytes(n.encode())
    calls=[]
    def build(src,cat,name,*args,**kwargs):
        calls.append(name);return [repo/(install.RUNTIMES[name][1]+'.exe')]
    monkeypatch.setattr(install,'build_or_resume',build)
    monkeypatch.setattr(install,'native_precheck',lambda *a:{'cuda_devices':{'exit_code':0}})
    monkeypatch.setattr(install,'fetch_model',lambda *a:pytest.fail('unexpected fetch'))
    return SimpleNamespace(repo=repo,work=work,host=host,calls=calls,build=build,model=model,record=record)


def test_resume_after_second_native_build_failure(setup_fixture,monkeypatch):
    f=setup_fixture
    def fail_swap(src,cat,name,*args,**kwargs):
        if name==install.CORE[1]:raise ContractError('injected interruption')
        return f.build(src,cat,name,*args,**kwargs)
    monkeypatch.setattr(install,'build_or_resume',fail_swap)
    with pytest.raises(ContractError):install.install(f.repo,f.work)
    receipt=read_json(f.work/'install.json')
    assert receipt['status']=='blocked' and 'runtime_checkpoint' in receipt['stages']
    monkeypatch.setattr(install,'build_or_resume',f.build)
    assert install.install(f.repo,f.work)['status']=='installed_unqualified'
    assert f.calls==list(install.CORE)


def test_repeat_setup_without_build_tools_reuses_staged_bytes(setup_fixture,monkeypatch):
    f=setup_fixture;install.install(f.repo,f.work)
    monkeypatch.setattr(install.shutil,'which',lambda _:None)
    monkeypatch.setattr(install.shutil,'disk_usage',lambda _:namedtuple('Disk','total used free')(100*install.GIB,0,3*install.GIB))
    assert install.install(f.repo,f.work,offline=True)['status']=='installed_unqualified'
    assert f.calls==list(install.CORE)


def test_install_missing_receipt_fails_closed(setup_fixture):
    f=setup_fixture;install.install(f.repo,f.work);(f.work/'install.json').unlink()
    with pytest.raises(ContractError,match='receipt missing'):install.install(f.repo,f.work)
    assert not (f.work/'install.json').exists()


def test_invalid_receipt_preserved(setup_fixture):
    f=setup_fixture;receipt=f.work/'install.json';receipt.write_bytes(b'{}')
    with pytest.raises(ContractError,match='invalid installation receipt'):install.install(f.repo,f.work)
    assert receipt.read_bytes()==b'{}' and not f.calls


def test_resume_rejects_tampered_runtime_without_rebuild(setup_fixture):
    f=setup_fixture;install.install(f.repo,f.work);(f.work/'artifacts/runtime/llama-server.exe').write_bytes(b'bad')
    with pytest.raises(ContractError):install.install(f.repo,f.work)
    assert f.calls==list(install.CORE)


def test_resume_rejects_changed_host(setup_fixture):
    f=setup_fixture;install.install(f.repo,f.work);f.host['gpus'][0]['driver']='changed'
    with pytest.raises(ContractError,match='identity changed'):install.install(f.repo,f.work)
    assert f.calls==list(install.CORE)


def test_bootstrap_marker_blocks_direct_setup(setup_fixture):
    f=setup_fixture;(f.work/'bootstrap.pending').write_text('setup incomplete')
    with pytest.raises(ContractError,match='bootstrap incomplete'):install.install(f.repo,f.work)
    assert not (f.work/'install.json').exists()


def test_bootstrap_handoff_requires_marker(setup_fixture):
    f=setup_fixture
    with pytest.raises(ContractError,match='marker'):install.install(f.repo,f.work,bootstrap_managed=True)
    (f.work/'bootstrap.pending').write_text('setup incomplete')
    assert install.install(f.repo,f.work,bootstrap_managed=True)['status']=='installed_unqualified'
    assert (f.work/'bootstrap.pending').exists()


def test_download_success_flag_cannot_publish_missing_weights(setup_fixture,monkeypatch):
    f=setup_fixture;f.model.unlink();monkeypatch.setattr(install,'fetch_model',lambda *a:{'download_verified':True})
    with pytest.raises(ContractError):install.install(f.repo,f.work)
    assert not (f.work/'worker.manifest.json').exists()


def test_hardlinked_artifact_rejected(tmp_path):
    a=tmp_path/'a';a.write_bytes(b'GGUFtest');b=tmp_path/'b.gguf'
    try:os.link(a,b)
    except OSError:pytest.skip('hard links unavailable')
    with pytest.raises(ContractError,match='unaliased'):verify_artifacts(tmp_path,[{'path':b.name,'bytes':b.stat().st_size,'sha256':sha256_file(b)}],True)


def test_cached_download_no_network(setup_fixture,monkeypatch):
    f=setup_fixture;monkeypatch.setattr(model_fetch,'model_record',lambda _:f.record)
    forbidden=lambda **kw:pytest.fail('cached bytes must not contact network')
    r=model_fetch.fetch_model('worker',f.model.parent,True,api=(forbidden,forbidden,forbidden))
    assert r['cached'] and r['download_verified'] and not r['pointer_verified']


def test_download_stages_and_verifies_before_publish(setup_fixture,monkeypatch):
    f=setup_fixture;good=f.model.read_bytes();f.model.unlink();monkeypatch.setattr(model_fetch,'model_record',lambda _:f.record)
    meta=lambda *a,**kw:SimpleNamespace(commit_hash=f.record['revision'],size=len(good),etag=f.record['files'][0]['sha256'])
    def bad(**kw):
        p=Path(kw['local_dir'])/f.model.name;p.write_bytes(b'wrong');return str(p)
    with pytest.raises(ContractError):model_fetch.fetch_model('worker',f.model.parent,True,api=(lambda **kw:'fake',meta,bad))
    assert not f.model.exists()
    # Repair the staged bytes explicitly (simulates a resumed completed transfer).
    stage=f.model.parent/'.model-downloads'/('worker-'+f.record['revision'])/f.model.name
    stage.write_bytes(good)
    r=model_fetch.fetch_model('worker',f.model.parent,True,api=(lambda **kw:'fake',meta,lambda **kw:pytest.fail('already verified staged bytes')))
    assert r['download_verified'] and f.model.read_bytes()==good and not stage.exists()


def test_launch_refuses_receipt_claiming_approval(setup_fixture,monkeypatch):
    f=setup_fixture;install.install(f.repo,f.work);p=f.work/'install.json';r=read_json(p);r['production_approved']=True;p.write_bytes(canonical(r))
    monkeypatch.setattr(install,'installed_manifest',lambda *a:pytest.fail('unqualified receipt must be checked first'))
    with pytest.raises(ContractError):install.launch_worker(f.work,f.work/'peaks.json')


def test_tuned_profile_bound_to_managed_start(setup_fixture,monkeypatch):
    f=setup_fixture;r=install.install(f.repo,f.work);manifest=read_json(f.work/'worker.manifest.json')
    settings=candidates(4,'gpu_layers')[1];p=lab_deploy.trial_profile(manifest,8192,settings,None,fingerprint(f.host,'GPU-test'),profile().record['peaks'],2048)
    pp=f.work/'reviewed.json';pp.write_bytes(canonical(p));sp=f.work/'settings.json';sp.write_bytes(canonical(settings))
    monkeypatch.setattr('alie.hardware.preflight',lambda *a:None)
    got=[]
    def run(*args,**kw):got.append(args);kw['on_ready']()
    monkeypatch.setattr(lab_deploy,'run_windows',run)
    install.launch_worker(f.work,managed=True,reviewed_profile=pp,worker_settings=sp)
    assert got[0][3]==p and got[0][7]==settings
    assert read_json(f.work/'lifecycle.json')['state']=='stopped'
    sp.write_bytes(canonical(candidates(4,'gpu_layers')[2]))
    with pytest.raises(ContractError,match='does not match'):install.launch_worker(f.work,managed=True,reviewed_profile=pp,worker_settings=sp)
    assert len(got)==1


@pytest.mark.parametrize('t',[100,106])
def test_calibration_rejects_duplicate_or_large_sample_gap(t):
    p=profile();e=GlobalEvidence(p,sample(p))
    with pytest.raises(ContractError):e.observe(sample(p,t))


def test_calibration_baseline_reserve_rejected():
    p=profile();row=sample(p);row['ram']=1
    with pytest.raises(ContractError):GlobalEvidence(p,row)


def test_calibration_report_rejects_sparse_evidence():
    p=profile();e=GlobalEvidence(p,sample(p));e.observe(sample(p,101));r=e.report();r['max_sample_gap_s']=100
    with pytest.raises(ContractError):validate_report(r,p)


def test_watchdog_serializes_sampler_calls():
    guard=threading.Lock();active=0;maximum=0
    def sampler():
        nonlocal active,maximum
        with guard:active+=1;maximum=max(maximum,active)
        time.sleep(.04)
        with guard:active-=1
        return {'t':time.monotonic(),'ram':2**34,'vram':2**34,'commit':2**34}
    async def run():
        w=Watchdog(sampler)
        await asyncio.gather(*(w.read() for _ in range(5)))
    asyncio.run(run());assert maximum==1
