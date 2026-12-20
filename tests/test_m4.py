import asyncio, time
from pathlib import Path
import httpx, pytest, yaml
from alie.common import ContractError,digest
from alie.profiles import Profile
from alie.ledger import Ledger
from alie.lab_runtime import SwapRuntime
from alie.lab_monitor import Watchdog
from alie.lab_service import create_app
from alie.m4_service import DualLabService,plan_id
from alie.m4_workflow import workflow,next_action,validate_handoff,render_agents,PHASE_ROLE,ROLES
from test_lab import upstream,KEY,PRIVATE,BODY
from test_m2 import profile
from alie.governor import RESERVE


def profiles():
    p=profile(); r=dict(p.record,alias='local-architect',model_hash='b'*64,config_hash='c'*64)
    # Ensure distinct model identity independent of fixture values.
    if r['model_hash']==p.record['model_hash']:r['model_hash']='d'*64
    return {p.alias:p,'local-architect':Profile.parse(r)}


def dual_scenario(tmp_path,upstream,fn):
    s,ports=upstream
    async def run():
        pp=profiles();l=Ledger(tmp_path/'dual.db');l.recover(quiescent=True);l.stage(plan_id(pp));l.finish_activation(smoke_pass=True,quiescent=True)
        rt=SwapRuntime(*ports,PRIVATE,lambda port:port in ports)
        def sample():return dict(t=time.monotonic(),**{k:v+3*1024**3 for k,v in RESERVE.items()})
        def abort():s.abort+=1;return True
        svc=DualLabService(pp,l,rt,Watchdog(sample,interval=.03),abort,lambda:s.resident is None,deadline=3)
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(svc,KEY)),base_url='http://test',headers={'Authorization':'Bearer '+KEY}) as c:await fn(c,l,svc,s)
        finally:await rt.close()
    asyncio.run(run())


def test_two_models_one_lifecycle(tmp_path,upstream):
    async def run(c,l,svc,s):
        assert {m['id'] for m in (await c.get('/v1/models')).json()['data']}==set(svc.profiles)
        for alias in ['local-worker','local-worker','local-architect','local-architect','local-worker']:
            r=await c.post('/v1/chat/completions',json=dict(BODY,model=alias));assert r.status_code==200 and r.json()['model']==alias
        assert svc.switches==2 and svc.resident=='local-worker' and l.status()['owner'] is None
        routes=[path for native,path in s.calls if not native and 'unload' in path]
        assert routes==['/api/models/unload/local-worker','/api/models/unload/local-architect']
        assert s.abort==0
    dual_scenario(tmp_path,upstream,run)


def test_failed_eviction_quarantines_no_next_load(tmp_path,upstream):
    async def run(c,l,svc,s):
        assert (await c.post('/v1/chat/completions',json=BODY)).status_code==200
        svc.deadline=.3;s.unload_stuck=True
        r=await c.post('/v1/chat/completions',json=dict(BODY,model='local-architect',stream=True))
        assert '[DONE]' not in r.text and 'execution_failed' in r.text
        assert (False,'/upstream/local-architect/v1/chat/completions/input_tokens') not in s.calls
        assert l.status()['state']=='QUARANTINED' and l.status()['owner'] and s.abort==1
    dual_scenario(tmp_path,upstream,run)


def test_concurrent_dual_no_overlap(tmp_path,upstream):
    async def run(c,l,svc,s):
        s.delay=.1
        aliases=['local-worker','local-architect','local-worker']
        rs=await asyncio.gather(*(c.post('/v1/chat/completions',json=dict(BODY,model=a)) for a in aliases))
        assert [r.json()['model'] for r in rs]==aliases
        routes=[path for native,path in s.calls if not native]
        # The resident worker is preferred once, then the architect runs.
        assert routes==['/upstream/local-worker/v1/chat/completions/input_tokens','/v1/chat/completions','/upstream/local-worker/v1/chat/completions/input_tokens','/v1/chat/completions','/api/models/unload/local-worker','/upstream/local-architect/v1/chat/completions/input_tokens','/v1/chat/completions']
        assert svc.switches==1 and svc.resident=='local-architect'
        assert l.status()['owner'] is None
    dual_scenario(tmp_path,upstream,run)


def test_cold_headroom_rechecked_after_eviction(tmp_path,upstream):
    async def run(c,l,svc,s):
        assert (await c.post('/v1/chat/completions',json=BODY)).status_code==200
        p=svc.profiles['local-architect']; peak=p.peak('cold')
        # Simulated memory remains just at reserve, below incremental cold budget.
        def sample():return dict(t=time.monotonic(),**{k:v for k,v in RESERVE.items()})
        assert any(peak[k]>0 for k in ('ram','vram','commit'))
        svc.watchdog.sample=sample
        r=await c.post('/v1/chat/completions',json=dict(BODY,model='local-architect'))
        assert r.status_code==503 and s.abort==1
        assert (False,'/upstream/local-architect/v1/chat/completions/input_tokens') not in s.calls
    dual_scenario(tmp_path,upstream,run)


def test_plan_identity_and_host_binding():
    p=profiles(); pid=plan_id(p); assert pid==plan_id(dict(reversed(list(p.items()))))
    with pytest.raises(ContractError):plan_id({'local-worker':p['local-worker']})
    a=p['local-architect'];p['local-architect']=Profile.parse(dict(a.record,host_hash='f'*64))
    with pytest.raises(ContractError):plan_id(p)


def row(phase,parent=None,status='passed',attempt=0):
    return dict(schema=1,task='demo',phase=phase,alias=ROLES[PHASE_ROLE[phase]][0],base_commit='a'*40,parent_hash=digest(parent) if parent else None,status=status,summary='Evidence reviewed',files=['src/app.py'],evidence=[{'kind':'test-log' if phase=='test' else 'file','sha256':'b'*64}],attempt=attempt,objective='Implement demo',constraints=['No unrelated edits'],allowed_paths=['src'],attempted_changes=[],test_commands=['pytest'] if phase=='test' else [],observed_exit_codes=[0 if status=='passed' else 1] if phase=='test' else [],remaining_issues=[],review_criteria=['tests pass'])


def append(rows,phase,status='passed',attempt=0):rows.append(row(phase,rows[-1] if rows else None,status,attempt))


def test_workflows_group_models():
    assert [x['alias'] for x in workflow('complex')['steps']]==['local-worker','local-architect','local-worker','local-worker','local-architect']
    rows=[]
    for phase in ('discover','implement','test','review'):
        assert next_action('routine',rows,False)['phase']==phase
        append(rows,phase)
    assert next_action('routine',rows,False)['action']=='review_completion'


def test_escalation_and_bounded_repair():
    rows=[];append(rows,'discover');append(rows,'implement','failed');assert next_action('routine',rows,True)['attempt']==1
    append(rows,'implement','passed',1);append(rows,'test','failed',1)
    assert next_action('routine',rows,True)['phase']=='diagnose'
    assert next_action('routine',rows,False)['action']=='stop'
    append(rows,'diagnose','passed',2);append(rows,'implement','passed',2);append(rows,'test','failed',2)
    assert next_action('routine',rows,True)['action']=='stop'


def test_no_implicit_fallback_or_unknown_replay():
    rows=[row('discover')];assert next_action('complex',rows,False)['action']=='stop'
    append(rows,'plan','unknown');assert next_action('complex',rows,True)['action']=='stop'
    append(rows,'implement')
    with pytest.raises(ContractError):next_action('complex',rows,True)


@pytest.mark.parametrize('change',[{'alias':'local-architect'},{'files':['../bad']},{'parent_hash':'wrong'},{'evidence':[]},{'attempt':False}])
def test_bad_handoff(change):
    with pytest.raises(ContractError):validate_handoff(dict(row('discover'),**change))


def test_chain_rejects_wrong_identity_and_phase():
    a=row('discover');b=row('implement',a)
    with pytest.raises(ContractError):next_action('routine',[a,dict(b,base_commit='c'*40)],True)
    with pytest.raises(ContractError):next_action('routine',[a,row('review',a)],True)


def test_export_no_overwrite_no_secrets(tmp_path):
    bindings={a:'local/'+a for a in ('local-worker','local-architect')};tools={k:k for k in ('Read','Grep','Glob','Edit','Write')};out=tmp_path/'pack'
    result=render_agents(out,bindings,tools);assert len(result['agents'])==7
    front=yaml.safe_load((out/'agents/alie-auditor.md').read_text().split('---')[1]);assert front['model']=='local/local-architect' and front['tools']==['Read','Grep','Glob'] and not front['background']
    assert 'Bash' not in (out/'agents/alie-implementer.md').read_text()
    with pytest.raises(ContractError):render_agents(out,bindings,tools)
    with pytest.raises(ContractError):render_agents(tmp_path/'bad',bindings,dict(tools,Read='mcp__x__y'))


def test_reject_resident_conflict(tmp_path,upstream):
    async def run(c,l,svc,s):
        svc.prove_resident=lambda:False
        assert (await c.post('/v1/chat/completions',json=BODY)).status_code==503
        assert (False,'/v1/chat/completions') not in s.calls
        assert l.status()['state']=='QUARANTINED'
    dual_scenario(tmp_path,upstream,run)


def test_dual_stream_and_probe_over_tcp(tmp_path,upstream):
    import socket,uvicorn
    from alie.m4_probe import run as probe
    async def run(c,l,svc,s):
        sock=socket.socket();sock.bind(('127.0.0.1',0));sock.listen(16);port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(create_app(svc,KEY),log_level='critical',access_log=False,lifespan='off',ws='none'))
        task=asyncio.create_task(server.serve(sockets=[sock]))
        try:
            for _ in range(100):
                if server.started:break
                await asyncio.sleep(.02)
            assert server.started
            report=await asyncio.to_thread(probe,port,KEY)
            assert report['completed'] and len(report['checks'])==7 and svc.switches==2
            assert not report['production_approved']
            # The two immutable profile bindings survive after the lease is released.
            with l.tx() as db:
                rows=db.execute('SELECT DISTINCT execution_profile FROM request_bindings').fetchall()
            assert {r[0] for r in rows}=={p.id for p in svc.profiles.values()}
        finally:
            server.should_exit=True;await asyncio.wait_for(task,5);sock.close()
    dual_scenario(tmp_path,upstream,run)


def test_scope_and_test_status():
    with pytest.raises(ContractError):validate_handoff(dict(row('implement'),attempted_changes=['secret.env']))
    with pytest.raises(ContractError):validate_handoff(dict(row('discover'),attempted_changes=['src/app.py']))
    with pytest.raises(ContractError):validate_handoff(dict(row('test'),observed_exit_codes=[1]))
    a=row('discover');b=dict(row('implement',a),allowed_paths=['other'])
    with pytest.raises(ContractError):next_action('routine',[a,b],True)


def test_dual_render_exact_config(tmp_path,monkeypatch):
    from alie import lab_deploy as d
    from alie.m4_deploy import render_dual
    from alie.architect import BASE
    from test_core import artifact
    root=tmp_path/'artifacts';root.mkdir()
    n=artifact(root,'native/llama-server.exe',b'fake server');sw=artifact(root,'swap/llama-swap.exe',b'fake swap')
    w=artifact(root,'worker.gguf',b'GGUFworker');a=artifact(root,'architect.gguf',b'GGUFarchitect')
    common={'schema':1,'runtime_commit':d.PIN,'swap_commit':d.SWAP_PIN,'runtime_files':[n],'swap_files':[sw]}
    wm=dict(common,model_files=[w],model_source='synthetic-worker',model_revision='a'*40,quantization='Q6_K')
    am=dict(common,model_files=[a],model_source='synthetic-architect',model_revision='b'*40,quantization='Q4_K_M')
    # Test only: miniature artifacts; do not weaken production catalog checks.
    monkeypatch.setattr(d,'verify_worker_identity',lambda m:None)
    monkeypatch.setattr(d,'candidate',lambda cid:{'files':[a],'source':'synthetic-architect','revision':'b'*40,'quantization':'Q4_K_M'})
    settings=dict(BASE);h='c'*64;peaks=profile().record['peaks']
    def rec(m,c,s):return {'manifest':m,'profile':d.trial_profile(m,8192,s,c,h,peaks),'candidate':c,'settings':s}
    spec={'schema':1,'worker':rec(wm,None,None),'architect':rec(am,'synthetic',settings)}
    pp,r=render_dual(root,spec,tmp_path/'dual')
    cfg=yaml.safe_load((tmp_path/'dual'/'swap.yaml').read_text());assert set(cfg['models'])==set(pp)
    assert cfg['groups']['exclusive']['exclusive'] and cfg['groups']['exclusive']['swap']
    assert set(cfg['groups']['exclusive']['members'])==set(pp)
    assert 'worker' in cfg['models']['local-architect']['cmd'] and 'native.key' in cfg['models']['local-architect']['cmd']
    assert not (tmp_path/'dual'/'architect'/'native.key').exists()
    assert not (tmp_path/'dual'/'worker'/'swap.yaml').exists()
    assert r['plan_id']==plan_id(pp)
    with pytest.raises(ContractError):render_dual(root,spec,tmp_path/'dual')
    invalid=dict(spec,architect=dict(spec['architect'],profile=dict(spec['architect']['profile'],config_hash='f'*64)))
    with pytest.raises(ContractError):render_dual(root,invalid,tmp_path/'invalid')
