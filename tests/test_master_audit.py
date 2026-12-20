"""Defect witnesses against v0.13; real persistence and fault injection, no GPU claims."""
import hashlib
import json
import shutil
import sqlite3
from types import SimpleNamespace as NS
import pytest
from alie.common import ContractError, canonical, digest
from alie.knowledge_store import KnowledgeStore
from alie.ledger import Ledger
from alie.lab_runtime import verify_usage
from alie.knowledge_cli import Tools
from test_final_integration import git


def test_missing_nonstream_usage_is_not_success():
    with pytest.raises(ContractError, match='usage'):
        verify_usage(None, {'stream': False, 'max_tokens': 12}, 40)


def test_corrupt_lease_cannot_grant_second_request(tmp_path):
    p=tmp_path/'ledger';l=Ledger(p);l.recover(quiescent=True);l.stage('a'*64);l.finish_activation(smoke_pass=True,quiescent=True)
    a=l.enqueue('a'*64,1,10);b=l.enqueue('a'*64,1,10)
    assert l.grant(a);l.begin_preparation(a);l.dispatch(a)
    with sqlite3.connect(p) as db:db.execute('UPDATE control SET owner=NULL')
    with pytest.raises(ContractError,match='lease'):
        l.grant(b)
    assert l.request(a)['state']=='GENERATING' and l.request(b)['state']=='QUEUED'


def test_manual_ingest_rejects_credential_content(tmp_path):
    root=tmp_path/'sources';root.mkdir();(root/'settings.py').write_text('-----BEGIN PRIVATE KEY-----\nfixture')
    s=KnowledgeStore(tmp_path/'db','w')
    with pytest.raises(ContractError,match='credential'):s.ingest_file(root,'settings.py')
    assert not s.search('fixture')['results']


def test_extracted_document_credential_is_rejected(tmp_path):
    from alie.knowledge_documents import ingest_document
    root=tmp_path/'sources';root.mkdir();(root/'evidence.pdf').write_bytes(b'fixture')
    s=KnowledgeStore(tmp_path/'db','w')
    def extraction(*args):return {'body':'-----BEGIN PRIVATE KEY-----\nfixture','parser':'fixture','limitations':'fixture'}
    with pytest.raises(ContractError,match='credential'):ingest_document(s,root,'evidence.pdf',extraction)
    assert not s.search('fixture')['results']


@pytest.mark.skipif(not shutil.which('git'),reason='Git unavailable')
def test_git_edit_during_database_transaction_rolls_back(tmp_path,monkeypatch):
    from alie.knowledge_repository import sync_repository
    root=tmp_path/'repo';root.mkdir();git(root,'init','-q');p=root/'a.md';p.write_text('oldvalue');git(root,'add','a.md')
    s=KnowledgeStore(tmp_path/'db','w');sync_repository(s,root,'r');p.write_text('nextvalue')
    original=s.ingest
    def change(*args,**kw):
        result=original(*args,**kw);p.write_text('laterchangedvalue');return result
    monkeypatch.setattr(s,'ingest',change)
    with pytest.raises(ContractError,match='working tree changed'):sync_repository(s,root,'r')
    assert s.search('oldvalue')['results'] and not s.search('nextvalue')['results']


def test_reranker_response_must_bind_to_reviewed_artifacts(tmp_path,monkeypatch):
    s=KnowledgeStore(tmp_path/'db','w');s.ingest('document','a','title','matching word','fixture')
    spec={'root':str(tmp_path),'model':'Xenova/ms-marco-MiniLM-L-6-v2','files':{'model.onnx':'b'*64},'package_version':'0.9.1'}
    monkeypatch.setattr('alie.knowledge_cli.worker',lambda *a:{'model':'a'*64,'scores':[1.0]})
    with pytest.raises(ContractError,match='identity'):Tools(s,reranker=spec).call('reranked_search',{'query':'matching','k':1})


def test_retrieval_asset_interrupted_copy_not_published(tmp_path,monkeypatch):
    from alie import knowledge_assets as ka
    remote=tmp_path/'remote';remote.mkdir();root=tmp_path/'assets';manifest=tmp_path/'manifest.json';rev='a'*40
    files={'model_optimized.onnx':b'model fixture','tokenizer.json':b'{}','tokenizer_config.json':b'{}'};siblings=[]
    for name,data in files.items():
        (remote/name).write_bytes(data);siblings.append(NS(rfilename=name,size=len(data),lfs=NS(sha256=hashlib.sha256(data).hexdigest()),blob_id=None))
    monkeypatch.setattr(ka.importlib.metadata,'version',lambda _: '0.9.1')
    api=(lambda **kw:NS(sha=rev,siblings=siblings),lambda **kw:remote/kw['filename'])
    def interrupt(src,dst,*a):dst.write(src.read(2));raise OSError('simulated storage interruption')
    with monkeypatch.context() as patch:
        patch.setattr(ka.shutil,'copyfileobj',interrupt)
        with pytest.raises(OSError,match='interruption'):ka.prepare('embedding',rev,root,manifest,api)
    assert not (root/'model_optimized.onnx').exists()
    assert not manifest.exists()
    assert ka.prepare('embedding',rev,root,manifest,api)['bytes']==sum(map(len,files.values()))


def test_outbound_secret_patterns_rejected_before_provider(tmp_path,monkeypatch):
    s=KnowledgeStore(tmp_path/'db','w');called=[]
    monkeypatch.setattr('alie.knowledge_cli.worker',lambda *a:called.append(True))
    t=Tools(s,web=True)
    with pytest.raises(ContractError,match='credential'):t.call('web_search',{'query':'-----BEGIN PRIVATE KEY-----','k':1})
    assert not called


def test_office_relationship_case_variant_not_accepted():
    pytest.importorskip('defusedxml')
    import io,zipfile
    from alie.knowledge_documents import office_check
    b=io.BytesIO()
    with zipfile.ZipFile(b,'w') as z:z.writestr('_rels/.RELS',b'<Relationships><Relationship TargetMode="External" Target="https://example.com"/></Relationships>')
    with pytest.raises(ContractError,match='external'):office_check(b.getvalue())


def test_denied_tool_does_not_claim_execution(tmp_path):
    from alie.agent_store import AgentStore
    from alie.agent_cli import dispatch
    from test_agent_memory import config,response,TOOL
    s=AgentStore(tmp_path/'agents');s.create('w','a',config(tools=[TOOL]));a=s.append_user('w','a',0,'lookup');i=s.begin('w','a',a['revision'])['checkpoint']
    calls=[{'id':'call1','type':'function','function':{'name':'lookup_demo','arguments':'{"key":"alpha"}'}}]
    a=s.commit('w','a',i['revision'],i['operation']['id'],response(text=None,calls=calls,finish='tool_calls'))
    a=dispatch(s,{'action':'tool-deny','workflow':'w','agent':'a','revision':a['revision'],'reason':'Not authorized'},8090)
    assert a['status']=='READY' and a['operation'] is None and a['messages'][-1]['tool_call_id']=='call1'
    assert json.loads(a['messages'][-1]['content'])['executed'] is False
    assert not any(e['kind']=='tool_intent' for e in s.events('w','a'))
    with pytest.raises(ContractError):s.tool_start('w','a',a['revision'])


def test_missing_archive_blocks_further_agent_execution(tmp_path):
    from test_agent_memory import config,turn
    from alie.agent_store import AgentStore
    path=tmp_path/'agent.db';s=AgentStore(path);s.create('w','a',config())
    for i in range(3):v=turn(s,content=f'question {i} '+'x'*1000,answer='answer '+'y'*1000)
    plan=s.compact_plan('w','a',v['revision'],1)
    summary={'facts':[{'text':'historical answer','sources':list(plan['source'])}], 'decisions':[], 'open_tasks':[], 'risks':[], 'omitted':[]}
    v=s.compact_apply('w','a',v['revision'],1,plan['source_hash'],summary)
    with sqlite3.connect(path) as db:db.execute('DELETE FROM agent_archive')
    with pytest.raises(ContractError,match='archive'):s.export('w','a')
    with pytest.raises(ContractError,match='archive'):s.append_user('w','a',v['revision'],'continue')


def test_start_rejects_manifest_drift_before_hardware_probe(tmp_path,monkeypatch):
    from alie import install as mod
    from alie.common import canonical
    manifest=mod.make_manifest('worker',[],[])
    receipt={'status':'installed_unqualified','worker_manifest':str(tmp_path/'worker.manifest.json'),'stages':{'native_builds':{'runtime_files':[],'swap_files':[]}}}
    (tmp_path/'install.json').write_bytes(canonical(receipt))
    manifest['runtime_files']=[{'path':'runtime/other.exe','sha256':'a'*64,'bytes':1}]
    (tmp_path/'worker.manifest.json').write_bytes(canonical(manifest))
    def no_probe(*a):pytest.fail('drifted manifest reached hardware probe')
    monkeypatch.setattr(mod,'target_gpu',no_probe)
    with pytest.raises(ContractError,match='manifest'):mod.launch_worker(tmp_path,tmp_path/'peaks.json')
