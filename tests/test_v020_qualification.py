"""Final hardware-evaluation contracts, not physical measurements."""
import json
import os
from pathlib import Path
import pytest
from alie.common import ContractError, canonical, digest, sha256_file
from alie.m5_checks import validate_completion_metrics, soak_payload, SECURITY_STATUSES
from alie import desktop_acceptance as desktop, engineering_eval as engineering, qualification_bundle as bundles, lab_bench
from alie.m5_acceptance import assess_release,GATES
from alie.probe import TextMismatch


IDENT={'instance_id':'c'*32,'epoch':1}
PLAN='a'*64;HOST='b'*64


def metrics(tool=False):
    return {'tool_calls':int(tool),'finish_reason':'tool_calls' if tool else 'stop','usage':{'prompt_tokens':10,'completion_tokens':2,'total_tokens':12},'elapsed_s':1.0,'first_payload_s':.1,'content_chars':0 if tool else 2}


def security():
    return {'schema':1,'completed':True,'production_approved':False,'checks':[dict({'case':name,'passed':True},**({'status':min(statuses)} if statuses is not None else {})) for name,statuses in SECURITY_STATUSES.items()]}


@pytest.mark.parametrize('changes',[
    {'tool_calls':True},{'finish_reason':'length'},{'usage':None},{'usage':{'prompt_tokens':10,'completion_tokens':513}},
    {'usage':{'prompt_tokens':10,'completion_tokens':2,'total_tokens':100}},{'first_payload_s':2},{'usage':{'completion_tokens':2}},
])
def test_completion_accounting_rejects_invalid(changes):
    with pytest.raises(ContractError):validate_completion_metrics(dict(metrics(True),**changes),soak_payload('local-worker',True))


def test_benchmark_rejects_missing_native_usage(monkeypatch):
    class Client:
        def __enter__(self):return self
        def __exit__(self,*args):pass
    monkeypatch.setattr(lab_bench,'local_client',lambda *args:Client())
    monkeypatch.setattr(lab_bench,'chat',lambda *args,**kw:dict(metrics(),usage=None))
    report=lab_bench.benchmark(8090,'key','local-worker',1,0)
    assert not report['completed'] and report['rows'][0]['passed'] is False


def test_review_rejects_hardlinked_evidence(tmp_path):
    a=tmp_path/'a.json';a.write_text('{}');b=tmp_path/'b.json';os.link(a,b)
    rec={'schema':2,'profile':'worker','release_id':'d'*64,'plan_id':PLAN,'host_hash':HOST,'environment':'simulated','gates':{g:{'status':'pending','evidence':None} for g in GATES if g not in ('architect_qualification','switching')},'soak':None}
    rec['gates']['pinned_build']['evidence']={'path':'a.json','sha256':sha256_file(a)}
    with pytest.raises(ContractError):assess_release(tmp_path,rec)


class Client:
    def __enter__(self):return self
    def __exit__(self,*args):pass
    def stream(self,method,path):
        class Response:
            def __enter__(self):return path
            def __exit__(self,*args):pass
        return Response()


def setup_client(monkeypatch,module):
    monkeypatch.setattr(module,'local_client',lambda *args:Client())
    monkeypatch.setattr(module,'health_identity',lambda *args:IDENT)
    monkeypatch.setattr(module,'bounded_json',lambda path:{'plan_id':PLAN,'host_hash':HOST} if path=='/health' else {'data':[{'id':'local-worker'}]})


def setup_desktop(monkeypatch):
    setup_client(monkeypatch,desktop)
    monkeypatch.setattr(desktop,'run_security',lambda *a:security())
    monkeypatch.setattr(desktop,'benchmark',lambda port,key,alias,n,m:{'mode':'LAB_ONLY','completed':True,'production_approved':False,'planned_text':n,'planned_tool':m,'tool_valid':m,'rows':[dict(metrics(kind=='tool'),kind=kind,case=i,passed=True,request_hash=digest(lab_bench.benchmark_payload(alias,kind,i))) for kind,count in [('text',n),('tool',m)] for i in range(count)]})


def test_collector_seals_smoke_and_verifier_rejects_tampering(tmp_path,monkeypatch):
    setup_desktop(monkeypatch);root=tmp_path/'smoke'
    result=desktop.collect(8090,'key',root,smoke=True,release_id='d'*64)
    assert result['completed'] and not result['review_eligible']
    bundle=bundles.verify(root,digest(json.loads((root/'evidence.manifest.json').read_text())));assert bundle['scope']=='smoke' and bundle['files_verified']==3
    assert bundles.verify(root,bundle['manifest_id'])==bundle
    (root/'security.json').write_text('{}')
    with pytest.raises(ContractError):bundles.verify(root,bundle['manifest_id'])


def test_collector_rejects_extra_evidence(tmp_path,monkeypatch):
    setup_desktop(monkeypatch);root=tmp_path/'smoke'
    result=desktop.collect(8090,'key',root,smoke=True)
    assert result['completed']
    expected=digest(json.loads((root/'evidence.manifest.json').read_text()))
    (root/'unlisted.json').write_text('{}')
    with pytest.raises(ContractError):bundles.verify(root,expected)


def test_invalid_fixture_before_side_effect(tmp_path,monkeypatch):
    bad=tmp_path/'bad.json';bad.write_text('{"alias":"local-architect"}')
    root=tmp_path/'output';called=[]
    monkeypatch.setattr(desktop,'local_client',lambda *a:called.append(a))
    with pytest.raises(ContractError):desktop.collect(8090,'key',root,fixtures=[bad])
    assert not root.exists() and not called


def test_failed_collection_has_no_manifest(tmp_path,monkeypatch):
    setup_desktop(monkeypatch);root=tmp_path/'smoke'
    monkeypatch.setattr(desktop,'run_security',lambda *a:{'completed':False})
    result=desktop.collect(8090,'key',root,smoke=True)
    assert not result['completed'] and not (root/'evidence.manifest.json').exists()


def suite():
    return json.loads((Path(__file__).resolve().parents[1]/'config/engineering-reasoning-v1.json').read_text())


def test_frozen_engineering_evaluation(tmp_path,monkeypatch):
    setup_client(monkeypatch,engineering);data=suite();called=[]
    def chat(client,payload,expected_text):
        assert not payload.get('tools') and expected_text==data['cases'][len(called)]['answer']
        assert payload['messages'][-1]['content']==data['cases'][len(called)]['prompt']
        called.append(payload)
        if len(called)==3:raise TextMismatch('wrong',metrics())
        return metrics()
    monkeypatch.setattr(engineering,'chat',chat)
    output=tmp_path/'reasoning.json';r=engineering.evaluate(8090,'key',data,output)
    assert r['completed'] and r['correct']==29 and r['incorrect']==1 and len(called)==30
    assert json.loads(output.read_text())==r and not r['production_approved']
    assert r['suite_hash']==digest(data)
    with pytest.raises(ContractError):engineering.evaluate(8090,'key',data,output)


def test_engineering_interruption_does_not_replay(tmp_path,monkeypatch):
    setup_client(monkeypatch,engineering);called=[]
    def chat(*args,**kwargs):called.append(1);raise RuntimeError('lost reply')
    monkeypatch.setattr(engineering,'chat',chat)
    r=engineering.evaluate(8090,'key',suite(),tmp_path/'reasoning.json')
    assert not r['completed'] and len(called)==1 and r['rows'][0]['status']=='failed_or_interrupted'


def test_suite_duplicate_rejected_before_output(tmp_path):
    data=suite();data['cases'][1]['id']=data['cases'][0]['id'];output=tmp_path/'report.json'
    with pytest.raises(ContractError):engineering.evaluate(8090,'key',data,output)
    assert not output.exists()


def test_restart_qualification_keeps_no_key_and_confirms_twenty_cycles(tmp_path,monkeypatch):
    from alie import restart_qualification as r
    setup_client(monkeypatch,r);monkeypatch.setattr(r,'_validated_inputs',lambda *a:a);monkeypatch.setattr(r,'_ready_to_start',lambda *a:None)
    state={};calls=[]
    def start(*a,**kw):
        assert kw['expected_stopped_run']==(state.get('run_id') if calls else None)
        rid=f'{len(calls)+1:032x}';calls.append(rid);state.update(run_id=rid,state='running');return {'state':'controller_present','run_id':rid,'client_key':'never-store-key'}
    def stop(*a,**kw):
        assert kw['expected_run']==state['run_id'];state['state']='stopped';return {'state':'stopped'}
    monkeypatch.setattr(r,'start_detached',start);monkeypatch.setattr(r,'request_stop',stop);monkeypatch.setattr(r,'read_state',lambda *a:dict(state));monkeypatch.setattr(r,'live',lambda rec:state['state']=='running');monkeypatch.setattr(r,'chat',lambda *a,**kw:metrics())
    path=tmp_path/'cycles.json';result=r.run(tmp_path,path,peaks='fixture',reviewed=True)
    assert result['completed'] and len(result['rows'])==len(calls)==20 and all(x['status']=='passed' for x in result['rows'])
    assert 'never-store-key' not in path.read_text()


def test_restart_qualification_refuses_retry_when_start_uncertain(tmp_path,monkeypatch):
    from alie import restart_qualification as r
    calls=[];monkeypatch.setattr(r,'_validated_inputs',lambda *a:a);monkeypatch.setattr(r,'_ready_to_start',lambda *a:None)
    def start(*a,**kw):calls.append(1);return {'state':'startup_unconfirmed'}
    monkeypatch.setattr(r,'start_detached',start)
    result=r.run(tmp_path,tmp_path/'cycles.json',peaks='fixture',reviewed=True)
    assert not result['completed'] and len(calls)==1 and result['rows'][0]['status']=='failed_or_interrupted'


def test_doctor_size_mode_rejects_hardlinked_model(tmp_path,monkeypatch):
    from alie import operations
    root=tmp_path/'artifacts';root.mkdir();groups=[]
    for name in ('runtime/llama-server.exe','swap/llama-swap.exe','model.gguf'):
        p=root/name;p.parent.mkdir(exist_ok=True);p.write_bytes(b'GGUFtest');groups.append([{'path':name,'bytes':p.stat().st_size,'sha256':sha256_file(p)}])
    os.link(root/'model.gguf',tmp_path/'aliased.gguf')
    monkeypatch.setattr(operations,'installed_manifest',lambda *args:dict(zip(('runtime_files','swap_files','model_files'),groups)))
    (tmp_path/'install.json').write_bytes(canonical({'schema':1,'status':'installed_unqualified','production_approved':False,'runtime_start_authorized':False}))
    result=operations.doctor(tmp_path)
    assert not any(x['check']=='worker_artifacts' and x['status']=='passed' for x in result['checks'])


def test_sustained_soak_gaps_remain_unqualified(tmp_path):
    from test_phase5_qualification import worker_record
    from alie.m5_acceptance import soak_reasons
    record,soak=worker_record(tmp_path)
    assert not soak_reasons(soak,record['plan_id'],record['host_hash'],False)
    soak['rows']=soak['rows'][:4]
    assert 'soak trailing gap' in soak_reasons(soak,record['plan_id'],record['host_hash'],False)


# Actual authenticated TCP gateway + original native-protocol fixture, not a model run.
from test_lab import upstream,KEY


def test_desktop_collector_real_tcp_fixture(tmp_path,upstream):
    import asyncio,socket,uvicorn
    from test_m4 import dual_scenario
    from alie.lab_service import create_app
    async def check(c,l,svc,s):
        sock=socket.socket();sock.bind(('127.0.0.1',0));sock.listen(16);port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(create_app(svc,KEY),log_level='critical',access_log=False,lifespan='off',ws='none'))
        task=asyncio.create_task(server.serve(sockets=[sock]))
        try:
            for _ in range(100):
                if server.started:break
                await asyncio.sleep(.02)
            assert server.started
            result=await asyncio.to_thread(desktop.collect,port,KEY,tmp_path/'desktop',True,0,(),True)
            assert result['completed'],result
            root=tmp_path/'desktop';bundle=bundles.verify(root,digest(json.loads((root/'evidence.manifest.json').read_text())))
            assert bundle['scope']=='smoke' and bundle['files_verified']==5
            assert json.loads((root/'summary.json').read_text())==result
            assert result['identity']['instance_id']==svc.instance_id
        finally:
            server.should_exit=True;await asyncio.wait_for(task,5);sock.close()
    dual_scenario(tmp_path,upstream,check)
