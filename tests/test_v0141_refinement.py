"""Reproductions for v0.14.1; no Windows/GPU or live provider claims."""
import sqlite3
from pathlib import Path
from types import SimpleNamespace
import pytest
from alie.common import ContractError, canonical
from alie.m5_release import ReleaseStore, inventory, verify
from alie.agent_store import AgentStore
from alie.memory_recall import recall
from alie.knowledge_store import KnowledgeStore
from alie.knowledge_cli import Tools
from alie.research_plan import research
from alie.operations import doctor
from alie.install import setup_lock
from test_agent_memory import config, turn
from test_v014_maturity import compact


def link(path, target, directory=False):
    try:path.symlink_to(target, target_is_directory=directory)
    except OSError:pytest.skip('symlink creation unavailable')


def test_release_store_rejects_link_root(tmp_path):
    real=tmp_path/'real';real.mkdir();alias=tmp_path/'alias';link(alias,real,True)
    with pytest.raises(ContractError):ReleaseStore(alias)
    assert not list(real.iterdir())


def test_release_store_rejects_cross_domain(tmp_path):
    AgentStore(tmp_path/'release-state.sqlite')
    with pytest.raises(ContractError):ReleaseStore(tmp_path)
    with sqlite3.connect(tmp_path/'release-state.sqlite') as db:
        assert not db.execute("SELECT name FROM sqlite_master WHERE name='selection'").fetchone()


def test_release_store_rejects_missing_state(tmp_path):
    store=ReleaseStore(tmp_path)
    with sqlite3.connect(store.db) as db:db.execute('DELETE FROM selection')
    with pytest.raises(ContractError):ReleaseStore(tmp_path)


def test_release_store_rejects_link_db(tmp_path):
    target=tmp_path/'external.sqlite';sqlite3.connect(target).close()
    link(tmp_path/'release-state.sqlite',target)
    with pytest.raises(ContractError):ReleaseStore(tmp_path)
    assert target.stat().st_size==0


def test_recall_ignores_protocol_keys(tmp_path):
    s=AgentStore(tmp_path/'agents');s.create('w','a',config())
    for i in range(3):state=turn(s,content='zebra '+('x '*600),answer='result '+('y '*600))
    compact(s,state)
    assert not recall(s,'w','a','role content',4)['results']
    assert recall(s,'w','a','zebra',4)['results']


def test_symbol_lookup_does_not_repeat_same_definition(tmp_path):
    s=KnowledgeStore(tmp_path/'k','w')
    # One nested definition lies within the 160-character overlapping slices.
    body='class A:\n    def target(self): return '+repr('x'*3000)+'\n'
    s.ingest('code','a.py','a',body,'test')
    s.ingest('code','b.py','b','def target():\n    return 2\n','test')
    rows=s.symbol_lookup('target',2)['results']
    assert {r['locator'] for r in rows}=={'a.py','b.py'}


def test_research_report_caps_all_metadata(tmp_path):
    # Actual SQLite rows: UTF-8 content fits retrieval's content budget, but
    # large valid source locators make the full serialized result exceed it.
    store=KnowledgeStore(tmp_path/'k','w')
    for i in range(3):
        store.ingest('document',str(i)+'l'*4094,'t'*512,'target '+chr(0x1f600+i)*1380,'test')
    tools=Tools(store)
    assert len(canonical(tools.call('knowledge_search',{'query':'target','k':3})['results']))>24000
    r=research(tools,'target',False,1,0)
    assert len(canonical(r))<=24000 and r['completion_reason']=='result_budget'
    assert r['local_evidence']


def test_research_rejects_credential_discovery_without_echo():
    token='ghp_'+'a'*36;calls=[]
    def call(name,args):
        calls.append(name)
        if name=='knowledge_search':return {'results':[]}
        if name=='web_search':return {'results':[{'url':'https://example.org/?token='+token}]}
        raise ContractError('should never fetch')
    tools=SimpleNamespace(web=True,call=call)
    r=research(tools,'test',True,1,0)
    assert token not in str(r) and calls==['knowledge_search','web_search']


def test_doctor_malformed_receipt_reports_blocked(tmp_path):
    (tmp_path/'install.json').write_text('[]')
    r=doctor(tmp_path)
    assert not r['installation_checks_passed']
    assert any(x['check']=='receipt_or_artifacts' and x['status']=='blocked' for x in r['checks'])


def test_setup_rejects_dangling_marker(tmp_path):
    link(tmp_path/'bootstrap.pending',tmp_path/'missing')
    with pytest.raises(ContractError):
        with setup_lock(tmp_path):pass


def test_provider_drops_credential_url(monkeypatch):
    from alie import knowledge_web as web
    from test_knowledge import Response
    token='ghp_'+'a'*36
    payload=canonical({'results':[{'url':'https://example.org/?key='+token},{'url':'https://example.org/safe'}]})
    class Conn:
        def __init__(self,*args,**kwargs):pass
        def request(self,*args,**kwargs):pass
        def getresponse(self):return Response(200,[('Content-Type','application/json')],payload)
        def close(self):pass
    monkeypatch.setattr(web.http.client,'HTTPConnection',Conn)
    assert [r['url'] for r in web.search('public topic')['results']]==['https://example.org/safe']


def test_cached_web_rejects_credential_url(tmp_path):
    store=KnowledgeStore(tmp_path/'k','w');url='https://example.org/?key=ghp_'+'a'*36
    store.ingest('web',url,'historical','historical evidence','test')
    with pytest.raises(ContractError,match='credential'):store.cached_web(url,3600)


def test_installed_manifest_rejects_link(tmp_path):
    from alie.install import installed_manifest, make_manifest
    real=tmp_path/'real.json';real.write_bytes(canonical(make_manifest('worker',[],[])))
    alias=tmp_path/'worker.manifest.json';link(alias,real)
    receipt={'worker_manifest':str(alias),'stages':{'native_builds':{'runtime_files':[],'swap_files':[]}}}
    with pytest.raises(ContractError):installed_manifest(tmp_path,'worker',receipt)
