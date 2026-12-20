import asyncio, json, threading, time, os
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
import httpx,pytest
from alie.lab_service import LabService,create_app
from alie.lab_runtime import SwapRuntime
from alie.lab_monitor import Watchdog
from alie.governor import RESERVE
from alie.common import ContractError,strict_json
from alie.ledger import Ledger
from test_m2 import profile
from alie.probe import TOOL
KEY='k'*40; PRIVATE='p'*40

class State:
    mode='ok'; count=30; busy=False; calls=[]; delay=0
    def __init__(self):self.calls=[];self.abort=0;self.resident=None;self.unload_stuck=False

@pytest.fixture
def upstream():
    state=State()
    def handler(native):
        class H(BaseHTTPRequestHandler):
            def log_message(self,*a):pass
            def send(self,data,status=200,kind='application/json'):
                if isinstance(data,dict) or isinstance(data,list):data=json.dumps(data).encode()
                self.send_response(status);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)));self.end_headers()
                try:self.wfile.write(data)
                except (BrokenPipeError,ConnectionResetError):pass
            def do_GET(self):
                if self.headers.get('Authorization')!='Bearer '+PRIVATE:return self.send({},401)
                state.calls.append((native,self.path))
                if not native:return self.send({},404)
                if self.path=='/health':return self.send({'status':'ok'})
                if self.path=='/v1/models':return self.send({'data':[{'id':state.resident or 'local-worker'}]})
                if self.path=='/slots':return self.send([{'n_ctx':8192,'is_processing':state.busy}])
                self.send({},404)
            def do_POST(self):
                if self.headers.get('Authorization')!='Bearer '+PRIVATE:return self.send({},401)
                raw=self.rfile.read(int(self.headers.get('Content-Length','0')))
                b=json.loads(raw) if raw else {}
                state.calls.append((native,self.path))
                if self.path.startswith('/api/models/unload/') and not native:
                    if not state.unload_stuck:state.resident=None
                    return self.send({})
                if self.path in ['/upstream/'+a+'/v1/chat/completions/input_tokens' for a in ('local-worker','local-architect')] and not native:
                    if state.mode=='count_fail':return self.send({},404)
                    state.resident=b['model']
                    return self.send({'input_tokens':state.count})
                if self.path!='/v1/chat/completions' or native:return self.send({},404)
                if state.delay:time.sleep(state.delay)
                base={'id':'test1','model':state.resident or 'local-worker'}
                if not b.get('stream'):
                    msg,reason=state.reply(b,base) if hasattr(state,'reply') else ({'role':'assistant','content':'OK'},'stop')
                    return self.send(dict(base,choices=[{'index':0,'message':msg,'finish_reason':reason}],usage={'prompt_tokens':state.count,'completion_tokens':5,'total_tokens':state.count+5}))
                delta={'content':'OK'};reason='stop'
                if b.get('tools'):
                    delta={'tool_calls':[{'index':0,'id':'call1','type':'function','function':{'name':'lookup_demo','arguments':'{"key":"alpha"}' if state.mode!='badtool' else '{"key":"wrong"}'}}]};reason='tool_calls'
                events=[dict(base,choices=[{'index':0,'delta':delta,'finish_reason':None}]),dict(base,choices=[{'index':0,'delta':{},'finish_reason':reason}])]
                if state.mode=='busy':state.busy=True
                if b.get('stream_options',{}).get('include_usage'):
                    events.append(dict(base,choices=[],usage={'prompt_tokens':state.count,'completion_tokens':5,'total_tokens':state.count+5}))
                data=''.join('data: '+json.dumps(e)+'\n\n' for e in events)
                if state.mode!='truncate':data+='data: [DONE]\n\n'
                self.send(data.encode(),kind='text/event-stream')
        return H
    servers=[ThreadingHTTPServer(('127.0.0.1',0),handler(native)) for native in (False,True)]
    for s in servers:threading.Thread(target=s.serve_forever,daemon=True).start()
    try:yield state,[s.server_port for s in servers]
    finally:
        for s in servers:s.shutdown();s.server_close()


def scenario(tmp_path,upstream,fn):
    state,ports=upstream
    async def run():
        p=profile();l=Ledger(tmp_path/'state.db');l.recover(quiescent=True);l.stage(p.id);l.finish_activation(smoke_pass=True,quiescent=True)
        runtime=SwapRuntime(*ports,PRIVATE,lambda port:port in ports)
        def sample():return dict(t=time.monotonic(),**{k:v+3*1024**3 for k,v in RESERVE.items()})
        def abort():state.abort+=1;return True
        svc=LabService(p,l,runtime,Watchdog(sample,interval=.03),abort,deadline=3)
        try:
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=create_app(svc,KEY)),base_url='http://test',headers={'Authorization':'Bearer '+KEY}) as c:
                await fn(c,l,svc,state)
        finally:await runtime.close()
    asyncio.run(run())

BODY={'model':'local-worker','messages':[{'role':'user','content':'OK'}],'max_tokens':128}

def test_real_http_wire(tmp_path,upstream):
    async def run(c,l,svc,s):
        assert (await c.get('/v1/models')).json()['data'][0]['id']=='local-worker'
        assert (await c.get('/health')).json()['mode']=='lab_only'
        assert (await c.get('/running')).status_code==404
        assert (await c.get('/v1/models',headers={'Authorization':'Bearer wrong'})).status_code==401
        r=await c.post('/v1/chat/completions',json=BODY);assert r.status_code==200 and r.json()['choices'][0]['message']['content']=='OK'
        r=await c.post('/v1/chat/completions',json=dict(BODY,stream=True,tools=[TOOL]));assert 'data: [DONE]' in r.text and 'lookup_demo' in r.text
        assert all(not native for native,path in s.calls if path.endswith('input_tokens') or path=='/v1/chat/completions')
        assert l.status()['owner'] is None and svc.warm and s.abort==0
    scenario(tmp_path,upstream,run)

@pytest.mark.parametrize('mode',['truncate','busy','badtool','count_fail'])
def test_failed_stream_never_success(tmp_path,upstream,mode):
    async def run(c,l,svc,s):
        s.mode=mode
        r=await c.post('/v1/chat/completions',json=dict(BODY,stream=True,**({'tools':[TOOL]} if mode=='badtool' else {})))
        assert '[DONE]' not in r.text and 'execution_failed' in r.text
        if mode=='badtool':assert 'lookup_demo' not in r.text
        assert l.status()['owner'] and l.status()['state']=='QUARANTINED' and s.abort==1
        assert (await c.post('/v1/chat/completions',json=BODY)).status_code==503
    scenario(tmp_path,upstream,run)

def test_context_overflow_before_generation(tmp_path,upstream):
    async def run(c,l,svc,s):
        s.count=8192
        assert (await c.post('/v1/chat/completions',json=BODY)).status_code==400
        assert (False,'/v1/chat/completions') not in s.calls
        assert l.status()['state']=='READY' and l.status()['owner'] is None and s.abort==0
        r=await c.post('/v1/chat/completions',json=dict(BODY,stream=True))
        assert 'context_length_exceeded' in r.text and '[DONE]' not in r.text
        s.count=30
        assert (await c.post('/v1/chat/completions',json=BODY)).status_code==200
    scenario(tmp_path,upstream,run)

def test_independent_watchdog(tmp_path,upstream):
    async def run(c,l,svc,s):
        s.delay=1.0;before=time.monotonic()
        def sample():
            values={k:v+3*1024**3 for k,v in RESERVE.items()}
            if time.monotonic()-before>.15:values['ram']=1
            return dict(t=time.monotonic(),**values)
        svc.watchdog.sample=sample
        r=await c.post('/v1/chat/completions',json=dict(BODY,stream=True))
        assert '[DONE]' not in r.text and l.status()['state']=='QUARANTINED' and time.monotonic()-before<.9
    scenario(tmp_path,upstream,run)

def test_concurrent_fifo(tmp_path,upstream):
    async def run(c,l,svc,s):
        s.delay=.1
        rows=await asyncio.gather(*[c.post('/v1/chat/completions',json=BODY) for _ in range(3)])
        assert all(r.status_code==200 for r in rows)
        assert l.status()['owner'] is None
        path=[p for _,p in s.calls if p.endswith('input_tokens') or p=='/v1/chat/completions']
        assert path==['/upstream/local-worker/v1/chat/completions/input_tokens','/v1/chat/completions']*3
    scenario(tmp_path,upstream,run)

def test_reject_before_upstream(tmp_path,upstream):
    async def run(c,l,svc,s):
        for b in [dict(BODY,model='unknown'),dict(BODY,extra='x'),dict(BODY,max_tokens=99999)]:assert (await c.post('/v1/chat/completions',json=b)).status_code==400
        assert not s.calls
    scenario(tmp_path,upstream,run)

@pytest.mark.parametrize('raw',[b'{"a":"\\ud800"}',b'['*70+b'0'+b']'*70])
def test_strict_json_limits(raw):
    with pytest.raises(ContractError):strict_json(raw)

@pytest.mark.skipif(os.name!='nt',reason='native Windows containment qualification')
def test_windows_job_smoke(tmp_path):
    import sys
    from alie.winjob import WindowsJob
    j=WindowsJob()
    try:
        j.start([sys.executable,'-c','import time;time.sleep(30)'],tmp_path)
        assert j.stop()
    finally:j.close()


def test_cancel_active_quarantines(tmp_path,upstream):
    async def run(c,l,svc,s):
        s.delay=.8
        async def emit(e):pass
        task=asyncio.create_task(svc.execute(BODY,emit))
        for _ in range(100):
            if (False,'/v1/chat/completions') in s.calls:break
            await asyncio.sleep(.01)
        assert (False,'/v1/chat/completions') in s.calls
        task.cancel()
        with pytest.raises(asyncio.CancelledError):await task
        assert l.status()['state']=='QUARANTINED' and l.status()['owner'] and s.abort==1
    scenario(tmp_path,upstream,run)


def test_idle_pressure_quarantines(tmp_path,upstream):
    async def run(c,l,svc,s):
        svc.watchdog.sample=lambda:dict(t=time.monotonic(),ram=0,vram=10**12,commit=10**12)
        await asyncio.wait_for(svc.monitor_idle(),2)
        assert l.status()['state']=='QUARANTINED' and s.abort==1
    scenario(tmp_path,upstream,run)


def test_usage_and_tool_choice():
    from alie.lab_runtime import verify_usage,verify_choice
    verify_usage({'prompt_tokens':30,'completion_tokens':10},BODY,30)
    for u in ({'prompt_tokens':31,'completion_tokens':10},{'prompt_tokens':30,'completion_tokens':129}):
        with pytest.raises(ContractError):verify_usage(u,BODY,30)
    with pytest.raises(ContractError):verify_usage(None,dict(BODY,stream_options={'include_usage':True}),30)
    with pytest.raises(ContractError):verify_choice(dict(BODY,tool_choice='required'),[])
    with pytest.raises(ContractError):verify_choice(dict(BODY,tool_choice='none'),['lookup_demo'])


def test_pointer_fetch_rejects_wrong_revision(tmp_path):
    from alie.model_fetch import fetch_model,model_record
    from types import SimpleNamespace
    r=model_record('worker');f=r['files'][0]
    def meta(*a,**k):return SimpleNamespace(commit_hash='wrong',size=f['bytes'],etag=f['sha256'])
    with pytest.raises(ContractError):fetch_model('worker',tmp_path,api=(lambda **k:'fake',meta,lambda **k:pytest.fail('download invoked')))
    def meta_ok(*a,**k):return SimpleNamespace(commit_hash=r['revision'],size=f['bytes'],etag=f['sha256'])
    assert fetch_model('worker',tmp_path,api=(lambda **k:'fake',meta_ok,lambda **k:pytest.fail('download invoked')))['pointer_verified']


def test_trial_hash_changes_settings():
    from alie.lab_deploy import execution_hash
    from alie.architect import BASE
    assert execution_hash({},8192,BASE,'qwen4-iq4xs')!=execution_hash({},8192,dict(BASE,cache_mib=512),'qwen4-iq4xs')


def test_tcp_client_to_two_upstreams(tmp_path,upstream):
    # Full network path: actual Uvicorn listener -> swap HTTP fixture -> native HTTP fixture.
    import socket,uvicorn
    async def run(c,l,svc,s):
        sock=socket.socket();sock.bind(('127.0.0.1',0));sock.listen(16);port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(create_app(svc,KEY),log_level='critical',access_log=False,lifespan='off',ws='none'))
        task=asyncio.create_task(server.serve(sockets=[sock]))
        try:
            for _ in range(100):
                if server.started:break
                await asyncio.sleep(.02)
            assert server.started
            async with httpx.AsyncClient(base_url=f'http://127.0.0.1:{port}',headers={'Authorization':'Bearer '+KEY},trust_env=False) as cli:
                async with cli.stream('POST','/v1/chat/completions',json=dict(BODY,stream=True)) as resp:
                    assert resp.status_code==200
                    out=await resp.aread();assert b'[DONE]' in out
                assert (await cli.get('/running')).status_code==404
        finally:
            server.should_exit=True;await asyncio.wait_for(task,5);sock.close()
    scenario(tmp_path,upstream,run)


def test_lab_renderer_checks_runtime_directory(tmp_path,monkeypatch):
    from alie import lab_deploy as d
    from alie.common import read_json,sha256_file
    from test_core import artifact
    root=tmp_path/'artifacts';root.mkdir()
    native=artifact(root,'native/llama-server.exe',b'test');swap=artifact(root,'swap/llama-swap.exe',b'test2');model=artifact(root,'model.gguf',b'GGUFtest')
    # Small synthetic artifacts only; production worker identity verifier unchanged.
    monkeypatch.setattr(d,'verify_worker_identity',lambda m:None)
    manifest={'schema':1,'runtime_commit':d.PIN,'swap_commit':d.SWAP_PIN,'runtime_files':[native],'swap_files':[swap],'model_files':[model],'model_source':'synthetic','model_revision':'a'*40,'quantization':'Q6_K'}
    (root/'native'/'unknown.dll').write_bytes(b'unlisted')
    with pytest.raises(ContractError,match='unlisted'):d.render_trial(root,manifest,tmp_path/'lab1',8192)
    (root/'native'/'unknown.dll').unlink()
    r=d.render_trial(root,manifest,tmp_path/'lab2',8192)['record']
    assert '--api-key-file' in r['argv'] and r['alias']=='local-worker'
    assert 'native.key' in str(r['argv']) and (tmp_path/'lab2'/'native.key').read_text().startswith('sk-alie-private-')
    assert 'sk-alie-private-' not in (tmp_path/'lab2'/'trial.json').read_text()
