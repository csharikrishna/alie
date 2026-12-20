
"""Five-phase increment: failure witnesses and bounded deterministic refinements."""
import sqlite3
from types import SimpleNamespace
import pytest
from alie.common import ContractError
from alie.ledger import Ledger
from alie.agent_store import AgentStore
from alie.knowledge_store import KnowledgeStore
from alie.knowledge_cli import read_json_bounded
from alie.model_fetch import fetch_model
from alie.memory_recall import recall
from alie.research_plan import research
from test_agent_memory import config, turn
from test_v014_maturity import compact

def test_ledger_missing_control_is_not_reinitialized(tmp_path):
    path=tmp_path/'ledger.db'
    Ledger(path)
    with sqlite3.connect(path) as db: db.execute('DELETE FROM control')
    with pytest.raises(ContractError): Ledger(path)
    with sqlite3.connect(path) as db: assert db.execute('SELECT count(*) FROM control').fetchone()==(0,)

def test_ledger_missing_table_is_not_recreated(tmp_path):
    path=tmp_path/'ledger.db'
    Ledger(path)
    with sqlite3.connect(path) as db: db.execute('DROP TABLE request_operations')
    with pytest.raises(ContractError): Ledger(path)

def test_existing_empty_agent_db_is_not_recreated(tmp_path):
    path=tmp_path/'agents.db'; path.touch()
    with pytest.raises(ContractError): AgentStore(path)

def test_existing_empty_knowledge_db_is_not_recreated(tmp_path):
    path=tmp_path/'knowledge.db'; path.touch()
    with pytest.raises(ContractError): KnowledgeStore(path,'w')

def test_missing_knowledge_identity_is_not_rebound(tmp_path):
    path=tmp_path/'knowledge.db'; KnowledgeStore(path,'w')
    with sqlite3.connect(path) as db: db.execute('DELETE FROM knowledge_identity')
    with pytest.raises(ContractError): KnowledgeStore(path,'other')

def test_bounded_json_rejects_linked_ancestor(tmp_path):
    real=tmp_path/'real';real.mkdir();(real/'x.json').write_text('{}')
    alias=tmp_path/'alias'
    try: alias.symlink_to(real,target_is_directory=True)
    except OSError: pytest.skip('symlink unavailable')
    with pytest.raises(ContractError): read_json_bounded(alias/'x.json')

def test_model_fetch_rejects_alias_before_network(tmp_path):
    real=tmp_path/'real';real.mkdir();alias=tmp_path/'alias'
    try: alias.symlink_to(real,target_is_directory=True)
    except OSError: pytest.skip('symlink unavailable')
    def forbidden(**kwargs): pytest.fail('network adapter called before path validation')
    with pytest.raises(ContractError): fetch_model('worker',alias,False,api=(forbidden,forbidden,forbidden))

def test_research_deduplicates_normalized_discovery():
    calls=[]
    def call(name,args):
        if name=='knowledge_search':return {'results':[]}
        if name=='web_search':return {'results':[{'url':'https://EXAMPLE.org/a#one'},{'url':'https://example.org/a#two'},{'url':'https://example.org/b'}]}
        calls.append(args['url'])
        return {'url':args['url'],'source_id':args['url'],'evidence':[]}
    result=research(SimpleNamespace(web=True,call=call), 'public question',True,2,0)
    assert calls==['https://example.org/a','https://example.org/b']
    assert len(result['sources_discovered'])==2

def test_research_drops_credential_metadata():
    token='ghp_'+'z'*36
    def call(name,args):
        if name=='knowledge_search':return {'results':[]}
        if name=='web_search':return {'results':[{'url':'https://example.org/a','title':token}]}
        return {'url':args['url'],'source_id':'a','evidence':[]}
    result=research(SimpleNamespace(web=True,call=call),'public question',True,1,0)
    assert token not in str(result)

def test_memory_exact_identifier_beats_scattered_terms(tmp_path):
    s=AgentStore(tmp_path/'agents');s.create('w','a',config())
    state=turn(s,content='connect_db '+('x '*600),answer='result '+('y '*600))
    state=turn(s,content='connect unrelated db '+('x '*600),answer='result '+('y '*600))
    state=turn(s,content='other '+('x '*600),answer='result '+('y '*600))
    compact(s,state)
    result=recall(s,'w','a','connect_db',1)['results'][0]
    assert result['message']['content'].startswith('connect_db')


def test_live_freshness_reads_same_source_once(tmp_path,monkeypatch):
    from alie.knowledge_freshness import verify_results
    from pathlib import Path
    import hashlib
    path=tmp_path/'source.py'; path.write_text('def target(): pass\n')
    h=hashlib.sha256(path.read_bytes()).hexdigest()
    rows=[{'active':True,'locator':'repo/code/source.py','raw_hash':h} for _ in range(3)]
    original=Path.open; reads=[]
    def tracked(self,*args,**kwargs):
        if self==path:reads.append(self)
        return original(self,*args,**kwargs)
    monkeypatch.setattr(Path,'open',tracked)
    verify_results(rows,tmp_path,'code')
    assert len(reads)==1
    assert all(row['freshness']=='working_tree_hash_verified_at_read' for row in rows)
    rows[1]['raw_hash']='0'*64
    with pytest.raises(ContractError):verify_results(rows,tmp_path,'code')

def test_doctor_reports_hardware_probe_failure(tmp_path,monkeypatch):
    from alie import operations
    def fail(path):raise OSError('private path that must not appear')
    monkeypatch.setattr(operations,'snapshot',fail)
    result=operations.doctor(tmp_path)
    assert not result['installation_checks_passed'] and not result['production_approved']
    assert any(c['check']=='target_hardware' and c['status']=='blocked' for c in result['checks'])
    assert 'private path' not in str(result)

def test_direct_provider_rejects_credential_snippet(monkeypatch):
    from alie import knowledge_web as web
    from alie.common import canonical
    from test_knowledge import Response
    token='ghp_'+'a'*36
    payload=canonical({'results':[{'url':'https://example.org/bad','content':token},{'url':'https://example.org/good','title':'public info'}]})
    class Conn:
        def __init__(self,*args,**kwargs):pass
        def request(self,*args,**kwargs):pass
        def getresponse(self):return Response(200,[('Content-Type','application/json')],payload)
        def close(self):pass
    monkeypatch.setattr(web.http.client,'HTTPConnection',Conn)
    assert [r['url'] for r in web.search('public topic')['results']]==['https://example.org/good']


def test_worker_only_complex_workflow_has_explicit_model_contract(tmp_path):
    from alie.m4_workflow import workflow,next_action,render_agents
    from test_m4 import row
    assert all(x['alias']=='local-worker' for x in workflow('complex-worker')['steps'])
    history=[]
    for phase in ('discover','plan','implement','test','audit'):
        result=next_action('complex-worker',history,False)
        assert result['phase']==phase and result['alias']=='local-worker'
        history.append(dict(row(phase,history[-1] if history else None),alias='local-worker'))
    assert next_action('complex-worker',history,False)['action']=='review_completion'
    with pytest.raises(ContractError):next_action('complex',history,True)
    tools={x:x for x in ('Read','Grep','Glob','Edit','Write')}
    result=render_agents(tmp_path/'export',{'local-worker':'provider/local-worker'},tools)
    assert (tmp_path/'export'/'workflow-complex-worker.json').is_file()
    assert all('local-architect' not in f.read_text() for f in (tmp_path/'export'/'agents').glob('*.md'))

def test_retrieval_evaluation_separates_abstention_from_positive_ranking(tmp_path):
    from alie.knowledge_eval import evaluate
    from alie.knowledge_cli import Tools
    s=KnowledgeStore(tmp_path/'k','w')
    s.ingest('code','a.py','a','def target(): return 1','test')
    cases=[{'id':'positive','query':'target','relevant_locators':['a.py']},
           {'id':'negative','query':'xylophone','relevant_locators':[]},
           {'id':'false-positive','query':'target','relevant_locators':[]}]
    result=evaluate(Tools(s),cases,['knowledge_search'],1)['modes']['knowledge_search']
    assert result['recall_at_k']==1 and result['ndcg_at_k']==1
    assert result['negative_case_count']==2 and result['abstention_accuracy']==.5
    assert result['cases'][1]['recall'] is None

def test_retrieval_evaluation_supports_200_cases(tmp_path):
    from alie.knowledge_eval import evaluate
    class Tools:
        store=SimpleNamespace(workspace='w')
        def call(self,name,args):return {'results':[]}
    cases=[{'id':str(i),'query':'missing','relevant_locators':[]} for i in range(200)]
    result=evaluate(Tools(),cases,['knowledge_search'],1)['modes']['knowledge_search']
    assert result['negative_case_count']==200 and result['recall_at_k'] is None
