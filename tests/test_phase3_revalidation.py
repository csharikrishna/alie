"""Phase 3 failure witnesses; real SQLite, Git, document parsers and bounded fixtures."""
import io
import sqlite3
import subprocess
from pathlib import Path

import pytest

from alie.common import ContractError, canonical
from alie.knowledge_cli import Tools
from alie.knowledge_store import KnowledgeStore
from alie.knowledge_repository import sync_repository
from alie.knowledge_documents import parse_document, ingest_document


def store(tmp_path):
    return KnowledgeStore(tmp_path/'knowledge.db', 'workspace')


def adaptive(s, query, k=6, budget=24000):
    return Tools(s).call('adaptive_search', {'query':query,'k':k,'budget':budget,'semantic':False})


def test_reingest_rejects_missing_chunk(tmp_path):
    s=store(tmp_path)
    args=('document','notes','Notes','relevant evidence','test')
    src=s.ingest(*args)
    with sqlite3.connect(s.path) as db:db.execute('DELETE FROM chunks WHERE source=?',(src['source_id'],))
    with pytest.raises(ContractError,match='integrity'):s.ingest(*args)


def test_reingest_rejects_corrupted_source_metadata(tmp_path):
    s=store(tmp_path);args=('document','notes','Notes','relevant evidence','test')
    src=s.ingest(*args)
    with sqlite3.connect(s.path) as db:db.execute('UPDATE sources SET title=? WHERE id=?',('tampered',src['source_id']))
    with pytest.raises(ContractError,match='integrity'):s.ingest(*args)


def test_active_chunks_rejects_incomplete_set(tmp_path):
    s=store(tmp_path);r=s.ingest('document','notes','Notes','one word '*500,'test')
    with sqlite3.connect(s.path) as db:db.execute('DELETE FROM chunks WHERE id=(SELECT id FROM chunks WHERE source=? LIMIT 1)',(r['source_id'],))
    with pytest.raises(ContractError,match='integrity'):s.active_chunks(r['source_id'])


def test_adaptive_array_budget_counts_delimiters(tmp_path):
    s=store(tmp_path);s.ingest('document','a','a','target '+'x'*900,'test')
    r=adaptive(s,'target',k=1);size=len(canonical(r['results'][0]));assert size>=1024
    r=adaptive(s,'target',k=1,budget=size)
    assert len(canonical(r['results']))<=size


def test_adaptive_deduplicates_exact_text_across_sources(tmp_path):
    s=store(tmp_path)
    for n in ('a.py','b.py'):s.ingest('code',n,n,'def connect_db():\n    return 42\n','test')
    r=adaptive(s,'connect_db')
    assert len({x['content'] for x in r['results']})==len(r['results'])


def test_adaptive_absent_identifier_does_not_return_partial_words(tmp_path):
    s=store(tmp_path);s.ingest('code','a.py','a','def connect_user():\n    return 42\n','test')
    assert adaptive(s,'connect_db')['abstain']
    assert adaptive(s,'connect user')['results']


def test_symbol_lookup_points_to_definition_on_long_line(tmp_path):
    s=store(tmp_path);body='def outer():\n'+' '*2100+'def target_symbol():\n'+' '*2104+'return 1\n'
    s.ingest('code','a.py','a',body,'test')
    hit=s.symbol_lookup('target_symbol')['results'][0]
    assert 'def target_symbol' in hit['content']


def test_relationship_points_to_call_on_long_line(tmp_path):
    s=store(tmp_path);body='def outer():\n    return ('+' '*2100+'target_symbol())\n'
    s.ingest('code','a.py','a',body,'test')
    hits=Tools(s).call('related_code',{'name':'target_symbol','k':3})['results']
    assert hits and 'target_symbol()' in hits[0]['content']


def test_duplicate_fts_rows_do_not_distort_rank_or_reingest(tmp_path):
    s=store(tmp_path);args=('document','a','a','target evidence','test');r=s.ingest(*args)
    with sqlite3.connect(s.path) as db:db.execute('INSERT INTO lexical SELECT * FROM lexical')
    with pytest.raises(ContractError,match='integrity'):s.ingest(*args)


def test_sync_unchanged_checks_chunk_integrity(tmp_path):
    s=store(tmp_path);root=tmp_path/'repo';root.mkdir()
    subprocess.run(['git','init','-q',str(root)],check=True)
    (root/'a.py').write_text('def target_symbol():\n    return 1\n')
    subprocess.run(['git','-C',str(root),'add','a.py'],check=True)
    sync_repository(s,root,'demo')
    with sqlite3.connect(s.path) as db:db.execute('DELETE FROM chunks')
    with pytest.raises(ContractError,match='integrity'):sync_repository(s,root,'demo')


def test_empty_docx_table_is_not_evidence():
    docx=pytest.importorskip('docx');d=docx.Document();d.add_table(rows=1,cols=2);b=io.BytesIO();d.save(b)
    with pytest.raises(ContractError,match='no extractable'):parse_document('.docx',b.getvalue())


def test_marker_like_document_text_is_real_evidence():
    docx=pytest.importorskip('docx');d=docx.Document();d.add_paragraph('[Page 5] actual user text');b=io.BytesIO();d.save(b)
    assert '[Page 5] actual user text' in parse_document('.docx',b.getvalue())['body']


def test_credentials_rejected_before_document_worker(tmp_path):
    s=store(tmp_path);p=tmp_path/'x.pdf';p.write_bytes(b'-----BEGIN PRIVATE KEY-----')
    def worker(*args):pytest.fail('credential-containing bytes dispatched to parser')
    with pytest.raises(ContractError,match='credential'):ingest_document(s,tmp_path,p.name,worker)


def test_symbol_lookup_handles_explicit_line_continuation(tmp_path):
    s=store(tmp_path);body='def \\\n target_symbol():\n return 1\n'
    s.ingest('code','a.py','a',body,'test')
    hit=s.symbol_lookup('target_symbol')['results'][0]
    assert 'target_symbol' in hit['content']


def test_adaptive_rejects_version_changed_between_routes(tmp_path,monkeypatch):
    s=store(tmp_path);s.ingest('code','a.py','a','def target_symbol():\n    return 1\n','test');t=Tools(s);call=t.call
    def routed(name,args):
        result=call(name,args)
        if name=='symbol_lookup':s.ingest('code','a.py','a','def target_symbol():\n    return 2\n','test')
        return result
    monkeypatch.setattr(t,'call',routed)
    with pytest.raises(ContractError,match='changed'):t.call('adaptive_search',{'query':'target_symbol','k':1,'budget':24000,'semantic':False})


def test_search_rejects_fts_content_mismatch(tmp_path):
    s=store(tmp_path);s.ingest('document','a','a','unrelated evidence','test')
    with sqlite3.connect(s.path) as db:db.execute("UPDATE lexical SET body='invented_keyword'")
    with pytest.raises(ContractError,match='integrity'):s.search('invented')


def test_vector_reuse_across_multiple_historical_versions(tmp_path):
    s=store(tmp_path);model='a'*64
    def version(body,embed):
        sid=s.ingest('code','a.py','a',body,'test')['source_id'];rows=s.active_chunks(sid)
        if embed:s.add_vectors(sid,model,2,{i:[1,0] for i,_ in rows})
        return sid,rows
    a='def first():\n    return 1\n';b='def second():\n    return 2\n';c='def third():\n    return 3\n'
    version(a,True);version(b,True);sid,rows=version(a+b+c,False)
    dim,v=s.reusable_vectors(sid,model,rows)
    assert dim==2 and len(v)==2


def test_configuration_text_ingestion_and_git_sync(tmp_path):
    s=store(tmp_path);root=tmp_path/'repo';root.mkdir()
    subprocess.run(['git','init','-q',str(root)],check=True)
    files={'settings.json':'{"pool_size":17}', 'service.yaml':'queue_limit: 23', 'run.ps1':'Write-Output "workerstart"'}
    for name,body in files.items():(root/name).write_text(body)
    subprocess.run(['git','-C',str(root),'add',*files],check=True)
    assert sync_repository(s,root,'demo')['indexed_files']==3
    assert s.search('queue_limit')['results'][0]['locator']=='repo/demo/service.yaml'
    assert s.search('workerstart',kind='code')['results']
    assert s.ingest_file(root,'settings.json')['chunks']==1


def test_uppercase_python_uses_same_parser_identity(tmp_path):
    s=store(tmp_path);(tmp_path/'EXAMPLE.PY').write_text('def foo():\n    return 1\n')
    s.ingest_file(tmp_path,'EXAMPLE.PY')
    assert s.symbol_lookup('foo')['results'][0]['parser']=='utf8-python-ast-v1'


@pytest.mark.parametrize('damage',[None,'missing_fts','orphan_fts','missing_symbol','bad_vector'])
def test_operator_index_integrity_audit(tmp_path,damage):
    from alie.knowledge_integrity import verify_index
    s=store(tmp_path);sid=s.ingest('code','a.py','a','def foo():\n    return 1\n','test')['source_id']
    s.add_vectors(sid,'a'*64,2,{i:[1,0] for i,_ in s.active_chunks(sid)})
    if damage:
        with sqlite3.connect(s.path) as db:
            if damage=='missing_fts':db.execute('DELETE FROM lexical')
            elif damage=='orphan_fts':db.execute("INSERT INTO lexical VALUES('orphan','evidence','title')")
            elif damage=='missing_symbol':db.execute('DELETE FROM symbols')
            elif damage=='bad_vector':db.execute("UPDATE embeddings SET data=zeroblob(8)")
        with pytest.raises(ContractError,match='integrity'):verify_index(s)
    else:
        assert verify_index(s)['integrity']=='verified'
        assert verify_index(s)['embedding_rows']==1


def test_exact_identifier_filter_happens_before_top_k(tmp_path):
    s=store(tmp_path)
    for i in range(8):s.ingest('document',f'n{i}',f'connect db {i}','connect db '*10,'test')
    s.ingest('document','target','notes','background '*90+' connect_db '+'background '*10,'test')
    assert adaptive(s,'connect_db',k=1)['results'][0]['locator']=='target'


@pytest.mark.parametrize('name,body',[('settings.json','{"api_key":"example_value"}'),('settings.yaml','password: example_value'),('settings.toml','client_secret = "example_value"')])
def test_sensitive_configuration_assignment_rejected(tmp_path,name,body):
    s=store(tmp_path);(tmp_path/name).write_text(body)
    with pytest.raises(ContractError,match='credential'):s.ingest_file(tmp_path,name)


def test_verify_index_cli_never_initializes_missing_database(tmp_path,capsys):
    from alie.knowledge_cli import main
    p=tmp_path/'missing.db';command=tmp_path/'verify.json';command.write_text('{"action":"verify-index"}')
    assert main(['--db',str(p),'--workspace','w','--command',str(command)])==1
    assert not p.exists()


def test_audit_connection_is_read_only(tmp_path):
    from alie.knowledge_integrity import verify_index
    from alie.common import sha256_file
    s=store(tmp_path);s.ingest('document','a','a','evidence','test');before=sha256_file(s.path)
    ro=KnowledgeStore(s.path,s.workspace,read_only=True)
    assert verify_index(ro)['integrity']=='verified'
    with pytest.raises(sqlite3.OperationalError,match='readonly'):
        with ro.connect() as db:db.execute('DELETE FROM sources')
    assert sha256_file(s.path)==before
