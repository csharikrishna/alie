import asyncio
import os
import pytest
from alie.common import ContractError, canonical, digest
from alie import calibration, hardware
from alie.calibration_measurements import GlobalEvidence, validate_report
from alie.governor import RESERVE
from alie.lab_monitor import Watchdog
from alie.resource_gate import ResourceGate
from test_core import snap
from test_m2 import profile
from test_v016_operations import result


@pytest.mark.parametrize('change', ['duplicate','impossible','hot','invalid_time','ram'])
def test_preflight_rejects_inconsistent_data(change):
    s=snap()
    if change=='duplicate':s['gpus'].append(dict(s['gpus'][0]))
    elif change=='impossible':s['gpus'][0]['vram_free']=s['gpus'][0]['vram_total']+1
    elif change=='hot':s['gpus'][0]['temperature_c']=90
    elif change=='invalid_time':s['measured_monotonic']=True
    else:s['ram_total']=s['ram_available']-1
    with pytest.raises(ContractError):hardware.preflight(s,'GPU-a',1,1,1,1 if change=='invalid_time' else 101)


@pytest.mark.parametrize('row',['GPU-a,GPU,d,100,101,20','GPU-a,GPU,d,100,50,20\nGPU-a,GPU,d,100,50,20',''])
def test_invalid_gpu_inventory(row):
    with pytest.raises(ContractError):hardware.parse_gpu_inventory(row)


def test_gpu_inventory_valid():
    r=hardware.parse_gpu_inventory('GPU-a, GPU, driver, 100, 50, N/A')
    assert r[0]['vram_free']==50*hardware.MIB and r[0]['temperature_c'] is None


def test_resource_gate_rejects_hardlink(tmp_path):
    a=tmp_path/'a';a.write_bytes(b'keep')
    try:os.link(a,tmp_path/'lock')
    except OSError:pytest.skip('hardlink unavailable')
    with pytest.raises(ContractError):
        with ResourceGate(tmp_path/'lock'):pass
    assert a.read_bytes()==b'keep'


def test_db_rejects_hardlink(tmp_path):
    from alie.agent_store import AgentStore
    AgentStore(tmp_path/'a')
    try:os.link(tmp_path/'a',tmp_path/'b')
    except OSError:pytest.skip('hardlink unavailable')
    with pytest.raises(ContractError):AgentStore(tmp_path/'b')


def test_watchdog_rejects_negative_reservation():
    async def go():
        w=Watchdog(lambda:{'t':100,'ram':2**33,'vram':2**33,'commit':2**33},clock=lambda:101)
        with pytest.raises(ContractError):await w.check({'ram':-1,'vram':0,'commit':0})
    asyncio.run(go())


def test_calibration_plan_rejects_mixed_runtime():
    a,b=profile(),profile(context=16384,runtime_hash='9'*64)
    with pytest.raises(ContractError):calibration.plan([a.record,b.record],a.id)


def test_calibration_rejects_noncomparable_prompt_counts(tmp_path):
    a,b=profile(),profile(context=16384)
    def trial(p,*_):
        r=result(p)
        if p.id==b.id:r['measurements'][0]['prompt_tokens']+=1
        return r
    r=calibration.execute([a.record,b.record],a.id,tmp_path/'run',trial)
    assert not r['completed'] and r['recommended_profile'] is None


def test_calibration_physical_evidence_required(tmp_path):
    a=profile()
    r=calibration.execute([a.record],a.id,tmp_path/'run',lambda p,*_:result(p,environment='windows_lab'))
    assert not r['completed'] and 'resource evidence' in r['detail']


def sample(p,t=100,decline=0):
    return {'host_hash':p.host_hash,'t':t,**{k:RESERVE[k]+4*1024**3-decline for k in ('ram','vram','commit')}}


def test_global_calibration_evidence_valid_and_advisory(tmp_path):
    a=profile();e=GlobalEvidence(a,sample(a));e.observe(sample(a,101,256*hardware.MIB));e.observe(sample(a,102,128*hardware.MIB))
    report=e.report();assert report['observed_decline_bytes']['ram']==256*hardware.MIB and report['wddm_budget_bytes'] is None
    assert validate_report(report,a)==digest(report)
    r=calibration.execute([a.record],a.id,tmp_path/'run',lambda p,*_:result(p,resource_evidence=report))
    assert r['completed'] and not r['runtime_start_authorized']


def test_resource_ceiling_exceeded_rejects_candidate(tmp_path):
    a=profile();e=GlobalEvidence(a,sample(a));e.observe(sample(a,101,2*1024**3))
    r=calibration.execute([a.record],a.id,tmp_path/'run',lambda p,*_:result(p,resource_evidence=e.report()))
    assert not r['completed'] and 'ceiling' in r['detail']


def test_resource_sample_must_be_ordered_and_host_bound():
    a=profile();e=GlobalEvidence(a,sample(a));e.observe(sample(a,101))
    with pytest.raises(ContractError):e.observe(sample(a,99))
    with pytest.raises(ContractError):e.observe(dict(sample(a,102),host_hash='0'*64))


def test_setup_plan_missing_readonly(tmp_path):
    from alie.install_plan import plan_setup
    work=tmp_path/'missing';r=plan_setup(work,offline=True)
    assert not work.exists() and r['missing_weight_bytes']>0 and not r['prerequisite_checks_passed']


def test_invalid_offline_type_rejected_before_writes(tmp_path):
    from alie.install import install
    with pytest.raises(ContractError,match='offline'):install(tmp_path,tmp_path/'work',offline='false')
    assert not (tmp_path/'work').exists()


def test_backup_set_actual_sqlite_and_tamper(tmp_path):
    from alie.backup_set import create_set,verify_set
    from alie.agent_store import AgentStore
    from alie.knowledge_store import KnowledgeStore
    a=tmp_path/'a.db';k=tmp_path/'k.db';AgentStore(a);KnowledgeStore(k,'workspace')
    entries=[{'name':'agents','domain':'agent','source':str(a)},{'name':'knowledge','domain':'knowledge','source':str(k)}]
    dest=tmp_path/'bundle';r=create_set(dest,entries,offline_reviewed=True)
    assert verify_set(dest,r['manifest_sha256'])['entries']==2 and not r['manifest']['cross_database_atomic']
    with (dest/'agents.sqlite').open('ab') as f:f.write(b'changed')
    with pytest.raises(ContractError):verify_set(dest,r['manifest_sha256'])


def test_backup_set_failed_source_does_not_publish(tmp_path):
    from alie.backup_set import create_set
    from alie.agent_store import AgentStore
    a=tmp_path/'a.db';AgentStore(a);b=tmp_path/'b.db';b.write_bytes(b'not sqlite')
    entries=[{'name':'a','domain':'agent','source':str(a)},{'name':'b','domain':'agent','source':str(b)}]
    import sqlite3
    with pytest.raises((ContractError,sqlite3.Error)):create_set(tmp_path/'bundle',entries,offline_reviewed=True)
    assert not (tmp_path/'bundle').exists()


def test_bounded_json_rejects_directory(tmp_path):
    from alie.knowledge_cli import read_json_bounded
    with pytest.raises(ContractError):read_json_bounded(tmp_path)


@pytest.mark.parametrize('axis',['gpu_layers','threads','batch','ubatch','kv','flash'])
def test_worker_tuning_one_axis(axis):
    from alie.worker_tuning import candidates
    rows=candidates(12,axis);anchor=rows[0]
    assert 2<=len(rows)<=4
    assert all({k for k in anchor if row[k]!=anchor[k]}<={axis} for row in rows)


def test_worker_tuning_renders_verified_flags(tmp_path,monkeypatch):
    from alie import lab_deploy as d
    from alie.worker_tuning import candidates,make_plan
    from test_core import artifact
    root=tmp_path/'artifacts';root.mkdir()
    native=artifact(root,'native/llama-server.exe',b'test');swap=artifact(root,'swap/llama-swap.exe',b'test2');model=artifact(root,'model.gguf',b'GGUFtest')
    monkeypatch.setattr(d,'verify_worker_identity',lambda m:None)
    manifest={'schema':1,'runtime_commit':d.PIN,'swap_commit':d.SWAP_PIN,'runtime_files':[native],'swap_files':[swap],'model_files':[model],'model_source':'synthetic','model_revision':'a'*40,'quantization':'Q6_K'}
    settings=candidates(12,'gpu_layers')[1];a=profile()
    r=d.render_trial(root,manifest,tmp_path/'lab',8192,settings)['record'];argv=r['argv']
    assert argv[argv.index('--n-gpu-layers')+1]=='24' and argv[argv.index('--fit')+1]=='off'
    assert argv[argv.index('--threads')+1]=='8'
    recipe=candidates(12,'gpu_layers');p=make_plan(manifest,a.host_hash,12,'gpu_layers',{digest(s):a.record['peaks'] for s in recipe})
    assert len(p['profiles'])==4 and len(p['worker_settings'])==4
    assert len({x['config_hash'] for x in p['profiles']})==4
    with pytest.raises(ContractError):make_plan(manifest,a.host_hash,12,'gpu_layers',{})
    with pytest.raises(ContractError):d.render_trial(root,manifest,tmp_path/'bad',8192,dict(settings,threads=0))
    assert not (tmp_path/'bad').exists()


def test_vulnerability_scan_rejects_unapproved_or_missing_scanner(tmp_path,monkeypatch):
    from alie import vulnerability_scan as v
    target=tmp_path/'scan.json'
    with pytest.raises(ContractError,match='authorization'):v.scan(target)
    monkeypatch.setattr(v.importlib.util,'find_spec',lambda _:None)
    with pytest.raises(ContractError,match='not installed'):v.scan(target,allow_network=True)
    assert not target.exists()


def test_vulnerability_report_distinguishes_findings_and_skips():
    from alie.vulnerability_scan import summarize
    data={'dependencies':[{'name':'fixture','version':'1','vulns':[{'id':'TEST-1'}]},{'name':'other','skip_reason':'unsupported'}]}
    r=summarize(canonical(data),1);assert r['findings']==1 and not r['scan_complete'] and not r['production_approved']
    with pytest.raises(ContractError):summarize(canonical(data),0)
    r=summarize(canonical({'dependencies':[{'name':'other','skip_reason':'unsupported'}]}),0)
    assert r['status']=='partial'


def test_runtime_environment_does_not_inherit_secrets(tmp_path):
    from alie.winjob import runtime_environment
    env=runtime_environment({'SystemRoot':r'C:\Windows','PATH':'untrusted','OPENAI_API_KEY':'secret','AWS_ACCESS_KEY_ID':'secret','HF_TOKEN':'secret','TEMP':'temp'},tmp_path)
    assert set(env)=={'SystemRoot','PATH','TEMP'} and 'untrusted' not in env['PATH']


def test_lifecycle_rejects_invalid_transitions(tmp_path):
    from alie.lifecycle import ForegroundRun,read_state
    r=ForegroundRun(tmp_path)
    with pytest.raises(ContractError):r.publish('ready')
    r.publish('stopped')
    with pytest.raises(ContractError):r.publish('running')
    assert read_state(tmp_path)['state']=='stopped'


def test_restore_set_verifies_before_publication(tmp_path):
    from alie.backup_set import create_set,restore_set,verify_set
    from alie.agent_store import AgentStore
    a=tmp_path/'a.db';AgentStore(a)
    entries=[{'name':'a','domain':'agent','source':str(a)}]
    src=tmp_path/'source';r=create_set(src,entries,offline_reviewed=True);expected=r['manifest_sha256']
    with pytest.raises(ContractError):restore_set(src,tmp_path/'restore','0'*64,offline_reviewed=True)
    assert not (tmp_path/'restore').exists()
    assert restore_set(src,tmp_path/'restore',expected,offline_reviewed=True)['restored']
    assert verify_set(tmp_path/'restore',expected)['verified']
    with pytest.raises(ContractError):restore_set(src,tmp_path/'restore',expected,offline_reviewed=True)
