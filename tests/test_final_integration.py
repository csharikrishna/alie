"""Critical observable contracts; real Git, OS lock, binary parsers and SQLite."""
import asyncio
import io
import json
import os
import subprocess
import shutil
import sys
import zipfile
from pathlib import Path
import pytest
from alie.common import ContractError
from alie.knowledge_store import KnowledgeStore
from alie.knowledge_cli import Tools, worker
from alie.knowledge_repository import sync_repository
from alie.knowledge_documents import ingest_document, office_check
from alie.knowledge_eval import evaluate
from alie.resource_gate import ResourceGate, ResourceBusy
from test_lab import upstream


def git(root,*args):
    subprocess.run(['git','-C',str(root),*args],check=True,capture_output=True)


@pytest.mark.skipif(not shutil.which("git"),reason="Git required for optional repository sync")
def test_atomic_git_sync_edit_delete_and_failure(tmp_path):
    repo=tmp_path/'repo';repo.mkdir();git(repo,'init','-q')
    (repo/'api.py').write_text('def old_endpoint():\n    return "original_api"\n')
    (repo/'delete.md').write_text('uniqueobsolete')
    (repo/'.env').write_text('private credentials');(repo/'untracked.txt').write_text('untrackedsecret')
    git(repo,'add','api.py','delete.md','.env')
    s=KnowledgeStore(tmp_path/'db','w');r=sync_repository(s,repo,'project')
    assert r['indexed_files']==2 and r['skipped']==1
    old=s.search('original_api')['results'][0];assert old['locator']=='repo/project/api.py'
    assert not s.search('untrackedsecret')['results'];assert sync_repository(s,repo,'project')['unchanged']==2
    (repo/'api.py').write_text('def new_endpoint():\n    return "changed_api"\n');(repo/'delete.md').unlink()
    r=sync_repository(s,repo,'project');assert len(r['changed_source_ids'])==1 and len(r['deactivated_source_ids'])==1
    assert s.symbol_lookup('new_endpoint')['results'];assert not s.symbol_lookup('old_endpoint')['results']
    assert not s.search('uniqueobsolete')['results'];assert not s.read(old['chunk_id'])['active']
    (repo/'api.py').write_text('def bad_endpoint():\n    return "newsecret"\n')
    (repo/'z.py').write_text('-----BEGIN PRIVATE KEY-----\n');git(repo,'add','z.py')
    with pytest.raises(ContractError,match='credential'):sync_repository(s,repo,'project')
    assert s.symbol_lookup('new_endpoint')['results'];assert not s.symbol_lookup('bad_endpoint')['results']


@pytest.mark.skipif(not shutil.which("git"),reason="Git required for optional repository sync")
def test_git_sync_quota_rolls_back_entire_batch(tmp_path,monkeypatch):
    import alie.knowledge_store as ks
    repo=tmp_path/'r';repo.mkdir();git(repo,'init','-q');(repo/'a.md').write_text('old');git(repo,'add','a.md')
    s=KnowledgeStore(tmp_path/'db','w');sync_repository(s,repo,'r')
    (repo/'a.md').write_text('updated');(repo/'b.md').write_text('x'*200);git(repo,'add','b.md')
    monkeypatch.setattr(ks,'MAX_BYTES',100)
    with pytest.raises(ContractError,match='quota'):sync_repository(s,repo,'r')
    assert s.search('old')['results'];assert not s.search('updated')['results']


def test_resource_gate_survives_cross_process_and_abrupt_exit(tmp_path):
    path=tmp_path/'resource.lock';gate=ResourceGate(path)
    code='from alie.resource_gate import ResourceGate; import sys,time; g=ResourceGate(sys.argv[1]); g.acquire(); print("held",flush=True); time.sleep(60)'
    proc=subprocess.Popen([sys.executable,'-c',code,str(path)],stdout=subprocess.PIPE,text=True)
    try:
        assert proc.stdout.readline().strip()=='held'
        with pytest.raises(ResourceBusy):gate.acquire()
    finally:proc.kill();proc.wait(timeout=5);proc.stdout.close()
    with gate:
        with pytest.raises(ResourceBusy):ResourceGate(path).acquire()
    with ResourceGate(path):pass


def test_gateway_busy_resource_is_safe_pre_dispatch(tmp_path):
    # Use the existing scenario's real service adapter, not a fake ledger implementation.
    from test_lab import profile
    from alie.ledger import Ledger
    from alie.lab_service import LabService,RequestRejected
    from alie.lab_monitor import Watchdog
    from alie.governor import RESERVE
    import time
    p=profile();ledger=Ledger(tmp_path/'l');ledger.recover(quiescent=True);ledger.stage(p.id);ledger.finish_activation(smoke_pass=True,quiescent=True)
    path=tmp_path/'lock';gate=ResourceGate(path);aborted=[]
    class Never:
        async def prepare(self,*a):raise AssertionError('must not load')
    async def run():
        service=LabService(p,ledger,Never(),Watchdog(lambda:{'t':time.monotonic(),**{k:RESERVE[k]+10**9 for k in ('ram','vram','commit')}}),lambda:aborted.append(True),resource_gate=gate)
        with ResourceGate(path):
            with pytest.raises(RequestRejected,match='knowledge_resource_busy'):
                await service.execute({'model':p.alias,'messages':[{'role':'user','content':'hi'}],'max_tokens':10},lambda _:None)
        assert not service.faulted and not aborted and ledger.status()['owner'] is None
    asyncio.run(run())


@pytest.mark.parametrize('fmt',['pdf','docx','xlsx','pptx'])
def test_real_document_extraction_and_citation(tmp_path,fmt):
    if fmt!="pdf":pytest.importorskip("defusedxml")
    root=tmp_path/'sources';root.mkdir();p=root/f'evidence.{fmt}';marker='ALIE document verification'
    if fmt=='pdf':
        pypdf=pytest.importorskip('pypdf')
        from pypdf.generic import DictionaryObject, NameObject, DecodedStreamObject
        w=pypdf.PdfWriter();page=w.add_blank_page(width=400,height=400)
        page[NameObject('/Resources')]=DictionaryObject({NameObject('/Font'):DictionaryObject({NameObject('/F1'):DictionaryObject({NameObject('/Type'):NameObject('/Font'),NameObject('/Subtype'):NameObject('/Type1'),NameObject('/BaseFont'):NameObject('/Helvetica')})})})
        stream=DecodedStreamObject();stream.set_data(f'BT /F1 12 Tf 20 300 Td ({marker}) Tj ET'.encode());page[NameObject('/Contents')]=w._add_object(stream)
        w.write(p)
    elif fmt=='docx':
        d=pytest.importorskip('docx').Document();d.add_paragraph(marker);d.add_table(rows=1,cols=1).cell(0,0).text='table data';d.save(p)
    elif fmt=='xlsx':
        w=pytest.importorskip('openpyxl').Workbook();w.active['A1']=marker;w.active['B1']='=1+1';w.save(p)
    else:
        pptx=pytest.importorskip("pptx")
        from pptx.util import Inches
        r=pptx.Presentation();slide=r.slides.add_slide(r.slide_layouts[6]);slide.shapes.add_textbox(Inches(1),Inches(1),Inches(4),Inches(1)).text=marker;r.save(p)
    s=KnowledgeStore(tmp_path/'db','w');r=ingest_document(s,root,p.name,worker)
    hit=s.search('verification')['results'][0];assert marker in hit['content'];assert s.read(hit['chunk_id'])['source_id']==r['source_id']


def test_office_external_and_expansion_rejected():
    pytest.importorskip("defusedxml")
    def archive(name,data):
        b=io.BytesIO()
        with zipfile.ZipFile(b,'w',compression=zipfile.ZIP_DEFLATED) as z:z.writestr(name,data)
        return b.getvalue()
    with pytest.raises(ContractError,match='external'):office_check(archive('_rels/.rels',b'<Relationships><Relationship TargetMode="External" Target="https://example.com" /></Relationships>'))
    with pytest.raises(ContractError,match='expansion'):office_check(archive('word/document.xml',b'x'*(8*1024**2+1)))


def test_ranking_and_metrics_no_duplicate_credit(tmp_path,monkeypatch):
    s=KnowledgeStore(tmp_path/'db','w');s.ingest('document','noise','noise','search noisy term','test');s.ingest('document','target','target','search relevant term','test')
    from alie.knowledge_embed import reranker_identity
    spec={'root':str(tmp_path),'model':'Xenova/ms-marco-MiniLM-L-6-v2','files':{'fixture':'a'*64},'package_version':'0.9.1'}
    t=Tools(s,reranker=spec)
    def score(cmd,timeout):return {'model':reranker_identity(spec),'scores':[1 if 'relevant' in x else -1 for x in cmd['items']]}
    monkeypatch.setattr('alie.knowledge_cli.worker',score)
    cases=[{'id':'case','query':'search','relevant_locators':['target']}]
    report=evaluate(t,cases,['knowledge_search','reranked_search'],1);assert report['modes']['reranked_search']['recall_at_k']==1 and report['modes']['reranked_search']['mrr_at_k']==1
    monkeypatch.setattr('alie.knowledge_cli.worker',lambda *a:{'model':reranker_identity(spec),'scores':[float('nan'),0]})
    with pytest.raises(ContractError,match='scores'):t.call('reranked_search',{'query':'search','k':1})


def test_managed_agent_resource_busy_does_not_become_unknown(tmp_path):
    from test_agent_memory import config
    from alie.agent_store import AgentStore
    from alie.agent_client import run,ResourceRejected
    a=AgentStore(tmp_path/'agent');s=a.create('w','a',config());s=a.append_user('w','a',s['revision'],'lookup')
    def busy(*args):raise ResourceRejected('proven not dispatched')
    with pytest.raises(ResourceRejected):run(a,'w','a',s['revision'],8090,'x'*40,busy)
    s=a.get('w','a');assert s['status']=='READY' and s['operation'] is None


def test_consolidated_desktop_acceptance_real_http(tmp_path,upstream):
    import socket,uvicorn
    from test_lab import KEY
    from test_m4 import dual_scenario
    from alie.lab_service import create_app
    from alie.desktop_acceptance import collect
    async def check(c,l,svc,s):
        sock=socket.socket();sock.bind(('127.0.0.1',0));sock.listen(16);port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(create_app(svc,KEY),log_level='critical',access_log=False,lifespan='off',ws='none'))
        task=asyncio.create_task(server.serve(sockets=[sock]))
        try:
            for _ in range(100):
                if server.started:break
                await asyncio.sleep(.02)
            assert server.started
            result=await asyncio.to_thread(collect,port,KEY,tmp_path/'acceptance',True,0,(),True)
            assert result['completed'],result
            assert [r['status'] for r in result['stages']]==['passed']*4
            assert not result['production_approved'] and svc.switches>=2
            assert json.loads((tmp_path/'acceptance/summary.json').read_text())==result
        finally:
            server.should_exit=True;await asyncio.wait_for(task,5);sock.close()
    dual_scenario(tmp_path,upstream,check)


def test_compression_review_detects_lost_constraint():
    from alie.compression_review import review
    from alie.common import digest
    source={'a':{'role':'user','content':'Keep port 8090; do not delete records.'}}
    h=digest(source);plan={'source':source,'source_hash':h}
    summary={'facts':[{'text':'Keep port 8090','sources':['a']}],'decisions':[],'open_tasks':[],'risks':[],'omitted':[]}
    req=[{'source':'a','literal':'8090'},{'source':'a','literal':'do not delete records'}]
    result=review(plan,h,summary,req)
    assert result['literal_coverage']==.5 and not result['application_authorized']
    with pytest.raises(ContractError,match='stale'):review(plan,'0'*64,summary,req)
    with pytest.raises(ContractError,match='not present'):review(plan,h,summary,[{'source':'a','literal':'made up'}])


def test_pinned_retrieval_assets_verify_remote_metadata(tmp_path,monkeypatch):
    import hashlib
    from types import SimpleNamespace as S
    from alie import knowledge_assets as ka
    rev='a'*40;remote=tmp_path/'remote';remote.mkdir();root=tmp_path/'assets';manifest=tmp_path/'manifest.json'
    files={'model_optimized.onnx':b'fixture model','tokenizer.json':b'{}','tokenizer_config.json':b'{}'}
    siblings=[]
    for name,data in files.items():
        (remote/name).write_bytes(data)
        siblings.append(S(rfilename=name,size=len(data),lfs=S(sha256=hashlib.sha256(data).hexdigest()) if name.endswith('.onnx') else None,blob_id=hashlib.sha1(f'blob {len(data)}\0'.encode()+data).hexdigest()))
    monkeypatch.setattr(ka.importlib.metadata,'version',lambda _: '0.9.1')
    def info(**kw):
        assert kw['revision']==rev and kw['token']==False
        return S(sha=rev,siblings=siblings)
    def fetch(**kw):
        assert kw['revision']==rev and kw['token']==False
        return remote/kw['filename']
    result=ka.prepare('embedding',rev,root,manifest,(info,fetch));assert result['bytes']==sum(map(len,files.values()))
    ka.prepare('embedding',rev,root,manifest,(info,lambda **kw:pytest.fail('cached verified files should be reused')))
    (root/'tokenizer.json').write_bytes(b'[]')
    with pytest.raises(ContractError,match='Git hash'):ka.prepare('embedding',rev,root,manifest,(info,fetch))
