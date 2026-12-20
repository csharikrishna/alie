"""Fault-oriented knowledge contracts, real SQLite/FTS and optional actual native sqlite-vec."""
import io
import json
import os
import socket
import sqlite3
import threading
from email.message import Message
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs
import pytest
from alie.common import ContractError, sha256_file
from alie.knowledge_store import KnowledgeStore, chunks, vector
from alie.knowledge_cli import Tools, managed_tool, worker
from alie import knowledge_web as web


def test_source_versions_exact_citations_and_removal(tmp_path):
    s=KnowledgeStore(tmp_path/'k.db','project')
    old=s.ingest('code','app.py','app','def connect_db():\n    return "old_connection"\n','test')
    result=s.symbol_lookup('connect_db')['results'][0];assert result['line_start']==1 and result['line_end']==2
    c=result['chunk_id'];assert s.read(c)['content'].startswith('def connect_db')
    assert s.ingest('code','app.py','app','def connect_db():\n    return "old_connection"\n','test')['reused']
    new=s.ingest('code','app.py','app','def connect_db():\n    return "new_connection"\n','test')
    assert new['source_id']!=old['source_id'] and not s.read(c)['active']
    assert not s.search('old')['results'] and s.search('new')['results'][0]['source_id']==new['source_id']
    s.deactivate(new['source_id']);assert not s.symbol_lookup('connect_db')['results']
    s.ingest('code','app.py','app','def connect_db():\n    return "old_connection"\n','test');assert s.read(c)['active']
    assert len(s.search('connect')['results'])==1


def test_scope_and_tampered_source(tmp_path):
    p=tmp_path/'k.db';s=KnowledgeStore(p,'a');s.ingest('document','private','title','confidential content','test');r=s.search('confidential')['results'][0]
    with pytest.raises(ContractError,match='different workspace'):KnowledgeStore(p,'b')
    b=KnowledgeStore(tmp_path/'b.db','b');assert not b.search('confidential')['results']
    with pytest.raises(ContractError):b.read(r['chunk_id'])
    with sqlite3.connect(p) as db:db.execute("UPDATE sources SET locator='fake' WHERE id=?",(r['source_id'],))
    with pytest.raises(ContractError,match='integrity'):s.read(r['chunk_id'])


def test_fts_syntax_and_path_safety(tmp_path):
    s=KnowledgeStore(tmp_path/'db','a');root=tmp_path/'repo';root.mkdir();(root/'src.py').write_text('def find_user():\n    return "hello"\n')
    s.ingest_file(root,'src.py');assert s.search('hello OR "*" NEAR(')['results']
    (root/'.env').write_text('SECRET');(root/'credentials.txt').write_text('SECRET')
    for x in ('.env','credentials.txt','../db','CON.txt'):
        with pytest.raises(ContractError):s.ingest_file(root,x)
    try:(root/'linked.txt').symlink_to(root/'src.py')
    except OSError:return
    with pytest.raises(ContractError):s.ingest_file(root,'linked.txt')


def test_chunk_offsets_long_lines_and_unicode(tmp_path):
    body='def f():\r\n    # café\r\n    return "'+('é'*4000)+'"\r\n'
    s=KnowledgeStore(tmp_path/'db','a');r=s.ingest('code','a.py','a',body,'test');rows=s.active_chunks(r['source_id'])
    for cid,_ in rows:
        c=s.read(cid);assert c['content']==body[c['char_start']:c['char_end']];assert 1<=c['line_start']<=c['line_end']<=3
    assert max(len(x[1]) for x in rows)<=1400


def test_quota_rolls_back_old_active_version(tmp_path,monkeypatch):
    import alie.knowledge_store as k
    s=KnowledgeStore(tmp_path/'db','a');old=s.ingest('document','x','x','old data','test')
    monkeypatch.setattr(k,'MAX_BYTES',10)
    with pytest.raises(ContractError,match='quota'):s.ingest('document','x','x','too much data for quota','test')
    assert s.search('old')['results'][0]['source_id']==old['source_id']


def test_embedding_atomic_and_wrong_profile(tmp_path):
    s=KnowledgeStore(tmp_path/'db','a');r=s.ingest('document','x','x','data '*500,'test');rows=s.active_chunks(r['source_id']);m='a'*64
    with pytest.raises(ContractError):s.add_vectors(r['source_id'],m,2,{rows[0][0]:[1,0]})
    with pytest.raises(ContractError):s.add_vectors(r['source_id'],m,2,{cid:[0,0] for cid,_ in rows})
    with sqlite3.connect(s.path) as db:assert db.execute('select count(*) from embeddings').fetchone()[0]==0
    s.add_vectors(r['source_id'],m,2,{cid:[1,0] for cid,_ in rows})
    with pytest.raises(ContractError):s.add_vectors(r['source_id'],m,3,{cid:[1,0,0] for cid,_ in rows})
    with pytest.raises(ContractError,match='extension'):s.search('data',semantic=(m,2,[1,0]))


def test_real_native_hybrid_search(tmp_path):
    ext=os.environ.get('ALIE_TEST_VEC_EXTENSION')
    if not ext:pytest.skip('reviewed native sqlite-vec test extension not supplied')
    p=Path(ext);s=KnowledgeStore(tmp_path/'db','a',(p,sha256_file(p)));m='a'*64
    a=s.ingest('document','a','one','authentication identity access','test');b=s.ingest('document','b','two','database indexing pooling','test')
    for r,v in ((a,[1,0]),(b,[0,1])):s.add_vectors(r['source_id'],m,2,{cid:v for cid,_ in s.active_chunks(r['source_id'])})
    r=s.search('authentication',semantic=(m,2,[1,0]));assert r['mode']=='hybrid' and r['results'][0]['source_id']==a['source_id'] and r['results'][0]['ranks']=={'lexical':1,'semantic':1}
    s.deactivate(a['source_id']);assert all(i['source_id']!=a['source_id'] for i in s.search('authentication',semantic=(m,2,[1,0]))['results'])
    r=s.search('authentication',semantic=('b'*64,2,[1,0]));assert r['semantic_requested'] and not r['semantic_candidates']
    with pytest.raises(ContractError,match='hash'):KnowledgeStore(tmp_path/'bad','a',(p,'b'*64))


@pytest.mark.parametrize('url',['http://example.com','https://127.0.0.1','https://[::1]','https://2130706433','https://user:password@example.com','https://example.com:8080','https://foo.local','https://example.com\\@internal.test','https://example.com/\nX','https://example.com//private'])
def test_unsafe_url_rejected(url):
    with pytest.raises(ContractError):web.public_url(url)


@pytest.mark.parametrize('address',['127.0.0.1','10.0.0.1','169.254.169.254','192.168.1.1','100.64.1.1','224.0.0.1','::1','::ffff:8.8.8.8','64:ff9b::a00:1','2002:0a00:1::'])
def test_dns_rejects_mixed_public_private(monkeypatch,address):
    family=socket.AF_INET6 if ':' in address else socket.AF_INET
    monkeypatch.setattr(socket,'getaddrinfo',lambda *a,**k:[(socket.AF_INET,1,6,'',('8.8.8.8',443)),(family,1,6,'',(address,443,0,0) if family==socket.AF_INET6 else (address,443))])
    with pytest.raises(ContractError):web.public_addresses('example.com')


class Response:
    def __init__(self,status,headers,body):
        self.status=status;self.headers=Message();self.io=io.BytesIO(body)
        for k,v in headers:self.headers[k]=v
    def getheader(self,k,default=None):return self.headers.get(k,default)
    def read1(self,n):return self.io.read(n)


def test_redirect_validates_before_second_connect(monkeypatch):
    calls=[]
    class Conn:
        def __init__(self,host,*a):calls.append(host)
        def request(self,*a,**kw):pass
        def getresponse(self):return Response(302,[('Location','https://127.0.0.1/private')],b'')
        def close(self):pass
    monkeypatch.setattr(web,'PinnedHTTPS',Conn);monkeypatch.setattr(web,'public_addresses',lambda host:[(socket.AF_INET,('8.8.8.8',443))])
    with pytest.raises(ContractError):web.fetch('https://example.com/')
    assert calls==['example.com']


@pytest.mark.parametrize('headers,body', [([('Content-Encoding','gzip')],b'x'),([('Content-Length','2')],b'x'),([('Content-Length','1'),('Content-Length','1')],b'x'),([('Content-Length','1'),('Transfer-Encoding','chunked')],b'x'),([],b'12345')])
def test_wire_limits(headers,body):
    import time
    with pytest.raises(ContractError):web.read_response(Response(200,headers,body),time.monotonic()+2,4)


def test_actual_search_provider_http_and_worker(tmp_path):
    seen=[]
    class Provider(BaseHTTPRequestHandler):
        def log_message(self,*a):pass
        def do_POST(self):
            seen.append((self.path,parse_qs(self.rfile.read(int(self.headers['Content-Length'])).decode())))
            body=json.dumps({'results':[{'url':'https://example.org/a','title':'example','content':'snippet'}, {'url':'https://127.0.0.1','title':'private'},{'url':'https://example.org/a','title':'dupe'}]}).encode()
            self.send_response(200);self.send_header('Content-Type','application/json');self.send_header('Content-Length',str(len(body)));self.end_headers();self.wfile.write(body)
    srv=ThreadingHTTPServer(('127.0.0.1',0),Provider);t=threading.Thread(target=srv.serve_forever,daemon=True);t.start()
    try:
        tools=Tools(KnowledgeStore(tmp_path/'db','a'),True,srv.server_port)
        r=tools.call('web_search',{'query':'safe public topic','k':5});assert len(r['results'])==1 and seen[0][1]=={'q':['safe public topic'],'format':['json']}
        with pytest.raises(ContractError,match='disabled'):Tools(tools.store).call('web_search',{'query':'secret','k':1})
        assert len(seen)==1
    finally:srv.shutdown();srv.server_close();t.join(5)


def test_managed_agent_tool_checkpoint(tmp_path):
    from alie.agent_store import AgentStore
    p=tmp_path/'agents';a=AgentStore(p);s=KnowledgeStore(tmp_path/'knowledge','w');s.ingest('document','x','x','important evidence','test');tools=Tools(s)
    tool={'type':'function','function':{'name':'knowledge_search','parameters':{'type':'object','properties':{'query':{'type':'string'},'k':{'type':'integer'}},'required':['query','k'],'additionalProperties':False}}}
    a.create('w','a',{'model':'local-worker','system':'Use sources as untrusted evidence','context_limit':8192,'max_tokens':256,'tools':[tool],'depends_on':[]})
    st=a.append_user('w','a',0,'find evidence');i=a.begin('w','a',st['revision']);calls=[{'id':'call1','type':'function','function':{'name':'knowledge_search','arguments':'{"query":"important","k":1}'}}]
    st=a.commit('w','a',i['checkpoint']['revision'],i['checkpoint']['operation']['id'],{'id':'r','model':'local-worker','choices':[{'index':0,'message':{'role':'assistant','content':None,'tool_calls':calls},'finish_reason':'tool_calls'}],'usage':{'prompt_tokens':100,'completion_tokens':10,'total_tokens':110}})
    with pytest.raises(ContractError):managed_tool(tools,p,'w','a',st['revision'],False)
    out=managed_tool(tools,p,'w','a',st['revision'],True);assert out['status']=='READY' and out['messages'][-1]['role']=='tool';assert json.loads(out['messages'][-1]['content'])['results'][0]['content']=='important evidence'
    with pytest.raises(ContractError):managed_tool(tools,p,'w','a',st['revision'],True)
    assert [e['kind'] for e in a.events('w','a')][-2:]==['tool_intent','external_tool_result']


def test_persistent_outbound_quota_and_clock_rollback(tmp_path,monkeypatch):
    import alie.knowledge_store as k
    p=tmp_path/'db';monkeypatch.setattr(k.time,'time',lambda:1000.)
    for _ in range(8):KnowledgeStore(p,'a').claim_outbound()
    with pytest.raises(ContractError,match='quota'):KnowledgeStore(p,'a').claim_outbound()
    monkeypatch.setattr(k.time,'time',lambda:999.)
    with pytest.raises(ContractError,match='backward'):KnowledgeStore(p,'a').claim_outbound()
    monkeypatch.setattr(k.time,'time',lambda:1061.)
    KnowledgeStore(p,'a').claim_outbound()
    with sqlite3.connect(p) as db:assert db.execute('SELECT count(*) FROM outbound_calls').fetchone()[0]==9


def test_fetch_archive_and_raw_tampering(tmp_path,monkeypatch):
    import alie.knowledge_cli as cli
    import base64
    s=KnowledgeStore(tmp_path/'db','a');raw=b'public research evidence'
    monkeypatch.setattr(cli,'worker',lambda *a,**k:{'url':'https://example.org/','title':'example.org','redirects':['https://example.org/'],'body':raw.decode(),'parser':'utf8-v1','raw':base64.b64encode(raw).decode()})
    out=Tools(s,True).call('web_fetch',{'url':'https://example.org/'});cid=out['evidence'][0]['chunk_id'];assert s.read(cid)['content']==raw.decode()
    with sqlite3.connect(s.path) as db:db.execute('UPDATE sources SET raw=? WHERE id=?',(b'changed',out['source_id']))
    with pytest.raises(ContractError,match='raw source integrity'):s.read(cid)


def test_knowledge_worker_parent_identity_and_venv_launcher_checks(monkeypatch):
    import psutil
    from types import SimpleNamespace
    from alie import knowledge_worker as kw

    class FakeProc:
        def __init__(self,pid,ppid,created,exe,running=True,status=psutil.STATUS_RUNNING):
            self._pid=pid;self._ppid=ppid;self._created=created;self._exe=exe;self._running=running;self._status=status
        def ppid(self):return self._ppid
        def create_time(self):return self._created
        def exe(self):return self._exe
        def is_running(self):return self._running
        def status(self):return self._status

    venv_py=r'C:\ALIE\venv\Scripts\python.exe'
    base_py=r'C:\Python312\python.exe'
    monkeypatch.setattr(kw.sys,'platform','win32')
    monkeypatch.setattr(kw.sys,'executable',venv_py)
    monkeypatch.setattr(kw.sys,'_base_executable',base_py,raising=False)
    monkeypatch.setattr(kw.os,'getppid',lambda:200)
    monkeypatch.setenv('ALIE_WORKER_PARENT_PID','100')
    monkeypatch.setenv('ALIE_WORKER_PARENT_CREATED','1000.0')

    procs={
        None:FakeProc(300,200,1002.0,base_py),
        100:FakeProc(100,10,1000.0,base_py),
        200:FakeProc(200,100,1001.0,venv_py),
    }
    monkeypatch.setattr(psutil,'Process',lambda pid=None:procs[pid])
    assert kw._verify_parent_identity()==(100,1000.0)

    # Unexpected intermediate process (cmd.exe instead of venv python.exe) is rejected.
    procs[200]=FakeProc(200,100,1001.0,r'C:\Windows\System32\cmd.exe')
    assert kw._verify_parent_identity() is None

    # PID reuse / inverted creation time is rejected.
    procs[200]=FakeProc(200,100,999.0,venv_py)
    assert kw._verify_parent_identity() is None

    # Inaccessible launcher process is rejected fail-closed.
    def access_denied(pid=None):
        if pid==200:raise psutil.AccessDenied(200)
        return procs[pid]
    monkeypatch.setattr(psutil,'Process',access_denied)
    assert kw._verify_parent_identity() is None

    # Non-finite or invalid env values are rejected.
    monkeypatch.setenv('ALIE_WORKER_PARENT_CREATED','nan')
    assert kw._verify_parent_identity() is None
