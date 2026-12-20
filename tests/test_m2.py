import copy, hashlib, json
from concurrent.futures import ThreadPoolExecutor
import pytest
from alie.common import ContractError, safe_relative, digest
from alie.artifacts import verify_artifacts
from alie.profiles import Profile, assess, rank, GATES
from alie.governor import evaluate, context_check, RESERVE, MIB
from alie.ledger import Ledger
from alie.controller import Simulation
from alie.registry import Registry
from alie.protocol import Completion
from alie.hardware import preflight
from test_core import artifact, snap

@pytest.mark.parametrize('path',['CON','foo/NUL.txt','a//b','a./b','a /b','COM¹.txt','x?y','a/./b','a\x00b'])
def test_windows_paths(tmp_path,path):
    with pytest.raises(ContractError):safe_relative(tmp_path,path)

def test_inconsistent_shards(tmp_path):
    x=artifact(tmp_path,'m-00001-of-00001.gguf',b'GGUFtest')
    y=artifact(tmp_path,'m-00001-of-00002.gguf',b'GGUFtest')
    with pytest.raises(ContractError,match='inconsistent'):verify_artifacts(tmp_path,[x,y],True)

@pytest.mark.parametrize('calls',[{},'bad',[1],[{'index':0,'function':[]}],[{'index':True}]])
def test_bad_calls(calls):
    c=Completion('local-worker')
    with pytest.raises(ContractError):c._delta({'tool_calls':calls})

@pytest.mark.parametrize('free',[None,float('nan'),True,'100'])
def test_invalid_headroom(free):
    s=snap();s['ram_available']=free
    with pytest.raises(ContractError):preflight(s,'GPU-a',0,0,0,101)

def profile(**kwargs):
    return Profile.parse(dict(schema=1,alias='local-worker',model_hash='a'*64,runtime_hash='b'*64,host_hash='c'*64,config_hash='d'*64,context=8192,output=2048,peaks={p:{k:1024*MIB if p=='cold' else 256*MIB for k in RESERVE} for p in ('cold','warm','decode')},**kwargs)) if not kwargs else Profile.parse(dict(profile().record,**kwargs))

def evidence(p,**kwargs):
    return dict(dict(schema=1,profile_id=p.id,fixture_hash='1'*64,environment='simulated',gates=dict.fromkeys(GATES,True),prompts=30,tool_trials=100,tool_valid=100,task_trials=12,task_passed=12,ooms=0,ttft_p95_s=2,decode_tps=20,task_wall_s=100,peak_ram=4000*MIB,peak_vram=9000*MIB,evidence_hash='2'*64),**kwargs)

def snapshot(p,extra=2048*MIB):
    return dict(monotonic_s=100,host_hash=p.host_hash,complete=True,headroom_bytes={k:v+extra for k,v in RESERVE.items()})

def test_profile_digest_stable():
    p=profile();assert Profile.parse(p.record).id==p.id
    p.record['context']=16384
    with pytest.raises(ContractError):p.peak('cold')

@pytest.mark.parametrize('kwargs',[{'context':65536},{'output':0},{'schema':True},{'model_hash':'x'*64},{'alias':'cloud'}])
def test_invalid_profile(kwargs):
    with pytest.raises(ContractError):profile(**kwargs)

def test_simulation_never_qualifies():
    p=profile();a=assess(p,evidence(p));assert not a['gate_pass'] and not a['production_approved']
    assert rank([(p,evidence(p))])['recommended_profile'] is None

def test_physical_report_advisory_only():
    p=profile();a=assess(p,evidence(p,environment='physical_windows_rtx3060'));assert a['gate_pass'] and not a['production_approved']

@pytest.mark.parametrize('changes',[{'tool_valid':97},{'task_passed':11},{'ooms':1},{'prompts':29},{'decode_tps':14.9},{'ttft_p95_s':0}])
def test_evidence_gates(changes):
    p=profile();assert not assess(p,evidence(p,environment='physical_windows_rtx3060',**changes))['gate_pass']

def test_rank_comparable():
    p=profile();q=profile(runtime_hash='e'*64)
    r=rank([(p,evidence(p,environment='physical_windows_rtx3060')),(q,evidence(q,environment='physical_windows_rtx3060',task_wall_s=80))]);assert r['recommended_profile']==q.id and not r['production_approved']
    with pytest.raises(ContractError,match='non-comparable'):rank([(p,evidence(p)),(q,evidence(q,fixture_hash='3'*64))])

def test_architect_gated():
    p=profile(alias='local-architect');assert not assess(p,evidence(p,environment='physical_windows_rtx3060'))['gate_pass']

def test_cold_warm_distinct():
    p=profile();s=snapshot(p,512*MIB)
    assert evaluate(p,'cold',s,101)['action']=='reject'
    assert evaluate(p,'warm',s,101)['action']=='admit_policy_only'

@pytest.mark.parametrize('kind',['stale','wrong_host','unknown_wddm','unknown_probe','bad_value'])
def test_fail_closed_snapshot(kind):
    p=profile();s=snapshot(p);now=101
    if kind=='stale':now=103
    elif kind=='wrong_host':s['host_hash']='0'*64
    elif kind=='unknown_wddm':del s['headroom_bytes']['wddm']
    elif kind=='unknown_probe':s['complete']=False
    else:s['headroom_bytes']['ram']=True
    assert evaluate(p,'warm',s,now)['action']=='reject'
    assert evaluate(p,'decode',s,now,busy=True)['action']=='cancel_and_reconcile'

def test_pressure():
    p=profile();s=snapshot(p);s['headroom_bytes']['ram']=1500*MIB
    assert evaluate(p,'decode',s,101,busy=True)['action']=='drain'
    s['headroom_bytes']['ram']=1
    assert evaluate(p,'decode',s,101,busy=True)['action']=='cancel_and_reconcile'

def test_context():
    p=profile();assert context_check(p,6144,2048,8192)==8192
    with pytest.raises(ContractError):context_check(p,6145,2048,8192)
    with pytest.raises(ContractError):context_check(p,3000,2048,4096)

@pytest.fixture
def ready(tmp_path):
    p=profile();l=Ledger(tmp_path/'state.db');assert l.status()['state']=='RECOVERING'
    assert l.recover(quiescent=True);l.stage(p.id);assert l.finish_activation(smoke_pass=True,quiescent=True)
    return l,p

def queue(l,p,**kwargs):return l.enqueue(p.id,l.status()['epoch'],kwargs.pop('body_bytes',100),**kwargs)

def test_one_lease_fifo(ready):
    l,p=ready;a=queue(l,p);b=queue(l,p)
    assert not l.grant(b)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results=list(pool.map(lambda _:Ledger(l.path).grant(a),range(2)))
    assert sorted(results)==[False,True] and not l.grant(b)
    l.begin_preparation(a);l.dispatch(a);assert l.finish(a,protocol_complete=True,quiescent=True);assert l.grant(b)

def test_failed_cleanup_keeps_lease(ready):
    l,p=ready;a=queue(l,p);b=queue(l,p);assert l.grant(a);l.begin_preparation(a);l.dispatch(a)
    assert not l.finish(a,protocol_complete=True,quiescent=False)
    assert l.status()['owner']==a and l.status()['state']=='QUARANTINED' and not l.grant(b)
    assert not l.recover(quiescent=False);assert l.recover(quiescent=True)
    assert l.request(a)['state']=='UNKNOWN' and l.request(b)['state']=='UNKNOWN' and l.status()['owner'] is None

def test_cancel_active(ready):
    l,p=ready;a=queue(l,p);b=queue(l,p);l.grant(a);l.begin_preparation(a);l.dispatch(a);assert l.cancel(a)
    assert not l.grant(b);assert not l.finish(a,protocol_complete=True,quiescent=True)
    assert l.request(a)['state']=='CANCELLED';assert l.grant(b)

def test_cancel_queued(ready):
    l,p=ready;a=queue(l,p);b=queue(l,p);assert l.cancel(a);assert l.grant(b)

def test_queue_capacity(ready):
    l,p=ready
    for _ in range(4):queue(l,p,body_bytes=4*1024**2)
    with pytest.raises(ContractError,match='capacity'):queue(l,p)

def test_queue_count(ready):
    l,p=ready
    for _ in range(8):queue(l,p)
    with pytest.raises(ContractError,match='capacity'):queue(l,p)

def test_queue_timeout(ready):
    l,p=ready;a=queue(l,p,now=100,ttl=1);assert not l.grant(a,now=101);assert l.request(a)['outcome']=='queue_timeout'

def test_stale_epoch(ready):
    l,p=ready;a=queue(l,p);l.stage(p.id);l.finish_activation(smoke_pass=True,quiescent=True)
    assert l.request(a)['outcome']=='stale_epoch';assert not l.grant(a)

def test_failed_activation(ready):
    l,p=ready;old=l.status();l.stage('f'*64);assert not l.finish_activation(smoke_pass=False,quiescent=True)
    assert l.status()['profile']==old['profile'] and l.status()['state']=='QUARANTINED'

def test_restart_never_replays(ready):
    l,p=ready;a=queue(l,p);l.grant(a);l.begin_preparation(a);l.dispatch(a);l.restart();assert l.status()['state']=='RECOVERING'
    assert not l.grant(a);l.recover(quiescent=True);assert l.request(a)['state']=='UNKNOWN'

def test_switch_while_busy_rejected(ready):
    l,p=ready;a=queue(l,p);l.grant(a)
    with pytest.raises(ContractError,match='drained'):l.stage('f'*64)

class Fake:
    environment='simulated'
    def __init__(self,p):self.p=p;self.trace=[];self.idle=True;self.count=100;self.bad=False
    def snapshot(self):self.trace.append('snapshot');s=snapshot(self.p);s['complete']=not self.bad;return s
    def phase(self,p):return 'cold'
    def prepare(self,p):self.trace.append('prepare')
    def input_tokens(self,body):self.trace.append('count');return self.count,8192
    def generate(self,body,poll):self.trace.append('generate');poll();return True
    def reconcile(self):self.trace.append('reconcile');return self.idle

def test_full_simulated_path(ready):
    l,p=ready;a=queue(l,p);l.grant(a);f=Fake(p)
    r=Simulation(l,f,clock=lambda:101).run_granted(a,p,{'model':p.alias,'max_tokens':100,'messages':[{'role':'user','content':'fixture'}]})
    assert r['state']=='SUCCEEDED' and f.trace==['snapshot','prepare','snapshot','count','snapshot','generate','snapshot','reconcile']

def test_no_generation_on_context_failure(ready):
    l,p=ready;a=queue(l,p);l.grant(a);f=Fake(p);f.count=8192
    with pytest.raises(ContractError):Simulation(l,f,clock=lambda:101).run_granted(a,p,{'model':p.alias,'max_tokens':100,'messages':[{'role':'user','content':'fixture'}]})
    assert 'generate' not in f.trace and l.status()['owner'] is None

def test_no_generation_on_bad_telemetry(ready):
    l,p=ready;a=queue(l,p);l.grant(a);f=Fake(p);f.bad=True;f.idle=False
    with pytest.raises(ContractError):Simulation(l,f,clock=lambda:101).run_granted(a,p,{'model':p.alias,'max_tokens':100,'messages':[{'role':'user','content':'fixture'}]})
    assert 'prepare' not in f.trace and l.status()['state']=='QUARANTINED'

def test_live_adapter_rejected(ready):
    l,p=ready;f=Fake(p);f.environment='physical_windows_rtx3060'
    with pytest.raises(ContractError):Simulation(l,f)

def test_registry_roundtrip(tmp_path):
    r=Registry(tmp_path/'registry');root=tmp_path/'artifacts'
    model=dict(schema=1,source='https://huggingface.co/example/model',revision='1'*40,lineage='fixture',quantization='Q6_K',template_hash='a'*64,tokenizer_hash='b'*64,license='MIT',files=[artifact(root,'m.gguf',b'GGUFtest')],capabilities={'tools':True})
    runtime=dict(schema=1,name='llama.cpp',commit='1'*40,platform='windows-x64',build_flags=['CUDA'],adapter_version='fixture',license='MIT',files=[artifact(root,'server.exe',b'test')],capabilities={'tools':True})
    m=r.add_manifest('models',model,root);rt=r.add_manifest('runtimes',runtime,root)
    p=profile(model_hash=m,runtime_hash=rt);assert r.add_profile(p.record)==p.id
    assert not r.add_evidence(evidence(p))['verdict']['production_approved']
    (r.root/'models'/f'{m}.json').write_text('{}')
    with pytest.raises(ContractError,match='integrity'):r.get('models',m)

def base_request(p):return {'model':p.alias,'messages':[{'role':'user','content':'hello'}]}

def test_request_defaults():
    from alie.requests import normalize
    p=profile();assert normalize(json.dumps(base_request(p)).encode(),p)['max_tokens']==2048

@pytest.mark.parametrize('extra',[{'extra_body':{}},{'max_tokens':True},{'max_tokens':2049},{'max_tokens':1,'max_completion_tokens':1},{'stream':'true'},{'parallel_tool_calls':True},{'n':2},{'temperature':3},{'stream_options':{'include_usage':True}},{'tool_choice':'required'},{'messages':[{'role':'user','content':[]}]}])
def test_request_reject(extra):
    from alie.requests import normalize_body
    p=profile()
    with pytest.raises(ContractError):normalize_body(dict(base_request(p),**extra),p)

def test_request_remote_schema_rejected():
    from alie.requests import normalize_body
    from alie.probe import TOOL
    p=profile();tool=copy.deepcopy(TOOL);tool['function']['parameters']['properties']['key']={'$ref':'https://example.invalid/schema'}
    with pytest.raises(ContractError,match='references'):normalize_body(dict(base_request(p),tools=[tool]),p)

def test_request_historical_calls():
    from alie.requests import normalize_body
    p=profile();b=base_request(p);b['messages'] += [{'role':'assistant','content':None,'tool_calls':[{'id':'x','type':'function','function':{'name':'tool','arguments':'{}'}}]},{'role':'tool','content':'result','tool_call_id':'x'}]
    assert normalize_body(b,p)['messages']==b['messages']
    b['messages'][-1]['tool_call_id']='different'
    with pytest.raises(ContractError,match='unmatched'):normalize_body(b,p)

def test_busy_pressure_cancels_and_quarantines(ready):
    l,p=ready;a=queue(l,p);l.grant(a);f=Fake(p)
    def generate(body,poll):f.bad=True;f.idle=False;poll();return True
    f.generate=generate
    with pytest.raises(ContractError,match='pressure'):Simulation(l,f,clock=lambda:101).run_granted(a,p,base_request(p))
    assert l.status()['state']=='QUARANTINED' and l.status()['owner']==a

def test_reconcile_exception_quarantines(ready):
    l,p=ready;a=queue(l,p);l.grant(a);f=Fake(p)
    def broken():raise RuntimeError('cleanup failure')
    f.reconcile=broken
    r=Simulation(l,f,clock=lambda:101).run_granted(a,p,base_request(p))
    assert r['state']=='UNKNOWN' and l.status()['owner']==a

def test_unpinned_model_cannot_render(tmp_path):
    from alie.configure import render
    from test_core import manifest
    with pytest.raises(ContractError,match='worker identity'):render(tmp_path,manifest(tmp_path),tmp_path/'lab')
    assert not (tmp_path/'lab').exists()

def test_calibration_plan_is_staged_and_non_executing():
    from alie.calibration import plan
    p=profile();q=profile(context=16384);v=plan([q.record,p.record],p.id)
    assert v['trials'][0]['profile_id']==p.id and v['trials'][1]['required_predecessor']==p.id
    assert v['runtime_start_authorized'] is False
    with pytest.raises(ContractError):plan([p.record,profile(host_hash='9'*64).record],p.id)
