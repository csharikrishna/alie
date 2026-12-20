import copy
from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
import threading
import pytest
from alie.common import ContractError,digest
from alie.architect import candidate, verify_candidate, tuning_plan, BASE, identity_matches
from alie.m3_evidence import compare,trace,suite,CATEGORIES,run_result
from alie.governor import evaluate,RESERVE,MIB,context_check
from alie.controller import Simulation
from alie.requests import normalize_body
from test_m2 import profile,evidence,ready,queue,Fake,snapshot,base_request


def test_atomic_preparation_claim(ready):
    l,p=ready;rid=queue(l,p);assert l.grant(rid)
    entered=threading.Event();release=threading.Event();f=Fake(p)
    def prep(p):
        entered.set();assert release.wait(3)
    f.prepare=prep
    s=Simulation(l,f,clock=lambda:101)
    with ThreadPoolExecutor(2) as pool:
        first=pool.submit(s.run_granted,rid,p,base_request(p));assert entered.wait(3)
        try:
            with pytest.raises(ContractError):s.run_granted(rid,p,base_request(p))
            assert l.status()['owner']==rid
        finally:release.set()
        assert first.result(timeout=3)['state']=='SUCCEEDED'


def test_cancel_preparation(ready):
    l,p=ready;rid=queue(l,p);l.grant(rid);f=Fake(p)
    def prep(p):assert l.cancel(rid)
    f.prepare=prep
    with pytest.raises(ContractError):Simulation(l,f,clock=lambda:101).run_granted(rid,p,base_request(p))
    assert l.request(rid)['state']=='CANCELLED' and 'generate' not in f.trace


def test_restart_preparation(ready):
    l,p=ready;rid=queue(l,p);l.grant(rid);l.begin_preparation(rid);l.restart();l.recover(quiescent=True)
    assert l.request(rid)['state']=='UNKNOWN'


def test_dispatch_requires_preparation(ready):
    l,p=ready;rid=queue(l,p);l.grant(rid)
    with pytest.raises(ContractError):l.dispatch(rid)


@pytest.mark.parametrize('time',[float('nan'),float('inf'),-1,True,10**1000])
def test_invalid_clock(ready,time):
    l,p=ready
    with pytest.raises(ContractError):queue(l,p,now=time)
    with pytest.raises(ContractError):l.grant('x',now=time)


def test_inconsistent_profile_rejected():
    p=replace(profile(),context=16384)
    assert evaluate(p,'cold',snapshot(p),101)['action']=='reject'
    with pytest.raises(ContractError):context_check(p,1,1,8192)
    with pytest.raises(ContractError):normalize_body(base_request(p),p)


def test_noncritical_pressure_drains_current_generation(ready):
    l,p=ready;rid=queue(l,p);l.grant(rid);f=Fake(p)
    old=f.snapshot
    def gen(body,poll):
        def low():
            s=old();s['headroom_bytes']['ram']=1500*MIB;return s
        f.snapshot=low;poll();return True
    f.generate=gen
    assert Simulation(l,f,clock=lambda:101).run_granted(rid,p,base_request(p))['state']=='SUCCEEDED'


@pytest.mark.parametrize('name,size,n',[('qwen4-iq4xs',32036540704,2),('ornith35-q4km',21713463040,1),('qwen4-iq3xxs',28735222048,2)])
def test_candidate_identity(name,size,n,tmp_path):
    c=candidate(name);assert sum(f['bytes'] for f in c['files'])==size and len(c['files'])==n
    assert identity_matches(name,c)
    c['files'].pop();assert not identity_matches(name,c)
    with pytest.raises(ContractError):verify_candidate(name,tmp_path)


def test_baseline_and_cache_sweep():
    p=tuning_plan('qwen4-iq4xs','baseline');assert p['trials'][0]['settings']==BASE and not p['runtime_start_authorized']
    q=tuning_plan('qwen4-iq4xs','cache',1024,BASE,'f'*64)
    assert [t['settings']['cache_mib'] for t in q['trials']]==[0,512,1024]
    assert all(t['settings']['cpu_share']==0 for t in q['trials'])


@pytest.mark.parametrize('stage,key,choices',[('cpu-share','cpu_share',[0,.5,.95]),('io','io',['auto','mmap','direct']),('lazy','lazy',['auto','on']),('kv','kv',['q8_0','f16','q4_0']),('context','context',[8192,16384,32768]),('speculation','speculation',[False,True])])
def test_one_axis(stage,key,choices):
    anchor=dict(BASE,cache_mib=1024)
    r=tuning_plan('qwen4-iq4xs',stage,1024,anchor,'a'*64)
    assert [x['settings'][key] for x in r['trials']]==choices
    assert all(all(v==anchor[k] for k,v in t['settings'].items() if k!=key) for t in r['trials'])


@pytest.mark.parametrize('stage,cap,anchor,h',[('cache',1024,BASE,None),('cpu-share',1024,BASE,'a'*64),('cache',1024,dict(BASE,cache_mib=2048),'a'*64),('cache',1024,dict(BASE,cache_mib=512,cpu_share=.5),'a'*64),('context',1024,dict(BASE,context=16384),'a'*64),('kv',1024,dict(BASE,speculation=True),'a'*64),('cache',99999,BASE,'a'*64)])
def test_bad_plan(stage,cap,anchor,h):
    with pytest.raises(ContractError):tuning_plan('qwen4-iq4xs',stage,cap,anchor,h)


def fixture_suite():
    return {'schema':1,'harness_hash':'a'*64,'repo_hash':'b'*64,'sampling_hash':'c'*64,'tasks':[{'id':digest(i),'category':CATEGORIES[i%6],'critical':i==0,'fixture_hash':digest({'fixture':i})} for i in range(12)]}


def memory_trace(p):
    phases=['cold','warm','prefill','decode','cleanup']
    return [{'t_s':i*2,'phase':phases[0 if i==0 else 1 if i==1 else 2 if i==2 else 4 if i==900 else 3], 'headroom_bytes':dict(RESERVE),'shared_gpu_bytes':0,'complete':True,'host_hash':p.host_hash} for i in range(901)]


def run(p,s,n):
    sh=digest(s)
    return {'schema':1,'profile_id':p.id,'suite_hash':sh,'environment':'physical_windows_rtx3060','settings':dict(BASE,context=p.context),
            'report':evidence(p,environment='physical_windows_rtx3060',fixture_hash=sh),'task_results':[{'id':t['id'],'passed':i<n,'evidence_hash':digest({'i':i}),'wall_s':10,'fabricated_actions':0,'duplicate_actions':0} for i,t in enumerate(s['tasks'])],
            'trace':memory_trace(p),'ordinary_decode':True,'populated_input_tokens':p.context-p.output,'build_load':True,'soak_s':1800,'switch_s':10,'evidence_bundle_hash':'d'*64}


@pytest.fixture
def pair():
    w=profile(context=16384);a=profile(context=16384,alias='local-architect',model_hash='e'*64);s=fixture_suite();return w,run(w,s,8),a,run(a,s,11),s


def test_paired_advantage_advisory(pair):
    r=compare(*pair);assert r['advisory_gate_pass'] and len(r['wins'])==3 and not r['production_approved'] and not r['runtime_start_authorized']


@pytest.mark.parametrize('change',['no_advantage','critical_failure','memory_pressure','shared_gpu','short_trace','speculation','short_context','fabricated','missing_soak','bad_build','simulated'])
def test_reject_candidate(pair,change):
    w,wr,a,ar,s=pair
    if change=='no_advantage':ar['task_results']=copy.deepcopy(wr['task_results'])
    if change=='critical_failure':ar['task_results'][0]['passed']=False
    if change=='memory_pressure':ar['trace'][5]['headroom_bytes']['ram']=1
    if change=='shared_gpu':ar['trace'][5]['shared_gpu_bytes']=257*MIB
    if change=='short_trace':ar['trace']=[dict(t,t_s=i) for i,t in enumerate([*ar['trace'][:4],ar['trace'][-2],ar['trace'][-1]])]
    if change=='speculation':ar['settings']['speculation']=True
    if change=='short_context':ar['populated_input_tokens']=100
    if change=='fabricated':ar['task_results'][0]['fabricated_actions']=1
    if change=='missing_soak':ar['soak_s']=0
    if change=='bad_build':ar['build_load']=False
    if change=='simulated':
        for r in (wr,ar):r['environment']=r['report']['environment']='simulated'
    out=compare(w,wr,a,ar,s);assert not out['advisory_gate_pass'] and not out['production_approved']
    if change=='simulated':assert out['recommended_alias'] is None


@pytest.mark.parametrize('change',['duplicate','wrong_suite','gap','wrong_host','reordered','missing_phase','different_env','different_host'])
def test_inconsistent_runs(pair,change):
    w,wr,a,ar,s=pair
    if change=='duplicate':ar['task_results'][1]=ar['task_results'][0]
    if change=='wrong_suite':ar['suite_hash']='f'*64
    if change=='gap':ar['trace'][10]['t_s']+=10
    if change=='wrong_host':ar['trace'][10]['host_hash']='f'*64
    if change=='reordered':ar['trace'][10]['phase']='cold'
    if change=='missing_phase':ar['trace'][1]['phase']='cold'
    if change=='different_env':ar['environment']=ar['report']['environment']='simulated'
    if change=='different_host':a=profile(alias='local-architect',host_hash='f'*64,context=16384)
    with pytest.raises(ContractError):compare(w,wr,a,ar,s)


def test_runtime_rank_same_weights(pair):
    from alie.m3_evidence import rank_trials
    _,_,a,ar,s=pair
    b=ProfileFrom(a,runtime_hash='9'*64);br=run(b,s,12)
    out=rank_trials([(a,ar),(b,br)],s,'runtime')
    assert out['recommended_profile']==b.id and not out['runtime_start_authorized']
    br['settings']['cache_mib']=512
    with pytest.raises(ContractError,match='more than one'):rank_trials([(a,ar),(b,br)],s,'runtime')


def ProfileFrom(p,**kw):
    from alie.profiles import Profile
    return Profile.parse(dict(p.record,**kw))


def test_rank_does_not_mix_weights(pair):
    from alie.m3_evidence import rank_trials
    _,_,a,ar,s=pair
    b=ProfileFrom(a,model_hash='9'*64,runtime_hash='8'*64)
    with pytest.raises(ContractError):rank_trials([(a,ar),(b,run(b,s,12))],s,'runtime')


def test_rank_cache_sweep(pair):
    from alie.m3_evidence import rank_trials
    _,_,a,ar,s=pair
    b=ProfileFrom(a,config_hash='9'*64);br=run(b,s,12);br['settings']['cache_mib']=512
    assert rank_trials([(a,ar),(b,br)],s,'cache_mib')['recommended_profile']==b.id


def test_bundle_binds_config_and_files(pair,tmp_path):
    from alie.m3_bundle import verify_bundle
    from alie.common import canonical
    from test_core import artifact
    _,_,a,ar,s=pair
    cfg={k:a.record[k] for k in ('host_hash','runtime_hash','model_hash')};cfg['settings']=ar['settings']
    a=ProfileFrom(a,config_hash=digest(cfg));ar=run(a,s,11)
    files=[artifact(tmp_path,'config.json',canonical(cfg)),artifact(tmp_path,'report.log',b'raw-report'),artifact(tmp_path,'trace.json',canonical(ar['trace']))]
    ar['report']['evidence_hash']=files[1]['sha256']
    task_files={}
    for i,t in enumerate(ar['task_results']):
        name=f'task-{i}.log';f=artifact(tmp_path,name,f'evidence-{i}'.encode());files.append(f);t['evidence_hash']=f['sha256'];task_files[t['id']]=name
    bundle=dict(schema=1,profile_id=a.id,suite_hash=digest(s),configuration='config.json',report_file='report.log',trace_file='trace.json',files=files,tasks=task_files)
    ar['evidence_bundle_hash']=digest(bundle)
    assert verify_bundle(a,ar,s,bundle,tmp_path)['content_verified']
    (tmp_path/'task-0.log').write_bytes(b'corrupted!')
    with pytest.raises(ContractError):verify_bundle(a,ar,s,bundle,tmp_path)


def test_quantization_rank_requires_matching_registry(pair):
    from alie.m3_evidence import rank_trials
    _,_,a,ar,s=pair
    b=ProfileFrom(a,model_hash='9'*64,config_hash='8'*64);br=run(b,s,12)
    class Reg:
        models={a.record['model_hash']:dict(candidate('qwen4-iq4xs'),template_hash='t',tokenizer_hash='k'),b.record['model_hash']:dict(candidate('qwen4-iq3xxs'),template_hash='t',tokenizer_hash='k')}
        def get(self,kind,key):return self.models[key] if kind=='models' else {a.id:a.record,b.id:b.record}[key]
    with pytest.raises(ContractError):rank_trials([(a,ar),(b,br)],s,'quantization')
    reg=Reg();assert rank_trials([(a,ar),(b,br)],s,'quantization',reg)['recommended_profile']==b.id
    reg.models[b.record['model_hash']]['tokenizer_hash']='different'
    with pytest.raises(ContractError):rank_trials([(a,ar),(b,br)],s,'quantization',reg)


def test_comparison_routine_coverage(pair):
    w,wr,a,ar,s=pair;ar['report']['prompts']=31
    with pytest.raises(ContractError,match='coverage'):compare(w,wr,a,ar,s)


def test_quality_first_architect_speed(pair):
    w,wr,a,ar,s=pair;ar['report']['decode_tps']=8
    assert compare(w,wr,a,ar,s)['advisory_gate_pass']
    ar['report']['decode_tps']=0
    assert not compare(w,wr,a,ar,s)['advisory_gate_pass']
