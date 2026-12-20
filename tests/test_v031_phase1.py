import os
import sys
import time
import subprocess
from types import SimpleNamespace
from pathlib import Path
import pytest
import psutil
from alie import resource_profile as rp, wddm
from alie.common import ContractError,canonical


def row(t, *, free=300, child=False, missing=False, gpu=True):
    p={'pid':123,'created':1.0,'name':'controller','cpu_seconds':t,'rss_bytes':100,'uss_bytes':20,'pss_bytes':30,'private_bytes':None,'read_bytes':int(t*10),'write_bytes':0}
    return {'monotonic_s':t,'processes':[p]+([dict(p,pid=124)] if child else []),'unobserved_pids':[999] if missing else [],'tree_rss_sum_bytes':None if missing else 100,'global_gpus':[{'uuid':'GPU-X','name':'test','vram_total':400,'vram_free':free,'temperature_c':40}] if gpu else None}


def test_gpu_summary_missing_not_zero():
    r=rp.summary([row(1,gpu=False),row(2),row(3,free=250)])['global_gpu_by_uuid'][0]['dedicated_used_bytes']
    assert r['initial'] is None and r['last']==150 and r['missing_samples']==1 and r['peak_observed']==150 and r['end_minus_start'] is None


def test_per_identity_process_summary():
    r=rp.summary([row(1),row(2,child=True),row(3)])
    child=r['process_by_identity'][1]['rss_bytes'];assert child['initial'] is None and child['last'] is None and child['samples']==1 and child['missing_samples']==2
    assert r['cpu_percent_one_core_equivalent'] is None


def test_cpu_io_intervals():
    r=rp.summary([row(1),row(2),row(3,missing=True),row(4)])
    assert r['cpu_percent_one_core_equivalent']['mean']==100 and r['cpu_percent_one_core_equivalent']['missing_samples']==2
    assert r['io_bytes_per_second']['read_bytes']['mean']==10


@pytest.mark.parametrize('t',[1,0,float('nan')])
def test_invalid_chronology(t):
    with pytest.raises(ContractError):rp.summary([row(1),dict(row(2),monotonic_s=t)])


def test_percentiles_require_samples():
    assert rp._stats(list(range(19)),19)['p95'] is None
    assert rp._stats(list(range(20)),20)['p95']==18
    assert rp._stats(list(range(100)),100)['p99']==98


def test_partial_collection(monkeypatch):
    def sample(*a,**k):
        if a[1] is not None:raise ContractError('exited')
        return dict(row(1),created=1.,sample_duration_s=0.)
    monkeypatch.setattr(rp,'sample_tree',sample);monkeypatch.setattr(rp.time,'sleep',lambda _:None)
    r=rp.collect(123,count=3,allow_partial=True)
    assert not r['collection_complete'] and r['sample_count']==1 and r['requested_count']==3
    with pytest.raises(ContractError):rp.collect(123,count=3)


def test_disk_category_order(tmp_path):
    for name in ['backup/db.sqlite','artifacts/.model-downloads/model.gguf','artifacts/model.gguf']:
        p=tmp_path/name;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'123')
    r=rp.disk_inventory(tmp_path)
    assert set(r['categories'])=={'backups','partial_downloads','model_weights'} and r['total_logical_bytes']==9


def test_report_no_overwrite(tmp_path):
    p=tmp_path/'out.json';rp.write_report(p,{'a':1})
    with pytest.raises(ContractError):rp.write_report(p,{'a':2})
    assert p.read_bytes()==canonical({'a':1})


def test_report_race(tmp_path,monkeypatch):
    p=tmp_path/'out.json';real=os.link
    def race(src,dst):Path(dst).write_bytes(b'other');return real(src,dst)
    monkeypatch.setattr(rp.os,'link',race)
    with pytest.raises(FileExistsError):rp.write_report(p,{'a':1})
    assert p.read_bytes()==b'other' and list(tmp_path.iterdir())==[p]


def test_managed_runtime_real_subprocess(tmp_path):
    from alie.lifecycle import read_state
    p=subprocess.Popen([sys.executable,'-c','import time; time.sleep(30)'])
    try:
        state={'schema':1,'pid':p.pid,'created':psutil.Process(p.pid).create_time(),'run_id':'a'*32,'state':'running'}
        (tmp_path/'lifecycle.json').write_bytes(canonical(state))
        result=rp.profile_runtime(tmp_path,count=1)
        assert result['managed_run_id']=='a'*32 and result['same_run_still_live'] and result['active_model_identity'] is None
        assert result['samples'][0]['pid']==p.pid and result['runtime_start_authorized'] is False
        state['created']-=1;(tmp_path/'lifecycle.json').write_bytes(canonical(state))
        with pytest.raises(ContractError):rp.profile_runtime(tmp_path,count=1)
    finally:p.terminate();p.wait(timeout=5)


def test_gpu_batch_query(monkeypatch,tmp_path):
    monkeypatch.setattr(wddm,'os',SimpleNamespace(name='nt',environ={'SystemRoot':str(tmp_path)}))
    class Proc:
        def __init__(self,pid):self.pid=pid
        def create_time(self):return float(self.pid)
        def is_running(self):return True
        def status(self):return 'running'
    monkeypatch.setattr(wddm.psutil,'Process',Proc)
    calls=[]
    def run(args,**kwargs):
        calls.append(args)
        return SimpleNamespace(stdout=canonical([{'Name':f'pid_{pid}_luid_0x0_0x1_phys_0','DedicatedUsage':123,'SharedUsage':45,'TotalCommitted':200} for pid in (10,20)]))
    result=wddm.tree_counters([{'pid':10,'created':10.},{'pid':20,'created':20.}],runner=run)
    assert len(calls)==1 and all(x['state']=='measured_counter' and x['wddm_budget_bytes'] is None for x in result)
    assert result[0]['rows'][0]['shared_usage_bytes']==45
    # Unrequested row invalidates the batch, not a false zero.
    r=wddm.tree_counters([{'pid':10,'created':10.}],runner=run)
    assert r[0]['state']=='unavailable' and not r[0]['rows']


def test_process_gpu_summary_separate():
    r=row(1);r['process_gpu_counters']=[{'pid':123,'process_created':1.,'state':'measured_counter','rows':[{'adapter_luid':'0x0_0x1','physical_adapter':0,'dedicated_usage_bytes':50,'shared_usage_bytes':25,'committed_bytes':90}]}]
    s=rp.summary([r,row(2)])['process_gpu_by_adapter'][0]
    assert s['shared_usage_bytes']['initial']==25 and s['shared_usage_bytes']['last'] is None
    assert s['committed_bytes']['peak_observed']==90


def test_cli_resources_and_profile(tmp_path,capsys):
    from alie.cli import main
    p=tmp_path/'r.json';assert main(['resources','--samples','1','--json','--out',str(p)])==0 and p.is_file()
    assert main(['resources','--samples','1','--out',str(p)])==1
    assert main(['profile-runtime','--work',str(tmp_path),'--samples','1','--out',str(tmp_path/'missing.json')])==1


def test_software_profile_real_sql_and_call_evidence():
    from alie.phase1_audit import run,inventory
    r=run(100,3)
    assert r['cases']['archive']['sql_statements']==2
    assert len(r['cases']['archive']['query_plans'])==2
    assert all(c['cprofile']['total_calls']>0 and c['python_peak_traced_bytes']>0 for c in r['cases'].values())
    assert r['profiler_overhead']['tree_sample_median_s']>0 and not r['runtime_start_authorized']
    assert inventory(Path(__file__).resolve().parents[1])['module_count']>80


def test_system_commit_pages_distinct():
    from alie.windows_performance import commit_bytes
    r=commit_bytes(80,100,120,4096)
    assert r['commit_available_bytes']==20*4096 and r['committed_bytes']==80*4096
    assert r['commit_peak_since_boot_bytes']==120*4096
    with pytest.raises(ContractError):commit_bytes(101,100,120,4096)


def test_native_buffer_report_not_admission(tmp_path):
    from alie.native_memory_report import import_report
    p=tmp_path/'native.jsonl'
    r={'kind':'device','name':'CUDA0','description':'fixture','total':4096,'free':2200,'self':1501,'model':1000,'context':200,'compute':300,'unaccounted':395}
    event={'type':'fit_memory_breakdown','data':{'unit':'MiB','rows':[r]}}
    p.write_bytes(canonical({'msg':'private fixture secret'})+b'\n'+canonical(event)+b'\n')
    out=import_report(p);assert out['events'][0][0]['model']==1000 and not out['runtime_start_authorized'] and 'private fixture secret' not in str(out)
    r['self']=100;p.write_bytes(canonical(event)+b'\n')
    with pytest.raises(ContractError):import_report(p)
