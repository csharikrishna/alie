"""Phase 3: deterministic resource/complexity regressions, not timing gates."""
import os
import sqlite3
import subprocess
import sys
from contextlib import closing
from pathlib import Path
import pytest
from alie.agent_store import AgentStore
from alie.common import ContractError, canonical, digest
from alie.knowledge_store import KnowledgeStore, chunks
from alie.knowledge_repository import sync_repository
from test_agent_memory import config


def test_read_does_not_reserve_writer(tmp_path):
    store=AgentStore(tmp_path/'agent.db');store.create('w','a',config())
    with closing(sqlite3.connect(store.path,timeout=.05)) as writer:
        writer.execute('BEGIN IMMEDIATE')
        assert store.get('w','a')['revision']==0
        assert store.overview('w')['agents'][0]['suggested_action']=='await_input'
        assert store.events('w','a')[0]['kind']=='created'
        assert store.export('w','a')['archives']==[]
        writer.rollback()


def test_read_contract_no_write_and_cleanup(tmp_path):
    store=AgentStore(tmp_path/'agent.db');store.create('w','a',config())
    with store.read() as db:
        assert db.execute('PRAGMA query_only').fetchone()==(1,)
        with pytest.raises(sqlite3.OperationalError):db.execute('DELETE FROM agent_states')
    with pytest.raises(sqlite3.ProgrammingError):db.execute('SELECT 1')
    assert store.get('w','a')['revision']==0


def test_overview_loads_each_checkpoint_once(tmp_path,monkeypatch):
    store=AgentStore(tmp_path/'agent.db');store.create('w','base',config())
    for i in range(12):store.create('w',f'a{i:02d}',config(deps=['base']))
    old=store._load;calls=[]
    def counted(db,w,a):calls.append(a);return old(db,w,a)
    monkeypatch.setattr(store,'_load',counted)
    result=store.overview('w')['agents']
    assert len(calls)==len(result)==13 and len(set(calls))==13
    assert all(r['blocked_by']==['base'] and r['suggested_action']=='wait_dependencies' for r in result if r['agent']!='base')
    assert result[-1]['suggested_action']=='await_input'


def test_overview_rejects_dependency_corruption(tmp_path):
    store=AgentStore(tmp_path/'agent.db');store.create('w','base',config());store.create('w','child',config(deps=['base']))
    with closing(sqlite3.connect(store.path)) as db:
        db.execute("DELETE FROM agent_states WHERE agent='base'");db.commit()
    with pytest.raises(ContractError,match='unknown agent'):store.overview('w')


def test_overview_rejects_invalid_shared_checkpoint(tmp_path):
    store=AgentStore(tmp_path/'agent.db');store.create('w','base',config());store.create('w','child',config(deps=['base']))
    with closing(sqlite3.connect(store.path)) as db:
        db.execute("UPDATE agent_events SET state_hash='invalid' WHERE agent='base'");db.commit()
    with pytest.raises(ContractError,match='digest'):store.overview('w')


def test_quota_queries_and_rollback(tmp_path,monkeypatch):
    import alie.agent_store as m
    store=AgentStore(tmp_path/'agent.db');store.create('w','a',config());store.create('other','b',config())
    with store.tx() as db:
        statements=[];db.set_trace_callback(statements.append);store._limits(db,'w');db.set_trace_callback(None)
        assert len(statements)==3
    monkeypatch.setattr(m,'MAX_TOTAL',1)
    with pytest.raises(ContractError,match='database logical storage quota'):store.append_user('w','a',0,'hello')
    assert store.get('w','a')['revision']==0


def test_quota_event_limit_is_workflow_scoped(tmp_path,monkeypatch):
    import alie.agent_store as m
    store=AgentStore(tmp_path/'agent.db');store.create('w','a',config());store.create('other','b',config())
    store.append_user('other','b',0,'x');monkeypatch.setattr(m,'MAX_EVENTS',2)
    store.append_user('w','a',0,'x')
    with store.tx() as db:
        store._limits(db,'w');db.execute("INSERT INTO agent_events(workflow,agent,revision,kind,at,state_hash,detail) VALUES('w','a',2,'x',0,'x',NULL)")
        with pytest.raises(ContractError,match='workflow storage quota'):store._limits(db,'w')
        db.rollback() # test-only invalid event never persisted


def test_lazy_schema_validation(tmp_path):
    code='''import sys
from alie.agent_store import AgentStore
from alie.requests import tools_check
from alie.common import ContractError
assert 'jsonschema' not in sys.modules
assert tools_check([])==set()
assert 'jsonschema' not in sys.modules
assert tools_check([{'type':'function','function':{'name':'x','parameters':{'type':'object'}}}])=={'x'}
assert 'jsonschema' in sys.modules
try:tools_check([{'type':'function','function':{'name':'x','parameters':{'type':'object','minProperties':-1}}}])
except ContractError:pass
else:raise AssertionError('invalid schema accepted')
'''
    subprocess.run([sys.executable,'-B','-c',code],check=True,timeout=30)


def test_index_validation_streaming_and_duplicates(tmp_path):
    store=KnowledgeStore(tmp_path/'k.db','w');r=store.ingest('document','a','A','hello world\n'*100,'text')
    with store.connect() as db:
        source=db.execute('SELECT * FROM sources WHERE id=?',(r['source_id'],)).fetchone()
        expected=[(digest([source['id'],a,b]),source['id'],a,b,l,z,t) for a,b,l,z,t in chunks(source['body'])]
        store._verify_index_rows(db,source,expected)
        db.execute('INSERT INTO lexical SELECT * FROM lexical LIMIT 1')
        with pytest.raises(ContractError,match='lexical index'):store._verify_index_rows(db,source,expected)
        db.rollback()


def test_repository_unchanged_byte_checks(tmp_path):
    repo=tmp_path/'repo';repo.mkdir();subprocess.run(['git','init','-q',str(repo)],check=True)
    for i in range(4):(repo/f'f{i}.txt').write_text(f'content {i}\n'*100)
    subprocess.run(['git','-C',str(repo),'add','.'],check=True)
    store=KnowledgeStore(tmp_path/'k.db','w');assert len(sync_repository(store,repo,'project')['changed_source_ids'])==4
    assert sync_repository(store,repo,'project')['unchanged']==4
    with store.connect() as db:db.execute("UPDATE sources SET raw=X'00' WHERE locator='repo/project/f0.txt'")
    with pytest.raises(ContractError,match='source integrity'):sync_repository(store,repo,'project')


def test_repository_does_not_select_all_old_bodies(tmp_path,monkeypatch):
    from contextlib import contextmanager
    repo=tmp_path/'repo';repo.mkdir();subprocess.run(['git','init','-q',str(repo)],check=True)
    (repo/'x.txt').write_text('example\n');subprocess.run(['git','-C',str(repo),'add','.'],check=True)
    store=KnowledgeStore(tmp_path/'k.db','w');sync_repository(store,repo,'project')
    orig=store.connect;sql=[]
    @contextmanager
    def traced(*args,**kw):
        with orig(*args,**kw) as db:
            db.set_trace_callback(sql.append);yield db
    monkeypatch.setattr(store,'connect',traced)
    assert sync_repository(store,repo,'project')['unchanged']==1
    inventory=[q for q in sql if 'substr(locator' in q]
    assert len(inventory)==1 and ',raw,body,' not in inventory[0]
    assert any('SELECT raw,body FROM sources WHERE id=' in q for q in sql)


def test_repeated_reads_and_failed_reads_close_connections(tmp_path):
    import psutil
    store=AgentStore(tmp_path/'agent.db');store.create('w','a',config());proc=psutil.Process()
    handle=proc.num_handles if sys.platform=='win32' else proc.num_fds
    before=handle()
    for _ in range(80):
        assert store.get('w','a')['revision']==0
        with pytest.raises(ContractError):store.get('w','missing')
    assert handle()<=before+1


def test_standalone_ingestion_uses_shared_gate(tmp_path,monkeypatch):
    import alie.resource_gate as resources
    gate=resources.ResourceGate(tmp_path/'shared.lock')
    monkeypatch.setattr(resources,'default_gate',lambda:resources.ResourceGate(gate.path))
    monkeypatch.setattr(resources,'memory_check',lambda **kw:None)
    store=KnowledgeStore(tmp_path/'db','w')
    with gate:
        with pytest.raises(resources.ResourceBusy):store.ingest('document','a','A','content','text')
    assert not store.search('content')['results']
    r=store.ingest('document','a','A','content','text')
    ids=store.active_chunks(r['source_id'])
    with gate:
        with pytest.raises(resources.ResourceBusy):store.add_vectors(r['source_id'],'a'*64,2,{i:[1.,0.] for i,_ in ids})
        from alie.knowledge_integrity import verify_index
        with pytest.raises(resources.ResourceBusy):verify_index(store)
    store.add_vectors(r['source_id'],'a'*64,2,{i:[1.,0.] for i,_ in ids})
    assert verify_index(store)['embedding_rows']==len(ids)


def test_coordinated_low_memory_releases_gate(tmp_path,monkeypatch):
    import alie.resource_gate as resources
    path=tmp_path/'shared.lock'
    monkeypatch.setattr(resources,'default_gate',lambda:resources.ResourceGate(path))
    def fail(**kw):raise ContractError('reserve unavailable')
    monkeypatch.setattr(resources,'memory_check',fail)
    store=KnowledgeStore(tmp_path/'db','w')
    with pytest.raises(ContractError,match='reserve'):store.ingest('document','a','A','content','text')
    with resources.ResourceGate(path):pass
    assert not store.search('content')['results']


def test_repository_inner_ingest_does_not_reacquire(tmp_path,monkeypatch):
    import alie.resource_gate as resources
    import alie.knowledge_repository as repository
    path=tmp_path/'shared.lock';factory=lambda:resources.ResourceGate(path)
    monkeypatch.setattr(resources,'default_gate',factory);monkeypatch.setattr(repository,'default_gate',factory)
    monkeypatch.setattr(resources,'memory_check',lambda **kw:None);monkeypatch.setattr(repository,'memory_check',lambda **kw:None)
    repo=tmp_path/'repo';repo.mkdir();subprocess.run(['git','init','-q',str(repo)],check=True)
    (repo/'x.txt').write_text('hello world');subprocess.run(['git','-C',str(repo),'add','.'],check=True)
    store=KnowledgeStore(tmp_path/'db','w');assert len(sync_repository(store,repo,'p')['changed_source_ids'])==1
    with resources.ResourceGate(path):pass


def test_streamed_vector_write_rolls_back_late_failure(tmp_path,monkeypatch):
    import alie.knowledge_store as ks
    store=KnowledgeStore(tmp_path/'db','w');r=store.ingest('document','a','A','hello world\n'*600,'text')
    ids=store.active_chunks(r['source_id']);assert len(ids)>1
    initial={i:[1.,0.] for i,_ in ids};store.add_vectors(r['source_id'],'a'*64,2,initial)
    with store.connect() as db:before=[tuple(x) for x in db.execute('SELECT * FROM embeddings ORDER BY chunk')]
    bad={i:[0.,1.] for i,_ in ids};bad[ids[-1][0]]=[0.,0.]
    with pytest.raises(ContractError,match='vector'):store.add_vectors(r['source_id'],'a'*64,2,bad)
    with store.connect() as db:assert [tuple(x) for x in db.execute('SELECT * FROM embeddings ORDER BY chunk')]==before


def test_cli_read_only_existing_path(tmp_path,capsys):
    from alie.agent_cli import main
    import json
    path=tmp_path/'db';store=AgentStore(path);store.create('w','a',config())
    cmd=tmp_path/'cmd.json';cmd.write_text(json.dumps({'action':'get','workflow':'w','agent':'a'}))
    with closing(sqlite3.connect(path,timeout=.05)) as writer:
        writer.execute('BEGIN IMMEDIATE')
        assert main(['--db',str(path),'--command',str(cmd)])==0
        assert json.loads(capsys.readouterr().out)['revision']==0
        writer.rollback()
    missing=tmp_path/'missing.db'
    assert main(['--db',str(missing),'--command',str(cmd)])==1 and not missing.exists()
    assert 'existing agent database' in capsys.readouterr().err


def test_identical_vector_publication_skips_sqlite_writes(tmp_path,monkeypatch):
    from contextlib import contextmanager
    store=KnowledgeStore(tmp_path/'db','w');r=store.ingest('document','a','A','hello world\n'*600,'text');ids=store.active_chunks(r['source_id'])
    items={i:[1.,0.] for i,_ in ids};model='a'*64;changes=[]
    original=store.connect
    @contextmanager
    def tracked(*args,**kw):
        with original(*args,**kw) as db:
            before=db.total_changes;yield db;changes.append(db.total_changes-before)
    monkeypatch.setattr(store,'connect',tracked)
    store.add_vectors(r['source_id'],model,2,items);assert changes[-1]==len(ids)
    store.add_vectors(r['source_id'],model,2,items);assert changes[-1]==0
    items[ids[0][0]]=[0.,1.];store.add_vectors(r['source_id'],model,2,items);assert changes[-1]==1
    with store.connect() as db:
        import struct
        assert struct.unpack('<ff',db.execute('SELECT data FROM embeddings WHERE chunk=? AND model=?',(ids[0][0],model)).fetchone()[0])==(0.,1.)
