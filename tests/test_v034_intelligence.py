"""Phase 4: deterministic efficiency, original provenance and explicit policy gates."""
from contextlib import contextmanager
import os
from pathlib import Path
import sqlite3
import pytest
from alie.common import ContractError, canonical, digest, sha256_file
from alie import memory_recall as mr, knowledge_cli as kc, research_plan as rp
from alie.knowledge_store import KnowledgeStore
from alie.knowledge_embed import embedding_identity
from alie.agent_store import AgentStore, summary_check
from alie.agent_cli import dispatch
from alie.agent_client import advance
from test_agent_memory import config, turn


class ArchiveFixture:
    def __init__(self, archives, reviewed=()):
        self.archives=archives;self.reviewed=reviewed
    @contextmanager
    def read(self):yield None
    def _load(self,db,w,a):return {'revision':9,'reviewed_memories':list(self.reviewed)}
    def _archives(self,db,w,a):yield from self.archives


def test_recall_hashes_only_winners(monkeypatch):
    messages=[{'role':'user','content':'irrelevant history '+str(i)} for i in range(300)]
    messages += [{'role':'assistant','content':'needle '+str(i)} for i in range(10)]
    fixture=ArchiveFixture([{'revision':4,'archive':{'messages':messages}}]);calls=[]
    monkeypatch.setattr(mr,'digest',lambda x:(calls.append(x),digest(x))[1])
    result=mr.recall(fixture,'w','a','needle',3)
    assert len(calls)==3 and [x['message_index'] for x in result['results']]==[309,308,307]
    assert all(x['id']==digest(['w','a',4,x['message_index'],x['message']]) for x in result['results'])


@pytest.mark.parametrize('query,expected',[('target_symbol',[3,1]),('straße',[5]),('needle',[4,2])])
def test_recall_exact_unicode_and_tool_payload(query,expected):
    messages=[{'role':'user','content':'target_symbol_extra'}, {'role':'user','content':'target_symbol'},
              {'role':'assistant','content':'needle'}, {'role':'assistant','content':None,'tool_calls':[{'function':{'name':'target_symbol','arguments':'{}'}}]},
              {'role':'user','content':'needle repeated needle'}, {'role':'user','content':'STRASSE'},
              {'role':'user','content':'needle '+'x'*9000}]
    result=mr.recall(ArchiveFixture([{'revision':3,'archive':{'messages':messages}}]),'w','a',query,8)
    assert [x['message_index'] for x in result['results']]==expected
    assert len(canonical([x for x in result['results'] if x['id'] in result['selectable_ids']]))<=8192


def test_recall_validates_trailing_archive_even_when_topk_full():
    class Broken(ArchiveFixture):
        def _archives(self,*a):
            yield from super()._archives(*a)
            raise ContractError('archive digest mismatch')
    with pytest.raises(ContractError,match='digest'):
        mr.recall(Broken([{'revision':1,'archive':{'messages':[{'role':'user','content':'needle'}]}}]),'w','a','needle',1)


def ext():
    if not os.environ.get('ALIE_TEST_VEC_EXTENSION'):pytest.skip('native sqlite-vec fixture not supplied')
    p=Path(os.environ['ALIE_TEST_VEC_EXTENSION']).absolute()
    return p,sha256_file(p)


def spec():return {'root':'unused fixture','files':{'model.onnx':'a'*64},'package_version':'fixture','model':'BAAI/bge-small-en-v1.5'}


def semantic_tools(tmp_path,monkeypatch):
    store=KnowledgeStore(tmp_path/'knowledge.db','w',ext());s=spec();calls=[]
    def worker(cmd,timeout):
        calls.append(cmd);return {'model':embedding_identity(s),'dim':2,'vectors':[[1.,0.] for _ in cmd['items']]}
    monkeypatch.setattr(kc,'worker',worker)
    return kc.Tools(store,embedding=s),calls


def test_embedding_dedup_in_real_sqlite_source(tmp_path,monkeypatch):
    t,calls=semantic_tools(tmp_path,monkeypatch)
    sid=t.store.ingest('document','repeat','Repeat','a'*4000,'test')['source_id'];rows=t.store.active_chunks(sid)
    assert len(rows)>len(set(v for _,v in rows))
    result=t.index(sid)
    assert result['computed_chunks']==len(set(v for _,v in rows))
    assert result['computed_chunks']+result['reused_chunks']==len(rows)
    assert len(calls)==1 and len(calls[0]['items'])==result['computed_chunks']
    assert t.index(sid)['computed_chunks']==0 and len(calls)==1
    with sqlite3.connect(t.store.path) as db:assert db.execute('SELECT count(*) FROM embeddings').fetchone()[0]==len(rows)


def test_embedding_invalid_unique_worker_result_rolls_back(tmp_path,monkeypatch):
    t,_=semantic_tools(tmp_path,monkeypatch);sid=t.store.ingest('document','repeat','Repeat','a'*4000,'test')['source_id']
    monkeypatch.setattr(kc,'worker',lambda cmd,timeout:{'model':embedding_identity(spec()),'dim':2,'vectors':[[0.,0.] for _ in cmd['items']]})
    with pytest.raises(ContractError):t.index(sid)
    with sqlite3.connect(t.store.path) as db:assert db.execute('SELECT count(*) FROM embeddings').fetchone()[0]==0


def test_lexical_first_skips_embedding_only_for_full_coverage(tmp_path,monkeypatch):
    t,calls=semantic_tools(tmp_path,monkeypatch)
    for i in range(2):
        sid=t.store.ingest('document',f'd{i}',f'Doc {i}',f'cache invalidation policy {i}','test')['source_id'];t.index(sid)
    calls.clear();args={'query':'cache invalidation','k':2,'budget':12000,'semantic':True}
    full=t.call('adaptive_search',{**args,'lexical_first':True})
    assert len(full['results'])==2 and not full['semantic_executed'] and not calls
    old=t.call('adaptive_search',args);assert old['semantic_executed'] and len(calls)==1
    fallback=t.call('adaptive_search',{**args,'query':'cache missingword','lexical_first':True})
    assert fallback['semantic_executed'] and len(calls)==2
    assert {r['chunk_id'] for r in full['results']}=={r['chunk_id'] for r in old['results']}


def test_lexical_first_checks_budget_and_authorization(tmp_path,monkeypatch):
    t,calls=semantic_tools(tmp_path,monkeypatch)
    for i in range(2):
        sid=t.store.ingest('document',f'd{i}',f'Doc {i}',f'cache invalidation {i} '+'x'*850,'test')['source_id'];t.index(sid)
    calls.clear();args={'query':'cache invalidation','k':2,'budget':1024,'semantic':True,'lexical_first':True}
    assert t.call('adaptive_search',args)['semantic_executed'] and len(calls)==1
    with pytest.raises(ContractError,match='authorization'):t.call('adaptive_search',{**args,'semantic':False})
    with pytest.raises(ContractError):t.call('adaptive_search',{**args,'lexical_first':1})


def test_research_budget_counts_whole_records_without_reencoding_report(monkeypatch):
    class Tools:
        web=False
        def call(self,name,args):
            assert name=='knowledge_search'
            return {'results':[{'content':'é'*4000},{'content':'x'*7000},{'content':'y'*10000}]}
    encoded=[]
    def observed(value):
        if isinstance(value,dict) and 'research_id' in value:encoded.append(1)
        return canonical(value)
    monkeypatch.setattr(rp,'canonical',observed)
    result=rp.research(Tools(),'policy',False,1,0)
    assert result['completion_reason']=='result_budget' and len(result['local_evidence'])==2
    assert len(canonical(result))<=24000 and len(encoded)==1


def test_advance_reads_each_checkpoint_once(tmp_path,monkeypatch):
    s=AgentStore(tmp_path/'agent.db');s.create('w','a',config());s.create('w','b',config())
    calls=[];original=s._load
    def load(db,w,a):calls.append(a);return original(db,w,a)
    monkeypatch.setattr(s,'_load',load)
    result=advance(s,'w','a',0,8090,'k'*40,lambda *a:pytest.fail('no model call'))
    assert result['action']=='await_input' and calls==['a','b']


def test_advance_still_rejects_unrelated_checkpoint_corruption(tmp_path):
    s=AgentStore(tmp_path/'agent.db');s.create('w','a',config());s.create('w','b',config())
    with sqlite3.connect(s.path) as db:db.execute("UPDATE agent_events SET state_hash=? WHERE agent='b'",('f'*64,))
    with pytest.raises(ContractError,match='digest'):advance(s,'w','a',0,8090,'k'*40)


def history(tmp_path):
    s=AgentStore(tmp_path/'agent.db');s.create('w','a',config());s.govern_constraints('w','a',0,['Never change schema without approval'])
    turn(s,content='Keep exact path src/config.py. '+'x'*4000,answer='Historical response '+'y'*4000)
    state=turn(s,content='next turn',answer='next response')
    plan=s.compact_plan('w','a',state['revision'],1)
    ref=next(k for k,v in plan['source'].items() if 'src/config.py' in str(v))
    return s,state,plan,ref


def test_extractive_compaction_is_zero_model_read_only_and_reviewed(tmp_path):
    s,state,plan,ref=history(tmp_path)
    cmd={'action':'compact-extractive','workflow':'w','agent':'a','revision':state['revision'],'keep':1,'selections':[{'source':ref,'literal':'src/config.py'}]}
    r=dispatch(s,cmd,8090)
    assert not r['approved'] and r['model_calls']==0 and not r['native_tokens_measured']
    assert r['replacement_bytes']<r['archived_bytes'] and s.get('w','a')==state
    summary_check(r['summary'],plan['source'])
    next_state=s.compact_apply('w','a',state['revision'],1,r['source_hash'],r['summary'])
    assert next_state['constraints']==state['constraints']
    assert 'src/config.py' in str(s.export('w','a')['archives'])
    with pytest.raises(ContractError):dispatch(s,cmd,8090)


def test_extractive_rejects_invented_excerpt(tmp_path):
    s,state,plan,ref=history(tmp_path)
    with pytest.raises(ContractError,match='not present'):
        dispatch(s,{'action':'compact-extractive','workflow':'w','agent':'a','revision':state['revision'],'keep':1,'selections':[{'source':ref,'literal':'invented claim'}]},8090)


def test_context_preview_matches_actual_request_and_preserves_state(tmp_path):
    s,state,plan,ref=history(tmp_path)
    proposal=dispatch(s,{'action':'compact-extractive','workflow':'w','agent':'a','revision':state['revision'],'keep':1,'selections':[{'source':ref,'literal':'src/config.py'}]},8090)
    state=s.compact_apply('w','a',state['revision'],1,proposal['source_hash'],proposal['summary'])
    state=s.append_user('w','a',state['revision'],'new question')
    ids=mr.recall(s,'w','a','src config',2)['selectable_ids'];assert ids
    preview=dispatch(s,{'action':'context-preview','workflow':'w','agent':'a','revision':state['revision'],'ids':ids},8090)
    assert preview['native_input_tokens'] is None and preview['model_calls']==0 and not preview['applied']
    assert preview['byte_delta']>0 and s.get('w','a')==state
    selected=s.select_memory('w','a',state['revision'],ids);intent=s.begin('w','a',selected['revision'])
    assert preview['proposed']['request_hash']==digest(intent['body']) and preview['proposed']['body_bytes']==len(canonical(intent['body']))
    assert 'Never change schema without approval' in intent['body']['messages'][0]['content']


def test_lexical_first_evaluation_reports_semantic_call_count(tmp_path,monkeypatch):
    from alie.knowledge_eval import evaluate
    t,calls=semantic_tools(tmp_path,monkeypatch)
    sid=t.store.ingest('document','d','Doc','cache invalidation policy','test')['source_id'];t.index(sid)
    calls.clear();cases=[{'id':'exact','query':'cache invalidation','relevant_locators':['d']},{'id':'partial','query':'cache missingword','relevant_locators':['d']}]
    r=evaluate(t,cases,['adaptive_lexical_first'],1)['modes']['adaptive_lexical_first']
    assert r['semantic_calls']==1 and len(calls)==1 and r['recall_at_k']==1


def test_resolution_stops_message_hashing_but_validates_all_archives(monkeypatch):
    messages=[{'role':'user','content':f'archived message {i}'} for i in range(100)]
    target=digest(['w','a',1,0,messages[0]])
    records=[{'revision':1,'archive':{'messages':messages}},{'revision':2,'archive':{'messages':messages}}]
    class Counted(ArchiveFixture):
        validated=[]
        def _archives(self,*args):
            for item in self.archives:
                self.validated.append(item['revision']);yield item
    f=Counted(records);calls=[]
    monkeypatch.setattr(mr,'digest',lambda x:(calls.append(x),digest(x))[1])
    result=mr.resolve(f,None,{'workflow':'w','agent':'a'},[target])
    assert result[0]['id']==target and len(calls)==1 and f.validated==[1,2]
    class Broken(ArchiveFixture):
        def _archives(self,*args):
            yield records[0];raise ContractError('archive digest mismatch')
    with pytest.raises(ContractError,match='digest'):mr.resolve(Broken(records),None,{'workflow':'w','agent':'a'},[target])


def test_advance_stale_target_rejected_without_loading_unrelated_states(tmp_path,monkeypatch):
    s=AgentStore(tmp_path/'agent.db');s.create('w','a',config());s.create('w','b',config());calls=[];old=s._load
    def load(db,w,a):calls.append(a);return old(db,w,a)
    monkeypatch.setattr(s,'_load',load)
    with pytest.raises(ContractError,match='stale'):advance(s,'w','b',1,8090,'k'*40)
    assert calls==['b']
