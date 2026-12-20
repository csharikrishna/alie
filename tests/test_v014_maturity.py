"""Failure witnesses and supported-path tests, no physical qualification claims."""
import base64
import json
import sqlite3
import socket
from pathlib import Path
import pytest
from alie.common import ContractError, atomic_write, canonical, sha256_file
from alie.knowledge_store import KnowledgeStore
from alie.knowledge_cli import Tools
from alie.knowledge_repository import sync_repository
from alie.agent_store import AgentStore
from alie.agent_cli import dispatch
from alie.state_backup import snapshot_state
from alie import knowledge_web as web
from test_agent_memory import config, turn
from test_knowledge import Response


def test_atomic_writer_rejects_link_ancestor(tmp_path):
    real=tmp_path/'real';real.mkdir();link=tmp_path/'link'
    try:link.symlink_to(real,target_is_directory=True)
    except OSError:pytest.skip('symlink creation unavailable')
    with pytest.raises(ContractError):atomic_write(link/'config.json',b'payload')
    assert not (real/'config.json').exists()


def test_direct_ingestion_cannot_bypass_secret_checks(tmp_path):
    s=KnowledgeStore(tmp_path/'k.db','w')
    with pytest.raises(ContractError,match='credential'):s.ingest('code','a.py','a','key="ghp_'+'a'*36+'"','test')
    assert not s.search('key')['results']


def test_missing_table_is_not_silently_recreated(tmp_path):
    p=tmp_path/'k.db';s=KnowledgeStore(p,'w');s.ingest('document','foo','foo','target phrase','test')
    with sqlite3.connect(p) as db:db.execute('DROP TABLE chunks')
    with pytest.raises(ContractError,match='incomplete'):KnowledgeStore(p,'w')
    with sqlite3.connect(p) as db:assert db.execute("SELECT count(*) FROM sqlite_master WHERE name='chunks'").fetchone()[0]==0


def test_redirect_credential_rejected_before_dns(monkeypatch):
    hosts=[]
    class Conn:
        def __init__(self,*args):pass
        def request(self,*args,**kwargs):pass
        def getresponse(self):return Response(302,[('Location','https://other.example.org/?key=ghp_'+'a'*36)],b'')
        def close(self):pass
    monkeypatch.setattr(web,'PinnedHTTPS',Conn)
    def dns(host):
        hosts.append(host);return [(socket.AF_INET,('8.8.8.8',443))]
    monkeypatch.setattr(web,'public_addresses',dns)
    with pytest.raises(ContractError,match='credential'):web.fetch('https://example.org/')
    assert hosts==['example.org']


def test_backup_wal_and_agent_uncertain_state(tmp_path):
    p=tmp_path/'agent';s=AgentStore(p);s.create('w','a',config());s.append_user('w','a',0,'do not replay')
    with sqlite3.connect(p) as db:
        db.execute('PRAGMA journal_mode=WAL');s.begin('w','a',1)
        report=snapshot_state(p,tmp_path/'backup','agent')
        assert report['sha256']==sha256_file(tmp_path/'backup')
    restored=AgentStore(tmp_path/'backup');assert restored.get('w','a')['status']=='IN_FLIGHT'
    with pytest.raises(ContractError):restored.begin('w','a',2)
    with pytest.raises(ContractError):snapshot_state(p,tmp_path/'backup','agent')
    with pytest.raises(ContractError):snapshot_state(p,tmp_path/'wrong','knowledge')
    assert not (tmp_path/'wrong').exists()


def test_knowledge_backup_restore_and_corruption(tmp_path):
    p=tmp_path/'k';s=KnowledgeStore(p,'w');s.ingest('document','one','one','source evidence','test')
    r=snapshot_state(p,tmp_path/'backup','knowledge');assert r['status']=='verified_snapshot'
    t=KnowledgeStore(tmp_path/'backup','w');assert t.search('evidence')['results'][0]['content']=='source evidence'
    with sqlite3.connect(p) as db:db.execute('DROP TABLE chunks')
    with pytest.raises(ContractError):snapshot_state(p,tmp_path/'bad','knowledge')
    assert not (tmp_path/'bad').exists()


def compact(s,state):
    p=s.compact_plan('w','a',state['revision'],1)
    summary={'facts':[{'text':'Reviewed prior work','sources':list(p['source'])}],'decisions':[],'open_tasks':[],'risks':[],'omitted':[]}
    return s.compact_apply('w','a',state['revision'],1,p['source_hash'],summary)


def test_memory_repeated_compression_reviewed_promotion_and_isolation(tmp_path):
    s=AgentStore(tmp_path/'agents');s.create('w','a',config());s.create('w','b',config())
    s.govern_constraints('w','a',0,['Do not delete user data.','Use port 8090.'])
    for i in range(3):state=turn(s,content=('zebratoken' if i==0 else 'routine')+' '+('x '*600),answer='result '+'y '*600)
    state=compact(s,state)
    r=dispatch(s,{'action':'recall','workflow':'w','agent':'a','query':'zebratoken','k':2},8090)
    assert len(r['results'])==1 and r['results'][0]['message']['role']=='user'
    ref=r['results'][0]['id']
    with pytest.raises(ContractError):s.select_memory('w','b',0,[ref])
    state=s.promote_memory('w','a',state['revision'],'procedural','zebratoken reviewed technique',[ref],5,[])
    mid=state['reviewed_memories'][0]['id']
    with pytest.raises(ContractError,match='duplicate'):s.promote_memory('w','a',state['revision'],'procedural','zebratoken reviewed technique',[ref],5,[])
    state=s.select_memory('w','a',state['revision'],[mid,ref])
    with pytest.raises(ContractError,match='clear selected'):s.promote_memory('w','a',state['revision'],'procedural','replacement',[ref],5,[mid])
    # Another full compaction cycle must preserve constraints and selection.
    for _ in range(2):state=turn(s,content='another query '+'x '*600,answer='another reply '+'y '*600)
    state=compact(s,state);state=s.append_user('w','a',state['revision'],'continue')
    intent=s.begin('w','a',state['revision']);assert 'Do not delete user data.' in intent['body']['messages'][0]['content']
    assert 'zebratoken reviewed technique' in intent['body']['messages'][1]['content']
    assert 'zebratoken' in intent['body']['messages'][1]['content']
    restarted=AgentStore(s.path);assert restarted.get('w','a')['status']=='IN_FLIGHT'
    assert not dispatch(s,{'action':'recall','workflow':'w','agent':'b','query':'zebratoken','k':2},8090)['results']


def test_adaptive_retrieval_exact_symbol_and_budget(tmp_path):
    s=KnowledgeStore(tmp_path/'k','w');s.ingest('code','a.py','a','def connect_db():\n    return 42\n\ndef configure():\n    return 43\n','test')
    t=Tools(s);r=t.call('adaptive_search',{'query':'connect_db','k':3,'budget':4096,'semantic':False})
    assert r['results'][0]['symbol']['name']=='connect_db' and r['results'][0]['retrieval_route']=='symbol'
    assert r['evidence_bytes']==sum(len(canonical(x)) for x in r['results'])<=4096
    assert not r['abstain'];assert t.call('adaptive_search',{'query':'xyzunknown','k':3,'budget':4096,'semantic':False})['abstain']
    with pytest.raises(ContractError):t.call('adaptive_search',{'query':'connect_db','k':1,'budget':4096,'semantic':True})


def test_live_repo_freshness_blocks_old_results_but_preserves_citation(tmp_path):
    import subprocess
    root=tmp_path/'repo';root.mkdir();subprocess.run(['git','init','-q',str(root)],check=True)
    (root/'a.py').write_text('def connect_db():\n    return "original"\n');subprocess.run(['git','-C',str(root),'add','a.py'],check=True)
    s=KnowledgeStore(tmp_path/'k','w');sync_repository(s,root,'demo');t=Tools(s,live_root=root,live_alias='demo')
    r=t.call('code_search',{'query':'original','k':1})['results'][0];assert r['freshness']=='working_tree_hash_verified_at_read'
    (root/'a.py').write_text('def connect_db():\n    return "changed"\n')
    with pytest.raises(ContractError,match='stale'):t.call('code_search',{'query':'original','k':1})
    assert t.call('source_read',{'chunk_id':r['chunk_id']})['content']==r['content']
    sync_repository(s,root,'demo');assert not t.call('code_search',{'query':'original','k':1})['results']
    assert t.call('code_search',{'query':'changed','k':1})['results']


def test_research_local_only_approval_cache_and_provider_failure(tmp_path,monkeypatch):
    import alie.knowledge_cli as cli
    s=KnowledgeStore(tmp_path/'k','w');s.ingest('document','internal','internal','zebratoken private design details','test')
    calls=[]
    def worker(cmd,timeout):
        calls.append(cmd)
        if cmd['op']=='search':return {'results':[{'url':'https://example.org/','title':'public','snippet':'example'}]}
        if cmd['op']=='fetch':return {'url':cmd['url'],'title':'example.org','body':'zebratoken public evidence','parser':'utf8-v1','raw':base64.b64encode(b'zebratoken public evidence').decode(),'redirects':[cmd['url']]}
    monkeypatch.setattr(cli,'worker',worker)
    args={'query':'zebratoken','external':False,'pages':1,'max_age':3600}
    assert Tools(s).call('web_research',args)['completion_reason']=='local_only' and not calls
    with pytest.raises(ContractError):Tools(s).call('web_research',{**args,'external':True})
    t=Tools(s,web=True);r=t.call('web_research',{**args,'external':True});assert r['sources_retrieved'][0]['origin']=='acquired'
    assert 'private design details' not in str(calls) and [x['op'] for x in calls]==['search','fetch']
    r=t.call('web_research',{**args,'external':True});assert r['sources_retrieved'][0]['origin']=='cache';assert 'cache_age_seconds' in r['sources_retrieved'][0]
    assert [x['op'] for x in calls]==['search','fetch','search']
    monkeypatch.setattr(cli,'worker',lambda *a: (_ for _ in ()).throw(ContractError('provider down')))
    assert t.call('web_research',{**args,'external':True})['completion_reason']=='provider_failed'


def test_related_code_returns_syntax_witness_not_text_only(tmp_path):
    s=KnowledgeStore(tmp_path/'k','w');s.ingest('code','lib.py','lib','def connect_db():\n    return 1\n','test')
    s.ingest('code','main.py','main','from lib import connect_db\n\ndef run():\n    return connect_db()\n','test')
    s.ingest('code','noise.py','noise','description = "connect_db"\n','test')
    t=Tools(s);r=t.call('related_code',{'name':'connect_db','k':6})
    assert any(x['locator']=='main.py' and x['relationship']['kind']=='syntactic_call' for x in r['results'])
    assert not any(x['locator']=='noise.py' for x in r['results'])
    assert all(x['relationship']['resolution']=='syntax_only' for x in r['results'])


def test_embedding_reuses_exact_chunks_only_in_same_lineage(tmp_path,monkeypatch):
    import alie.knowledge_cli as cli
    from alie.knowledge_embed import embedding_identity
    import os
    ext=os.environ.get('ALIE_TEST_VEC_EXTENSION')
    if not ext:pytest.skip('native sqlite-vec fixture not supplied')
    extension=(Path(ext).absolute(),sha256_file(Path(ext)))
    s=KnowledgeStore(tmp_path/'k','w',extension)
    spec={'root':'unused fixture','files':{'model.onnx':'a'*64},'package_version':'fixture','model':'BAAI/bge-small-en-v1.5'}
    model=embedding_identity(spec);calls=[]
    def worker(cmd,timeout):
        calls.append(cmd['items']);return {'model':model,'dim':2,'vectors':[[1.0,0.0] for _ in cmd['items']]}
    monkeypatch.setattr(cli,'worker',worker);t=Tools(s,embedding=spec)
    a=s.ingest('code','a.py','a','def unchanged():\n    return 1\n\ndef changed():\n    return 2\n','test')['source_id'];one=t.index(a)
    b=s.ingest('code','a.py','a','def unchanged():\n    return 1\n\ndef changed():\n    return 3\n','test')['source_id'];two=t.index(b)
    assert one['computed_chunks']==one['embedded_chunks'] and two['reused_chunks']>=1 and two['computed_chunks']>=1
    assert all('unchanged' not in x for x in calls[-1])
    before=len(calls);three=t.index(b);assert three['computed_chunks']==0 and len(calls)==before
    assert s.search('changed',semantic=(model,2,[1,0]))['results']


def test_backup_rejects_hash_corrupted_knowledge(tmp_path):
    p=tmp_path/'k';s=KnowledgeStore(p,'w');s.ingest('document','a','a','source evidence','test',b'source evidence')
    with sqlite3.connect(p) as db:db.execute('UPDATE sources SET raw=?',(b'tampered',))
    with pytest.raises(ContractError,match='source integrity'):snapshot_state(p,tmp_path/'bad','knowledge')
    assert not (tmp_path/'bad').exists()
