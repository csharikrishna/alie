import asyncio, copy, time, json, socket
from pathlib import Path
import pytest, uvicorn
from alie.common import ContractError, digest, sha256_file, canonical
from alie.ledger import Ledger
from alie.m4_workflow import validate_handoff
from alie.m5_release import inventory,verify,ReleaseStore
from alie.m5_acceptance import assess_release,GATES
from alie.m5_checks import security_probe,soak
from alie.lab_service import create_app
from alie.probe import local_client
from test_m4 import row,dual_scenario,profiles
from test_lab import upstream,KEY,BODY


def test_queue_expiry_while_owner_busy(tmp_path):
    l=Ledger(tmp_path/'db');l.recover(quiescent=True);p='a'*64;l.stage(p);l.finish_activation(smoke_pass=True,quiescent=True)
    a=l.enqueue(p,1,100,now=1);assert l.grant(a,now=1)
    b=l.enqueue(p,1,100,now=1,ttl=1);assert not l.grant(b,now=2)
    assert l.request(b)['outcome']=='queue_timeout' and l.status()['owner']==a

@pytest.mark.parametrize('change',[{'allowed_paths':['src','SRC']},{'allowed_paths':['.git'],'attempted_changes':['.git/config']},{'files':['src/App.py','src/app.py']}])
def test_windows_scope_aliases(change):
    with pytest.raises(ContractError):validate_handoff(dict(row('implement'),**change))


def test_security_probe_real_tcp(tmp_path,upstream):
    async def check(c,l,svc,s):
        sock=socket.socket();sock.bind(('127.0.0.1',0));sock.listen(16);port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(create_app(svc,KEY),log_level='critical',access_log=False,lifespan='off',ws='none'))
        task=asyncio.create_task(server.serve(sockets=[sock]))
        try:
            for _ in range(100):
                if server.started:break
                await asyncio.sleep(.02)
            assert server.started
            def run():
                with local_client(port,KEY) as client:return security_probe(client,('local-worker','local-architect'))
            result=await asyncio.to_thread(run)
            assert result['completed'],result
            assert len(result['checks'])==16 and not s.calls
        finally:
            server.should_exit=True;await asyncio.wait_for(task,5);sock.close()
    dual_scenario(tmp_path,upstream,check)


def make_source(root,version):
    (root/'alie').mkdir(parents=True);(root/'alie/cli.py').write_text('VERSION='+repr(version));(root/'README.md').write_text('test');(root/'pyproject.toml').write_text('test')
    return inventory(root)


def test_release_verified_stage_select_rollback(tmp_path):
    a=tmp_path/'a';b=tmp_path/'b';ma=make_source(a,1);mb=make_source(b,2);ha=digest(ma);hb=digest(mb)
    store=ReleaseStore(tmp_path/'store');assert store.stage(a,ma,ha)==ha;assert store.stage(b,mb,hb)==hb
    assert store.select(ha,None)['current']==ha
    assert store.select(hb,ha)['previous']==ha
    with pytest.raises(ContractError):store.select(ha,ha)
    assert store.rollback(hb)['current']==ha
    assert not store.status()['runtime_start_authorized']
    (store.releases/hb/'alie/cli.py').write_text('tampered')
    with pytest.raises(ContractError):store.rollback(ha)
    assert store.status()['current']==ha


def test_release_digest_and_extra_code(tmp_path):
    a=tmp_path/'a';m=make_source(a,1);h=digest(m)
    with pytest.raises(ContractError):verify(a,m,'b'*64)
    (a/'alie/extra.py').write_text('not in manifest')
    with pytest.raises(ContractError):verify(a,m,h)


def test_stage_refuses_tampered_source(tmp_path):
    a=tmp_path/'a';m=make_source(a,1);(a/'alie/cli.py').write_text('changed')
    store=ReleaseStore(tmp_path/'store')
    with pytest.raises(ContractError):store.stage(a,m,digest(m))
    assert store.status()['current'] is None


def test_acceptance_never_promotes(tmp_path):
    rec={'schema':1,'release_id':'a'*64,'plan_id':'b'*64,'host_hash':'c'*64,'environment':'simulated','gates':{g:{'status':'pending','evidence':None} for g in GATES},'soak':None}
    result=assess_release(tmp_path,rec);assert not result['review_eligible'] and not result['production_approved']
    rec['gates']['pinned_build']['status']='passed'
    with pytest.raises(ContractError):assess_release(tmp_path,rec)
    p=tmp_path/'log';p.write_text('test');rec['gates']['pinned_build']['evidence']={'path':'log','sha256':sha256_file(p)}
    assert assess_release(tmp_path,rec)['evidence_files_verified']==1
    p.write_text('changed')
    with pytest.raises(ContractError):assess_release(tmp_path,rec)


class FakeClock:
    t=0
    def __call__(self):return self.t
    def sleep(self,seconds):self.t+=seconds


def test_soak_checkpoints_and_no_replay(tmp_path,monkeypatch):
    from alie import m5_checks as m
    class Response:
        def __enter__(self):return self
        def __exit__(self,*a):pass
    class Client:
        def stream(self,*a,**k):return Response()
    monkeypatch.setattr(m,'security_probe',lambda c,a:{'completed':True,'checks':[{'passed':True}]})
    monkeypatch.setattr(m,'bounded_json',lambda r:{'status':'READY','busy':False,'mode':'lab_only','production_approved':False,'plan_id':'a'*64,'host_hash':'b'*64,'instance_id':'c'*32,'epoch':1})
    calls=[];clock=FakeClock()
    def chat(c,p):
        calls.append(p['model']);clock.t+=1
        return {'tool_calls':int('tools' in p),'finish_reason':'tool_calls' if 'tools' in p else 'stop','content_chars':2,'usage':{'completion_tokens':1}}
    monkeypatch.setattr(m,'chat',chat);report=tmp_path/'soak.json'
    r=soak(Client(),report,'a'*64,'b'*64,12,1,clock=clock,sleep=clock.sleep)
    assert r['completed'] and set(calls)=={'local-worker','local-architect'} and json.loads(report.read_text())==r
    with pytest.raises(ContractError):soak(Client(),report,'a'*64,'b'*64,12,1,clock=clock,sleep=clock.sleep)
    def fail(c,p):raise RuntimeError('no replay')
    monkeypatch.setattr(m,'chat',fail);r=soak(Client(),tmp_path/'failed.json','a'*64,'b'*64,12,1,clock=clock,sleep=clock.sleep)
    assert not r['completed'] and len(r['rows'])==1 and not r['rows'][0]['passed']


def test_soak_real_tcp_identity_and_usage(tmp_path,upstream):
    async def check(c,l,svc,s):
        sock=socket.socket();sock.bind(('127.0.0.1',0));sock.listen(16);port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(create_app(svc,KEY),log_level='critical',access_log=False,lifespan='off',ws='none'))
        task=asyncio.create_task(server.serve(sockets=[sock]))
        try:
            for _ in range(100):
                if server.started:break
                await asyncio.sleep(.02)
            assert server.started
            def run():
                with local_client(port,KEY) as client:return soak(client,tmp_path/'tcp-soak.json',svc.plan_id,svc.profile.host_hash,4,1)
            result=await asyncio.to_thread(run)
            assert result['completed'],result
            assert result['identity']['instance_id']==svc.instance_id and len(result['rows'])>=2
            assert all(r['metrics']['usage']['completion_tokens']==5 for r in result['rows'])
        finally:
            server.should_exit=True;await asyncio.wait_for(task,5);sock.close()
    dual_scenario(tmp_path,upstream,check)


def test_soak_wrong_plan_refused(tmp_path,monkeypatch):
    from alie import m5_checks as m
    class Response:
        def __enter__(self):return self
        def __exit__(self,*a):pass
    class Client:
        def stream(self,*a,**k):return Response()
    monkeypatch.setattr(m,'bounded_json',lambda r:{'status':'READY','busy':False,'mode':'lab_only','production_approved':False,'plan_id':'f'*64,'host_hash':'b'*64,'instance_id':'c'*32,'epoch':1})
    r=soak(Client(),tmp_path/'wrong.json','a'*64,'b'*64,12,1)
    assert not r['completed'] and not r['rows'] and r['error_type']=='ContractError'


def test_disconnect_during_architect_switch_prevents_followup(tmp_path,upstream):
    import httpx
    async def check(c,l,svc,s):
        assert (await c.post('/v1/chat/completions',json=BODY)).status_code==200
        sock=socket.socket();sock.bind(('127.0.0.1',0));sock.listen(16);port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(create_app(svc,KEY),log_level='critical',access_log=False,lifespan='off',ws='none'))
        task=asyncio.create_task(server.serve(sockets=[sock]))
        try:
            for _ in range(100):
                if server.started:break
                await asyncio.sleep(.02)
            assert server.started
            s.delay=.8
            async with httpx.AsyncClient(base_url=f'http://127.0.0.1:{port}',headers={'Authorization':'Bearer '+KEY},trust_env=False) as cli:
                async with cli.stream('POST','/v1/chat/completions',json=dict(BODY,model='local-architect',stream=True)) as r:
                    assert r.status_code==200
                    for _ in range(100):
                        if s.resident=='local-architect' and s.calls.count((False,'/v1/chat/completions'))==2:break
                        await asyncio.sleep(.01)
                    assert s.resident=='local-architect'
                    # Closing the HTTP response while generation is in flight.
                for _ in range(100):
                    if l.status()['state']=='QUARANTINED' and s.abort:break
                    await asyncio.sleep(.02)
                assert l.status()['state']=='QUARANTINED' and l.status()['owner'] and s.abort==1
                assert (await cli.post('/v1/chat/completions',json=BODY)).status_code==503
        finally:
            server.should_exit=True;await asyncio.wait_for(task,5);sock.close()
    dual_scenario(tmp_path,upstream,check)


def test_soak_service_restart_stops(tmp_path,monkeypatch):
    from alie import m5_checks as m
    class Response:
        def __enter__(self):return self
        def __exit__(self,*a):pass
    class Client:
        def stream(self,*a,**k):return Response()
    clock=FakeClock();calls=[]
    monkeypatch.setattr(m,'security_probe',lambda c,a:{'completed':True,'checks':[{'passed':True}]})
    monkeypatch.setattr(m,'bounded_json',lambda r:{'status':'READY','busy':False,'mode':'lab_only','production_approved':False,'plan_id':'a'*64,'host_hash':'b'*64,'instance_id':('d' if calls else 'c')*32,'epoch':1})
    def chat(c,p):
        calls.append(p);clock.t+=1
        return {'tool_calls':0,'finish_reason':'stop','content_chars':2,'usage':{'completion_tokens':1}}
    monkeypatch.setattr(m,'chat',chat)
    r=soak(Client(),tmp_path/'restart.json','a'*64,'b'*64,12,1,clock=clock,sleep=clock.sleep)
    assert not r['completed'] and len(r['rows'])==1 and not r['rows'][0]['passed'] and len(calls)==1
