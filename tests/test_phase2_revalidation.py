"""Phase 2 failure witnesses and deterministic lifecycle acceptance."""
import json
import sqlite3
import pytest
from alie.agent_store import AgentStore
from alie.agent_client import propose, ContextRejected, run
from alie.agent_cli import dispatch, read_record
from alie.common import ContractError, canonical
from alie.memory_recall import recall, resolve
from test_agent_memory import config, response, turn
from test_v014_maturity import compact


def setup_history(tmp_path):
    s=AgentStore(tmp_path/'agent.db');s.create('w','a',config())
    for i in range(3):
        state=turn(s,content=f'anchor{i} '+ 'x '*600,answer='result '+'y '*600)
    return s,state


def summary(plan):
    return {'facts':[{'text':'Reviewed old work','sources':list(plan['source'])}], 'decisions':[], 'open_tasks':[], 'risks':[], 'omitted':[]}


def test_orphan_checkpoint_not_recreated(tmp_path):
    s=AgentStore(tmp_path/'agent.db');s.create('w','a',config())
    with sqlite3.connect(s.path) as db:db.execute('DELETE FROM agent_states')
    with pytest.raises(ContractError):s.create('w','a',config())


def test_missing_middle_event_detected(tmp_path):
    s,state=setup_history(tmp_path)
    with sqlite3.connect(s.path) as db:db.execute('DELETE FROM agent_events WHERE revision=1')
    with pytest.raises(ContractError):s.get('w','a')


def test_commit_enforces_requested_output_reserve(tmp_path):
    s=AgentStore(tmp_path/'agent.db');s.create('w','a',config());s.append_user('w','a',0,'question')
    i=s.begin('w','a',1);r=response();r['usage']={'prompt_tokens':8100,'completion_tokens':10,'total_tokens':8110}
    with pytest.raises(ContractError):s.commit('w','a',2,i['checkpoint']['operation']['id'],r)
    assert s.get('w','a')['status']=='IN_FLIGHT'


def test_compaction_proposal_requires_usage(tmp_path):
    s,state=setup_history(tmp_path);p=s.compact_plan('w','a',state['revision'],1)
    r=response(text=json.dumps(summary(p)));r.pop('usage')
    with pytest.raises(ContractError):propose(s,'w','a',state['revision'],1,8090,'k'*40,lambda *args:r)


def test_compaction_proposal_checks_revision_after_inference(tmp_path):
    s,state=setup_history(tmp_path);rev=state['revision'];p=s.compact_plan('w','a',rev,1)
    def transport(*args):
        s.append_user('w','a',rev,'changed during proposal')
        return response(text=json.dumps(summary(p)))
    with pytest.raises(ContractError,match='stale'):propose(s,'w','a',rev,1,8090,'k'*40,transport)


def test_corrupt_archive_blocks_further_compaction(tmp_path):
    s,state=setup_history(tmp_path);state=compact(s,state)
    for _ in range(2):state=turn(s,content='another '+'x '*600,answer='reply '+'y '*600)
    with sqlite3.connect(s.path) as db:
        raw=json.loads(db.execute('SELECT payload FROM agent_archive').fetchone()[0]);raw['messages'][0]['content']='tampered';db.execute('UPDATE agent_archive SET payload=?',(canonical(raw),))
    with pytest.raises(ContractError,match='archive digest'):s.compact_plan('w','a',state['revision'],1)


def test_command_file_link_ancestor_rejected(tmp_path):
    real=tmp_path/'real';real.mkdir();(real/'command.json').write_text('{}');link=tmp_path/'link'
    try:link.symlink_to(real,target_is_directory=True)
    except OSError:pytest.skip('symlinks unavailable')
    with pytest.raises(ContractError):read_record(link/'command.json')


def test_memory_selection_reduction_allows_context_replan(tmp_path):
    s,state=setup_history(tmp_path);state=compact(s,state);ref=recall(s,'w','a','anchor0',1)['results'][0]['id']
    state=s.select_memory('w','a',state['revision'],[ref]);state=s.append_user('w','a',state['revision'],'continue')
    def reject(*args):raise ContextRejected('limit')
    with pytest.raises(ContextRejected):run(s,'w','a',state['revision'],8090,'k'*40,reject)
    state=s.get('w','a');state=s.select_memory('w','a',state['revision'],[])
    assert not state['context_rejected']


def test_reviewed_memory_retirement_keeps_original(tmp_path):
    s,state=setup_history(tmp_path);state=compact(s,state);ref=recall(s,'w','a','anchor0',1)['results'][0]['id']
    state=s.promote_memory('w','a',state['revision'],'semantic','retiretoken',[ref],5,[]);mid=state['reviewed_memories'][0]['id']
    command={'action':'retire-memory','workflow':'w','agent':'a','revision':state['revision'],'id':mid,'reason':'outdated','reviewed':True}
    state=dispatch(s,command,8090)
    assert not recall(s,'w','a','retiretoken',1)['results']
    assert recall(s,'w','a','anchor0',1)['results'][0]['id']==ref
    assert state['reviewed_memories'][0]['id']==mid
    with pytest.raises(ContractError):s.select_memory('w','a',state['revision'],[mid])


def test_resolve_scans_archive_once(tmp_path,monkeypatch):
    s,state=setup_history(tmp_path);state=compact(s,state);ref=recall(s,'w','a','anchor0',1)['results'][0]['id']
    for i in range(3):state=s.promote_memory('w','a',state['revision'],'semantic',f'fact{i}',[ref],5,[])
    original=s._archives;calls=[]
    def counted(*args):calls.append(1);yield from original(*args)
    monkeypatch.setattr(s,'_archives',counted)
    s.select_memory('w','a',state['revision'],[r['id'] for r in state['reviewed_memories']]);assert len(calls)==1


def test_recall_offers_selectable_evidence_budget(tmp_path):
    s=AgentStore(tmp_path/'agent.db');s.create('w','a',config())
    for i in range(5):state=turn(s,content='common '+ 'x '*2500,answer='result '+'y '*2500)
    state=compact(s,state);r=recall(s,'w','a','common',8)
    assert r['selectable_ids'] and len(r['selectable_ids'])<=6
    s.select_memory('w','a',state['revision'],r['selectable_ids'])


def test_absent_exact_identifier_abstains(tmp_path):
    s=AgentStore(tmp_path/'agent.db');s.create('w','a',config())
    for i in range(3):state=turn(s,content=f'request_key_{i:03d} '+ 'x '*600,answer='result '+'y '*600)
    compact(s,state)
    assert not recall(s,'w','a','absent_unique_000',6)['results']
    assert recall(s,'w','a','request_key_000',6)['results'][0]['message']['content'].startswith('request_key_000')
    assert recall(s,'w','a','request key',6)['results']


def test_memory_inventory_and_review_candidate_is_not_contradiction(tmp_path):
    s,state=setup_history(tmp_path);state=compact(s,state);ref=recall(s,'w','a','anchor0',1)['results'][0]['id']
    for content in ['port 8090', 'port 8091']:
        state=s.promote_memory('w','a',state['revision'],'semantic',content,[ref],5,[])
    first,second=[r['id'] for r in state['reviewed_memories']]
    command={'action':'memory-inventory','workflow':'w','agent':'a'}
    view=dispatch(s,command,8090)
    assert {r['status'] for r in view['records']}=={'active'}
    assert view['review_candidates']==[{'source':ref,'ids':[first,second]}]
    assert view['semantic_contradictions_verified'] is False
    state=s.select_memory('w','a',state['revision'],[first])
    with pytest.raises(ContractError,match='clear selected'):s.retire_memory('w','a',state['revision'],first,'outdated')
    state=s.select_memory('w','a',state['revision'],[])
    state=s.retire_memory('w','a',state['revision'],first,'outdated')
    view=dispatch(s,command,8090)
    assert [r['status'] for r in view['records']]==['retired','active'] and not view['review_candidates']


def test_explicit_output_budget_replan_keeps_original_config(tmp_path):
    s=AgentStore(tmp_path/'agent.db');s.create('w','a',config());state=s.append_user('w','a',0,'question')
    def reject(*args):raise ContextRejected('limit')
    with pytest.raises(ContextRejected):run(s,'w','a',state['revision'],8090,'k'*40,reject)
    state=s.get('w','a');command={'action':'reduce-output-budget','workflow':'w','agent':'a','revision':state['revision'],'max_tokens':128,'reviewed':True}
    with pytest.raises(ContractError):dispatch(s,{**command,'reviewed':False},8090)
    state=dispatch(s,command,8090)
    assert state['config']['max_tokens']==256 and state['output_budget']==128 and not state['context_rejected']
    with pytest.raises(ContractError):dispatch(s,{**command,'revision':state['revision'],'max_tokens':129},8090)
    i=s.begin('w','a',state['revision']);assert i['body']['max_tokens']==128
    r=response();r['usage']={'prompt_tokens':100,'completion_tokens':129,'total_tokens':229}
    with pytest.raises(ContractError):s.commit('w','a',i['checkpoint']['revision'],i['checkpoint']['operation']['id'],r)
