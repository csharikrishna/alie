"""Read-only, operator-invoked logical index audit. Not an authenticity attestation."""
import ast
import hashlib
import math
import struct
import time
from .common import ContractError, digest, require_sha
from .knowledge_store import chunks, MAX_CHUNKS, MAX_BYTES, limit_int
from .knowledge_syntax import python_tree


def verify_index(store):
    from .resource_gate import coordinated_memory
    with coordinated_memory(),store.connect() as db:
        db.execute('BEGIN')
        return verify_index_connection(store, db)


def verify_index_connection(store, db, deadline=None):
    """Audit a caller-owned SQLite snapshot without opening another connection."""
    if [r[0] for r in db.execute('PRAGMA quick_check')]!=['ok'] or db.execute('PRAGMA foreign_key_check').fetchone() is not None:
        raise ContractError('SQLite structural integrity mismatch')
    total,raw_bytes=db.execute('SELECT count(*),coalesce(sum(length(CAST(body AS BLOB))+coalesce(length(raw),0)),0) FROM sources').fetchone()
    chunk_total=db.execute('SELECT count(*) FROM chunks').fetchone()[0]
    if total>2000 or raw_bytes>MAX_BYTES or chunk_total>MAX_CHUNKS:raise ContractError('knowledge quota integrity mismatch')
    if db.execute('SELECT 1 FROM sources WHERE workspace<>? LIMIT 1',(store.workspace,)).fetchone():raise ContractError('workspace source integrity mismatch')
    if db.execute('SELECT 1 FROM sources WHERE active=1 GROUP BY workspace,kind,locator HAVING count(*)>1 LIMIT 1').fetchone():raise ContractError('active source integrity mismatch')
    # Validate the whole active lexical inventory in one traversal, including
    # missing, orphaned or duplicate entries. No index repair or mutation.
    active=db.execute('SELECT count(*) FROM chunks c JOIN sources s ON s.id=c.source WHERE s.active=1').fetchone()[0]
    if db.execute('SELECT count(*) FROM lexical').fetchone()[0]!=active or db.execute('SELECT 1 FROM lexical l LEFT JOIN chunks c ON c.id=l.chunk LEFT JOIN sources s ON s.id=c.source WHERE c.id IS NULL OR s.active<>1 OR l.body IS NOT c.body OR l.title IS NOT s.title LIMIT 1').fetchone() or db.execute('SELECT 1 FROM lexical GROUP BY chunk HAVING count(*)<>1 LIMIT 1').fetchone():raise ContractError('lexical index integrity mismatch')
    # Stream the bounded source set; avoid loading all full source bodies together.
    for source in db.execute('SELECT * FROM sources ORDER BY id'):
        if deadline is not None and time.monotonic()>=deadline:raise ContractError('backup verification deadline')
        sid=source['id'];body=source['body'];raw=source['raw']
        sha=hashlib.sha256(body.encode()).hexdigest();raw_sha=hashlib.sha256(raw).hexdigest() if raw is not None else None
        if sha!=source['sha'] or raw_sha!=source['raw_sha'] or digest([store.workspace,source['kind'],source['locator'],source['title'],sha,raw_sha,source['parser']])!=sid:raise ContractError('source integrity mismatch')
        python=source['kind']=='code' and source['locator'].lower().endswith('.py')
        expected=[(digest([sid,a,b]),sid,a,b,l,r,t) for a,b,l,r,t in chunks(body,python)]
        if not expected:raise ContractError('empty source integrity mismatch')
        store._verify_index_rows(db,source,expected,lexical=False)
        tree=python_tree(body) if python else None
        symbols={(n.name,n.lineno,type(n).__name__) for n in ast.walk(tree) if isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef,ast.ClassDef))} if tree is not None else set()
        if symbols!={tuple(r) for r in db.execute('SELECT name,line,kind FROM symbols WHERE source=?',(sid,))}:raise ContractError('symbol index integrity mismatch')
    vectors,vector_bytes=db.execute('SELECT count(*),coalesce(sum(length(data)),0) FROM embeddings').fetchone()
    if vector_bytes>64*1024**2:raise ContractError('embedding quota integrity mismatch')
    dims={}
    for r in db.execute('SELECT model,dim,data FROM embeddings'):
        if deadline is not None and time.monotonic()>=deadline:raise ContractError('backup verification deadline')
        require_sha(r['model']);dim=limit_int(r['dim'],1,4096);data=r['data']
        if dims.setdefault(r['model'],dim)!=dim or not isinstance(data,bytes) or len(data)!=4*dim:raise ContractError('embedding dimension integrity mismatch')
        vals=struct.unpack('<'+'f'*dim,data)
        if not all(math.isfinite(x) for x in vals) or abs(math.hypot(*vals)-1)>1e-4:raise ContractError('embedding normalization integrity mismatch')
    return {'schema':1,'workspace':store.workspace,'sources':total,'chunks':chunk_total,'active_chunks':active,'embedding_rows':vectors,'integrity':'verified','notice':'Read-only logical audit at one SQLite snapshot. Does not establish live file freshness, semantic relevance or publisher authenticity.'}
