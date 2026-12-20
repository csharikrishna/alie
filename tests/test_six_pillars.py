"""Cross-pillar fault witnesses. No claimed physical model performance."""
import asyncio,json,socket,sqlite3
from email.message import Message
import pytest,uvicorn
from alie.agent_store import AgentStore
from alie.agent_client import run
from alie.common import ContractError
from alie.knowledge_cli import Tools, managed_tool
from alie.knowledge_store import KnowledgeStore
from alie.knowledge_web import read_response
from alie.ledger import Ledger
from alie.lab_service import create_app
from test_agent_memory import config,response,turn
from test_lab import upstream,KEY,TOOL
from test_m4 import dual_scenario


def tables(p):
    with sqlite3.connect(p) as db:return db.execute("SELECT name FROM sqlite_master WHERE type='table' ORDER BY name").fetchall()

@pytest.mark.parametrize('owner,other', [('agent','knowledge'),('agent','ledger'),('knowledge','agent'),('knowledge','ledger'),('ledger','agent'),('ledger','knowledge')])
def test_storage_domains_do_not_mix(tmp_path,owner,other):
    p=tmp_path/'state.sqlite';cs={'agent':AgentStore,'ledger':Ledger,'knowledge':lambda p:KnowledgeStore(p,'w')}
    cs[owner](p);before=tables(p)
    with pytest.raises(ContractError,match='storage domain'):cs[other](p)
    assert tables(p)==before

def test_knowledge_rechecks_identity(tmp_path):
    p=tmp_path/'knowledge';s=KnowledgeStore(p,'w')
    with sqlite3.connect(p) as db:db.execute("UPDATE knowledge_identity SET workspace='other'")
    with pytest.raises(ContractError,match='different workspace'):s.search('text')

def test_truncation_cannot_unlock_dependency(tmp_path):
    a=AgentStore(tmp_path/'agents');a.create('w','a',config());a.create('w','b',config(deps=['a']))
    s=a.append_user('w','a',0,'implement');s=run(a,'w','a',s['revision'],8090,KEY,lambda *x:response(text='partial',finish='length'))
    with pytest.raises(ContractError,match='truncated'):a.complete('w','a',s['revision'],{'summary':'finished','evidence':['a'*64]})
    b=a.append_user('w','b',0,'review')
    with pytest.raises(ContractError,match='dependency'):a.begin('w','b',b['revision'])

def test_compaction_cannot_forget_tool_identity(tmp_path):
    a=AgentStore(tmp_path/'agents');a.create('w','a',config(tools=[TOOL]));s=a.append_user('w','a',0,'lookup '+('x '*1000))
    calls=[{'id':'old-call','type':'function','function':{'name':'lookup_demo','arguments':'{"key":"alpha"}'}}]
    transport=lambda *x:response(text=None,calls=calls,finish='tool_calls')
    s=run(a,'w','a',s['revision'],8090,KEY,transport);s=a.tool_start('w','a',s['revision']);s=a.tool_result('w','a',s['revision'],s['operation']['id'],'result')
    s=run(a,'w','a',s['revision'],8090,KEY,lambda *x:response(text='done '+('y '*1000)))
    s=turn(a,content='next question',answer='next answer');p=a.compact_plan('w','a',s['revision'],1)
    summary={'facts':[{'text':'lookup completed','sources':list(p['source'])}],'decisions':[],'open_tasks':[],'risks':[],'omitted':[]}
    s=a.compact_apply('w','a',s['revision'],1,p['source_hash'],summary);assert 'old-call' not in json.dumps(s['messages'])
    s=a.append_user('w','a',s['revision'],'new lookup')
    with pytest.raises(ContractError,match='archived tool'):run(a,'w','a',s['revision'],8090,KEY,transport)
    assert a.get('w','a')['status']=='UNKNOWN'

def test_search_refuses_corrupted_raw_evidence(tmp_path):
    s=KnowledgeStore(tmp_path/'knowledge','w');body='def alpha():\n    return 1\n';r=s.ingest('code','a.py','a',body,'test',body.encode())
    assert s.search('alpha')['results'] and s.symbol_lookup('alpha')['results']
    with sqlite3.connect(s.path) as db:db.execute('UPDATE sources SET raw=? WHERE id=?',(b'wrong',r['source_id']))
    for retrieve in (lambda:s.search('alpha'),lambda:s.symbol_lookup('alpha')):
        with pytest.raises(ContractError,match='raw source integrity'):retrieve()

def knowledge_tool():
    return {'type':'function','function':{'name':'knowledge_search','parameters':{'type':'object','properties':{'query':{'type':'string'},'k':{'type':'integer'}},'required':['query','k'],'additionalProperties':False}}}

def call():return {'id':'k1','type':'function','function':{'name':'knowledge_search','arguments':'{"query":"evidence","k":1}'}}

def test_result_commit_failure_never_reexecutes(tmp_path,monkeypatch):
    p=tmp_path/'agent';a=AgentStore(p);a.create('w','a',config(tools=[knowledge_tool()]));s=a.append_user('w','a',0,'research')
    s=run(a,'w','a',s['revision'],8090,KEY,lambda *x:response(text=None,calls=[call()],finish='tool_calls'))
    tools=Tools(KnowledgeStore(tmp_path/'knowledge','w'));calls=[]
    monkeypatch.setattr(tools,'call',lambda *args:calls.append(args) or {'result':'evidence'})
    def fail(*args):raise OSError('simulated disk failure')
    monkeypatch.setattr(AgentStore,'tool_result',fail)
    with pytest.raises(OSError,match='disk failure'):managed_tool(tools,p,'w','a',s['revision'],True)
    current=a.get('w','a');assert current['status']=='UNKNOWN' and current['operation']['kind']=='tool'
    with pytest.raises(ContractError):managed_tool(tools,p,'w','a',current['revision'],True)
    assert len(calls)==1

def test_duplicate_encoding_rejected():
    class R:
        headers=Message()
        def read1(self,_):return b''
        def getheader(self,key,default=None):return self.headers.get(key,default)
    r=R();r.headers.add_header('Content-Encoding','identity');r.headers.add_header('Content-Encoding','gzip')
    with pytest.raises(ContractError,match='encoding'):read_response(r,float('inf'))

def test_full_managed_handoff_over_tcp(tmp_path,upstream):
    async def verify(c,ledger,svc,state):
        a=AgentStore(tmp_path/'agents');a.create('w','a',config(tools=[knowledge_tool()]));a.create('w','review',config('local-architect',['a']))
        kb=KnowledgeStore(tmp_path/'knowledge','w');body='The verified evidence uses atomic writes.';source=kb.ingest('document','notes','notes',body,'test',body.encode());tools=Tools(kb)
        first=a.append_user('w','a',0,'Find evidence');review=a.append_user('w','review',0,'Review implementation')
        with pytest.raises(ContractError,match='dependency'):a.begin('w','review',review['revision'])
        def reply(b,base):
            if b['model']=='local-worker' and b['messages'][-1]['role']=='user':return {'role':'assistant','content':None,'tool_calls':[call()]},'tool_calls'
            if b['model']=='local-worker':
                data=json.loads(b['messages'][-1]['content']);assert data['results'][0]['source_id']==source['source_id'];assert data['results'][0]['content']==body
            else:assert 'Approved finding: atomic writes' in b['messages'][1]['content'] and body not in b['messages'][1]['content']
            return {'role':'assistant','content':'OK'},'stop'
        state.reply=reply
        sock=socket.socket();sock.bind(('127.0.0.1',0));sock.listen(16);port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(create_app(svc,KEY),log_level='critical',access_log=False,lifespan='off',ws='none'));task=asyncio.create_task(server.serve(sockets=[sock]))
        try:
            for _ in range(100):
                if server.started:break
                await asyncio.sleep(.02)
            assert server.started
            first=await asyncio.to_thread(run,a,'w','a',first['revision'],port,KEY);assert first['status']=='TOOL_PENDING'
            with pytest.raises(ContractError,match='approval'):managed_tool(tools,a.path,'w','a',first['revision'],False)
            first=await asyncio.to_thread(managed_tool,tools,a.path,'w','a',first['revision'],True)
            result=json.loads(first['messages'][-1]['content'])['results'][0];assert kb.read(result['chunk_id'])['content']==body
            first=await asyncio.to_thread(run,a,'w','a',first['revision'],port,KEY)
            a.complete('w','a',first['revision'],{'summary':'Approved finding: atomic writes','evidence':[result['chunk_id']]})
            review=await asyncio.to_thread(run,a,'w','review',review['revision'],port,KEY)
            assert review['status']=='READY' and svc.switches==1 and ledger.status()['owner'] is None and state.abort==0
            for agent in ('a','review'):
                for ev in a.events('w',agent):
                    if ev['kind']=='inference_committed':assert ledger.operation_status(ev['detail']['operation'])['state']=='SUCCEEDED'
        finally:server.should_exit=True;await asyncio.wait_for(task,5);sock.close()
    dual_scenario(tmp_path,upstream,verify)

@pytest.mark.parametrize('damage', ['wrong_plan','missing_control','foreign_table'])
def test_ledger_damage_blocks_reasoning_and_trips_containment(tmp_path,upstream,damage):
    from test_lab import scenario,BODY
    async def verify(c,ledger,svc,state):
        assert (await c.get('/health')).status_code==200
        with sqlite3.connect(ledger.path) as db:
            if damage=='wrong_plan':db.execute("UPDATE control SET profile=?",('f'*64,))
            elif damage=='missing_control':db.execute('DELETE FROM control')
            else:db.execute('CREATE TABLE foreign_state(id INTEGER)')
        assert (await c.get('/health')).status_code==503
        await svc.await_abort()
        assert svc.faulted and state.abort==1
        assert (await c.post('/v1/chat/completions',json=BODY)).status_code==503
        assert not state.calls
    scenario(tmp_path,upstream,verify)


def test_research_to_knowledge_to_architect(tmp_path,upstream,monkeypatch):
    """Actual gateway, local search-provider wire and durable RAG; public fetch fixture only."""
    import base64,threading
    from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
    import alie.knowledge_cli as cli
    query='atomic write documentation';url='https://example.org/atomic';body='Atomic replacement prevents partial file visibility.';seen=[]
    class Provider(BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def do_POST(self):
            seen.append(self.rfile.read(int(self.headers['Content-Length'])).decode())
            data=json.dumps({'results':[{'url':url,'title':'fixture','content':'unverified snippet'}]}).encode()
            self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data)
    provider=ThreadingHTTPServer(('127.0.0.1',0),Provider);thread=threading.Thread(target=provider.serve_forever,daemon=True);thread.start()
    original=cli.worker
    def research_worker(cmd,timeout):
        if cmd['op']=='fetch':
            assert cmd['url']==url
            return {'url':url,'redirects':[url],'title':'fixture','body':body,'parser':'utf8-v1','raw':base64.b64encode(body.encode()).decode()}
        return original(cmd,timeout)
    monkeypatch.setattr(cli,'worker',research_worker)
    def schema(name,props):
        return {'type':'function','function':{'name':name,'parameters':{'type':'object','properties':{k:{'type':v} for k,v in props.items()},'required':list(props),'additionalProperties':False}}}
    def tool_msg(name,id,args):return {'role':'assistant','content':None,'tool_calls':[{'id':id,'type':'function','function':{'name':name,'arguments':json.dumps(args)}}]},'tool_calls'
    async def verify(c,ledger,svc,state):
        a=AgentStore(tmp_path/'agent');a.create('w','a',config(tools=[schema('web_search',{'query':'string','k':'integer'}),schema('web_fetch',{'url':'string'}),knowledge_tool()]));a.create('w','audit',config('local-architect',['a']))
        kb=KnowledgeStore(tmp_path/'knowledge','w');tools=Tools(kb,True,provider.server_port)
        s=a.append_user('w','a',0,'Research atomic writing');audit=a.append_user('w','audit',0,'Review approved finding')
        def reply(b,base):
            if b['model']=='local-architect':
                assert 'Reviewed atomic write evidence' in b['messages'][1]['content'];return {'role':'assistant','content':'review complete'},'stop'
            last=b['messages'][-1]
            if last['role']=='user':return tool_msg('web_search','search-1',{'query':query,'k':1})
            result=json.loads(last['content'])
            if last['tool_call_id']=='search-1':
                assert result['results'][0]['trust']=='unverified_search_snippet';return tool_msg('web_fetch','fetch-1',{'url':result['results'][0]['url']})
            if last['tool_call_id']=='fetch-1':
                assert result['evidence'][0]['trust']=='untrusted_evidence';return tool_msg('knowledge_search','rag-1',{'query':'atomic replacement','k':1})
            assert result['results'][0]['content']==body;return {'role':'assistant','content':'research complete'},'stop'
        state.reply=reply
        sock=socket.socket();sock.bind(('127.0.0.1',0));sock.listen(16);port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(create_app(svc,KEY),log_level='critical',access_log=False,lifespan='off',ws='none'));task=asyncio.create_task(server.serve(sockets=[sock]))
        try:
            for _ in range(100):
                if server.started:break
                await asyncio.sleep(.02)
            assert server.started
            for expected in ('web_search','web_fetch','knowledge_search'):
                s=await asyncio.to_thread(run,a,'w','a',s['revision'],port,KEY);assert s['status']=='TOOL_PENDING'
                assert s['messages'][-1]['tool_calls'][0]['function']['name']==expected
                with pytest.raises(ContractError,match='approval'):managed_tool(tools,a.path,'w','a',s['revision'],False)
                s=await asyncio.to_thread(managed_tool,tools,a.path,'w','a',s['revision'],True)
            cid=json.loads(s['messages'][-1]['content'])['results'][0]['chunk_id'];assert kb.read(cid)['content']==body
            s=await asyncio.to_thread(run,a,'w','a',s['revision'],port,KEY);a.complete('w','a',s['revision'],{'summary':'Reviewed atomic write evidence','evidence':[cid]})
            audit=await asyncio.to_thread(run,a,'w','audit',audit['revision'],port,KEY)
            assert audit['messages'][-1]['content']=='review complete' and svc.switches==1 and len(seen)==1
            assert sum(e['kind']=='tool_intent' for e in a.events('w','a'))==3 and ledger.status()['owner'] is None
            with sqlite3.connect(kb.path) as db:assert db.execute('SELECT count(*) FROM outbound_calls').fetchone()[0]==2
        finally:server.should_exit=True;await asyncio.wait_for(task,5);sock.close()
    try:dual_scenario(tmp_path,upstream,verify)
    finally:provider.shutdown();provider.server_close();thread.join(5)
