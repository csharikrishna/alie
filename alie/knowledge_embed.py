"""Opt-in FastEmbed CPU adapter, local reviewed assets only, no model auto-download."""
from pathlib import Path
import importlib.metadata
import psutil
from .common import ContractError, digest, safe_relative, reject_link, sha256_file, require_sha
from .profiles import exact
from .knowledge_store import limit_int, vector, text


def verified_assets(spec,expected):
    exact(spec,('root','files','package_version','model'))
    if spec['model']!=expected:raise ContractError('unqualified retrieval model')
    if psutil.virtual_memory().available<3*1024**3:raise ContractError('insufficient physical RAM for embedding lab')
    root=Path(spec['root'])
    if not root.is_absolute():raise ContractError('absolute model root required')
    for p in [root,*root.parents]:reject_link(p)
    files=spec['files']
    if not isinstance(files,dict) or not 1<=len(files)<=64:raise ContractError('embedding file inventory limit')
    if not root.is_dir():raise ContractError("model root missing")
    actual=set();total=0
    for p in root.rglob('*'):
        reject_link(p)
        if p.is_dir():continue
        if not p.is_file() or p.stat().st_nlink!=1:raise ContractError('invalid or aliased model artifact')
        actual.add(p.relative_to(root).as_posix());total+=p.stat().st_size
        if len(actual)>64 or total>512*1024**2:raise ContractError('model artifact inventory exceeds limit')
    if actual!=set(files):raise ContractError('embedding inventory mismatch')
    for name,h in files.items():
        require_sha(h);p=safe_relative(root,name)
        if sha256_file(p)!=h:raise ContractError('embedding artifact hash mismatch')
    try:
        if importlib.metadata.version('fastembed')!=spec['package_version']:raise ContractError('FastEmbed version mismatch')
    except ImportError as e:raise ContractError('reviewed FastEmbed package unavailable') from e
    except importlib.metadata.PackageNotFoundError as e:raise ContractError('reviewed FastEmbed package unavailable') from e
    return root,files


def embedding_identity(spec):
    exact(spec,('root','files','package_version','model'))
    return digest({'files':spec['files'],'name':spec['model'],'version':spec['package_version'],'adapter':'fastembed-cpu-v1'})


def embed(spec,items,query=False):
    if not isinstance(items,list) or not 1<=len(items)<=512:raise ContractError('embedding batch limit')
    for item in items:text(item,8192,'embedding input')
    root,files=verified_assets(spec,'BAAI/bge-small-en-v1.5')
    from fastembed import TextEmbedding
    # Explicit CPU provider and no download. The model root must be operator-owned.
    model=TextEmbedding(model_name=spec['model'],threads=2,providers=['CPUExecutionProvider'],specific_model_path=str(root),local_files_only=True,enable_cpu_mem_arena=False)
    dim=limit_int(model.embedding_size,1,4096)
    result=[x.tolist() for x in (model.query_embed(items) if query else model.passage_embed(items,batch_size=8))]
    if len(result)!=len(items):raise ContractError('embedding response count mismatch')
    for v in result:vector(v,dim)
    return {'model':embedding_identity(spec),'dim':dim,'vectors':result}


def reranker_identity(spec):
    exact(spec,('root','files','package_version','model'))
    return digest({'files':spec['files'],'name':spec['model'],'version':spec['package_version'],'adapter':'fastembed-reranker-cpu-v1'})


def rerank(spec,query,items):
    import math
    text(query,2048,'rerank query')
    if not isinstance(items,list) or not 1<=len(items)<=12:raise ContractError('rerank candidate limit')
    for item in items:text(item,8192,'rerank passage')
    root,files=verified_assets(spec,'Xenova/ms-marco-MiniLM-L-6-v2')
    from fastembed.rerank.cross_encoder import TextCrossEncoder
    model=TextCrossEncoder(model_name=spec['model'],threads=2,providers=['CPUExecutionProvider'],specific_model_path=str(root),local_files_only=True,enable_cpu_mem_arena=False)
    scores=[float(x) for x in model.rerank(query,items,batch_size=4)]
    if len(scores)!=len(items) or any(not math.isfinite(x) for x in scores):raise ContractError('invalid reranker response')
    return {'model':reranker_identity(spec),'scores':scores}
