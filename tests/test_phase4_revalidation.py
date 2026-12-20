"""Phase 4 regression witnesses; no public network or paid model calls."""
import base64
import sqlite3
from types import SimpleNamespace
from urllib.parse import quote
import pytest
from alie.common import ContractError
from alie import knowledge_web as web, knowledge_cli as cli
from alie.knowledge_store import KnowledgeStore
from alie.research_plan import research
from alie.m4_workflow import render_agents
from test_knowledge import Response


def test_nested_encoded_credential_rejected_before_dispatch(tmp_path,monkeypatch):
    t=cli.Tools(KnowledgeStore(tmp_path/'k','w'),True)
    token='ghp_'+'x'*36
    url='https://example.org/?q='+quote(quote(token,safe='').replace('_','%5F'),safe='')
    calls=[]
    monkeypatch.setattr(cli,'worker',lambda *a: calls.append(a))
    with pytest.raises(ContractError,match='credential'):t.call('web_fetch',{'url':url})
    assert not calls
    with sqlite3.connect(t.store.path) as db:assert not db.execute('SELECT * FROM outbound_calls').fetchall()


def install_connections(monkeypatch,responses):
    calls=[]
    class Connection:
        def __init__(self,host,*args):calls.append(host)
        def request(self,*a,**kw):pass
        def getresponse(self):return next(responses)
        def close(self):pass
    monkeypatch.setattr(web,'PinnedHTTPS',Connection)
    monkeypatch.setattr(web,'public_addresses',lambda host:[])
    return calls


def test_redirect_control_characters_before_normalization(monkeypatch):
    calls=install_connections(monkeypatch,iter([Response(302,[('Location','https://example.org/\tpublic')],b''),Response(200,[('Content-Type','text/plain')],b'ok')]))
    with pytest.raises(ContractError):web.fetch('https://example.org/')
    assert len(calls)==1


def test_ambiguous_content_type_rejected(monkeypatch):
    install_connections(monkeypatch,iter([Response(200,[('Content-Type','text/plain'),('Content-Type','text/html')],b'ok')]))
    with pytest.raises(ContractError):web.fetch('https://example.org/')


def fetch_payload(**changes):
    return dict({'url':'https://example.org/','redirects':['https://example.org/'],'title':'fixture','body':'public evidence','parser':'utf8-v1','raw':base64.b64encode(b'public evidence').decode()},**changes)


@pytest.mark.parametrize('changes',[{'url':'https://127.0.0.1/'},{'redirects':['https://example.net/','https://example.org/']},{'redirects':['https://example.org/','https://example.org/']},{'body':'unrelated extracted evidence'},{'parser':'unreviewed'}])
def test_invalid_worker_fetch_response_not_persisted(tmp_path,monkeypatch,changes):
    s=KnowledgeStore(tmp_path/'k','w');t=cli.Tools(s,True)
    monkeypatch.setattr(cli,'worker',lambda *a:fetch_payload(**changes))
    with pytest.raises(ContractError):t.call('web_fetch',{'url':'https://example.org/'})
    with sqlite3.connect(s.path) as db:assert not db.execute('SELECT * FROM sources').fetchall()


def test_invalid_worker_envelope(tmp_path,monkeypatch):
    def run(*args,stdout,**kwargs):
        stdout.write(b'{"ok":true}');return SimpleNamespace(returncode=0)
    monkeypatch.setattr(cli.subprocess,'run',run)
    with pytest.raises(ContractError):cli.worker({'op':'search'},1)


def test_provider_invalid_shape_reports_failure():
    def call(name,args):return {'results':[]} if name=='knowledge_search' else {'results':None}
    r=research(SimpleNamespace(web=True,call=call),'public question',True,1,0)
    assert r['completion_reason']=='provider_failed'


def test_redirect_aliases_do_not_duplicate_research_evidence():
    def call(name,args):
        if name=='knowledge_search':return {'results':[]}
        if name=='web_search':return {'results':[{'url':'https://example.org/a'},{'url':'https://example.org/b'}]}
        return {'url':'https://example.org/final','source_id':'a'*64,'evidence':[]}
    r=research(SimpleNamespace(web=True,call=call),'public question',True,2,0)
    assert len(r['sources_retrieved'])==1


def test_export_does_not_create_directory_through_alias(tmp_path):
    real=tmp_path/'real';real.mkdir();alias=tmp_path/'alias'
    try:alias.symlink_to(real,target_is_directory=True)
    except OSError:pytest.skip('symlinks unavailable')
    with pytest.raises(ContractError):render_agents(alias/'pack',{'local-worker':'local/local-worker'},{k:k for k in ('Read','Grep','Glob','Edit','Write')})
    assert not list(real.iterdir())


def test_managed_tool_does_not_initialize_missing_agent_database(tmp_path):
    p=tmp_path/'missing'/'agent';t=cli.Tools(KnowledgeStore(tmp_path/'k','w'))
    with pytest.raises(ContractError):cli.managed_tool(t,p,'w','a',0,True)
    assert not p.exists()


def test_direct_search_worker_metadata_cannot_bypass_policy(tmp_path,monkeypatch):
    t=cli.Tools(KnowledgeStore(tmp_path/'k','w'),True)
    token='ghp_'+'x'*36
    monkeypatch.setattr(cli,'worker',lambda *a:{'results':[{'url':'https://example.org/','title':token},{'url':'https://127.0.0.1/'},{'url':'https://example.net/','trust':'trusted'},{'url':'https://EXAMPLE.NET/#dup'}]})
    r=t.call('web_search',{'query':'public','k':4})
    assert len(r['results'])==1 and r['results'][0]['url']=='https://example.net/' and r['results'][0]['trust']=='unverified_search_snippet'
    assert token not in str(r)


def test_malformed_fetch_result_is_structured_failure():
    def call(name,args):
        if name=='knowledge_search':return {'results':[]}
        if name=='web_search':return {'results':[{'url':'https://example.org/a'}]}
        return {'url':'https://example.org/a'}
    r=research(SimpleNamespace(web=True,call=call),'public question',True,1,0)
    assert r['completion_reason']=='no_acquired_evidence' and r['failures'][0]['stage']=='fetch'


def pending_web(tmp_path):
    from alie.agent_store import AgentStore
    from test_agent_memory import config,response
    a=AgentStore(tmp_path/'agent')
    tool={'type':'function','function':{'name':'web_search','parameters':{'type':'object','properties':{'query':{'type':'string'},'k':{'type':'integer'}},'required':['query','k'],'additionalProperties':False}}}
    a.create('w','a',config(tools=[tool]));s=a.append_user('w','a',0,'find evidence');i=a.begin('w','a',s['revision'])
    st=a.commit('w','a',i['checkpoint']['revision'],i['checkpoint']['operation']['id'],response(text=None,calls=[{'id':'call1','type':'function','function':{'name':'web_search','arguments':'{"query":"public","k":1}'}}],finish='tool_calls'))
    return a,st


def test_disabled_managed_web_call_keeps_pending_checkpoint(tmp_path):
    a,st=pending_web(tmp_path);t=cli.Tools(KnowledgeStore(tmp_path/'k','w'))
    with pytest.raises(ContractError,match='disabled'):cli.managed_tool(t,a.path,'w','a',st['revision'],True)
    assert a.get('w','a')==st
    assert not any(e['kind']=='tool_intent' for e in a.events('w','a'))


def test_uncertain_managed_fetch_never_replayed(tmp_path,monkeypatch):
    a,st=pending_web(tmp_path);t=cli.Tools(KnowledgeStore(tmp_path/'k','w'),True)
    called=[]
    def fail(*args):called.append(args);raise OSError('lost reply')
    monkeypatch.setattr(cli,'worker',fail)
    with pytest.raises(OSError):cli.managed_tool(t,a.path,'w','a',st['revision'],True)
    current=a.get('w','a');assert current['status']=='UNKNOWN'
    with pytest.raises(ContractError):cli.managed_tool(t,a.path,'w','a',current['revision'],True)
    assert len(called)==1
    with sqlite3.connect(t.store.path) as db:assert db.execute('SELECT count(*) FROM outbound_calls').fetchone()[0]==1


def fake_mcp(monkeypatch):
    """Registration fixture, not a real SDK or stdio negotiation."""
    import sys
    from types import ModuleType
    registered={}
    class Server:
        def __init__(self,name):assert name=='ALIE Knowledge'
        def tool(self):
            def add(fn):registered[fn.__name__]=fn;return fn
            return add
        def run(self,transport):assert transport=='stdio'
    for name in ('mcp','mcp.server','mcp.server.mcpserver'):
        monkeypatch.setitem(sys.modules,name,ModuleType(name))
    sys.modules['mcp.server.mcpserver'].MCPServer=Server
    return registered


def test_mcp_missing_database_fails_without_initialization(tmp_path,monkeypatch):
    from alie.knowledge_mcp import main
    registered=fake_mcp(monkeypatch);path=tmp_path/'missing'/'k'
    with pytest.raises(ContractError):main(['--db',str(path),'--workspace','w'])
    assert not path.exists() and not registered


@pytest.mark.parametrize('enable_web',[False,True])
def test_mcp_registration_and_local_tool_contract(tmp_path,monkeypatch,enable_web):
    from alie.knowledge_mcp import main
    registered=fake_mcp(monkeypatch);s=KnowledgeStore(tmp_path/'k','w')
    sid=s.ingest('document','fixture','fixture','local zebra evidence','fixture')['source_id']
    args=['--db',str(s.path),'--workspace','w']+(['--enable-web'] if enable_web else [])
    main(args)
    expected={'knowledge_search','code_search','symbol_lookup','source_read','adaptive_search','related_code'}
    if enable_web:expected|={'web_research','web_search','web_fetch'}
    assert set(registered)==expected
    r=registered['knowledge_search']('zebra',1)['results'][0]
    assert r['source_id']==sid and registered['source_read'](r['chunk_id'])['content']=='local zebra evidence'
    if enable_web:
        monkeypatch.setattr(cli,'worker',lambda *a:pytest.fail('local research must not invoke worker'))
        assert registered['web_research']('zebra',False)['completion_reason']=='local_only'


def test_competing_managed_approvals_dispatch_only_once(tmp_path,monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    import threading
    a,st=pending_web(tmp_path);t=cli.Tools(KnowledgeStore(tmp_path/'k','w'),True)
    started=threading.Event();release=threading.Event();calls=[]
    def search(*args):
        calls.append(args);started.set();assert release.wait(5);return {'results':[]}
    monkeypatch.setattr(cli,'worker',search)
    with ThreadPoolExecutor(2) as pool:
        first=pool.submit(cli.managed_tool,t,a.path,'w','a',st['revision'],True)
        try:
            assert started.wait(5)
            second=pool.submit(cli.managed_tool,t,a.path,'w','a',st['revision'],True)
            with pytest.raises(ContractError):second.result(timeout=5)
        finally:release.set()
        assert first.result(timeout=5)['status']=='READY'
    assert len(calls)==1
    with sqlite3.connect(t.store.path) as db:assert db.execute('SELECT count(*) FROM outbound_calls').fetchone()[0]==1


def test_actual_http_research_cache_and_no_private_query_leak(tmp_path,monkeypatch):
    from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
    import threading,json
    from urllib.parse import parse_qs
    seen=[];fetches=[]
    class Provider(BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def do_POST(self):
            seen.append(parse_qs(self.rfile.read(int(self.headers['Content-Length'])).decode()))
            body=json.dumps({'results':[{'url':'https://example.org/','title':'fixture','content':'snippet'}]}).encode()
            self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    srv=ThreadingHTTPServer(('127.0.0.1',0),Provider);thread=threading.Thread(target=srv.serve_forever,daemon=True);thread.start()
    original=cli.worker
    def acquire(cmd,timeout):
        if cmd['op']=='fetch':fetches.append(cmd);return fetch_payload()
        return original(cmd,timeout)
    monkeypatch.setattr(cli,'worker',acquire)
    try:
        s=KnowledgeStore(tmp_path/'k','w');s.ingest('document','internal','internal','public private fixture information','fixture')
        t=cli.Tools(s,True,srv.server_port);args={'query':'public','external':True,'pages':1,'max_age':3600}
        assert t.call('web_research',args)['sources_retrieved'][0]['origin']=='acquired'
        assert t.call('web_research',args)['sources_retrieved'][0]['origin']=='cache'
        assert seen==[{'q':['public'],'format':['json']}]*2 and len(fetches)==1
        with sqlite3.connect(s.path) as db:assert db.execute('SELECT count(*) FROM outbound_calls').fetchone()[0]==3
    finally:srv.shutdown();srv.server_close();thread.join(5)
