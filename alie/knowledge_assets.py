"""Download only explicitly reviewed revision-pinned retrieval model assets; never execute model code."""
import argparse
import hashlib
import importlib.metadata
import json
import os
import tempfile
import shutil
from pathlib import Path
from .common import ContractError, require_sha, reject_link, safe_relative, sha256_file, canonical, atomic_write

CANDIDATES={
    'embedding':('BAAI/bge-small-en-v1.5','Qdrant/bge-small-en-v1.5-onnx-Q','model_optimized.onnx'),
    'reranker':('Xenova/ms-marco-MiniLM-L-6-v2','Xenova/ms-marco-MiniLM-L-6-v2','onnx/model.onnx'),
}
REQUIRED=('tokenizer.json','tokenizer_config.json')
OPTIONAL=('config.json','special_tokens_map.json','vocab.txt')


def prepare(candidate,revision,root,manifest,api=None):
    require_sha(revision,40)
    if candidate not in CANDIDATES:raise ContractError('unknown retrieval candidate')
    model,repo,model_file=CANDIDATES[candidate]
    root=Path(root).absolute();manifest=Path(manifest).absolute()
    for p in (root,*root.parents,manifest,*manifest.parents):reject_link(p)
    if manifest.is_relative_to(root):raise ContractError('manifest must be outside model artifact directory')
    if api is None:
        from huggingface_hub import HfApi,hf_hub_download
        api=(HfApi(endpoint='https://huggingface.co').model_info,hf_hub_download)
    info,download=api
    version=importlib.metadata.version('fastembed')
    metadata=info(repo_id=repo,revision=revision,files_metadata=True,token=False,timeout=15)
    if metadata.sha!=revision:raise ContractError('retrieval model revision mismatch')
    siblings={f.rfilename:f for f in metadata.siblings}
    wanted=[model_file,*REQUIRED,*[f for f in OPTIONAL if f in siblings]]
    if any(f not in siblings for f in wanted):raise ContractError('required retrieval model assets missing')
    root.mkdir(parents=True,exist_ok=True,mode=0o700)
    existing=set()
    for p in root.rglob('*'):
        reject_link(p)
        if p.is_file():
            if p.stat().st_nlink!=1:raise ContractError('aliased retrieval asset')
            existing.add(p.relative_to(root).as_posix())
        elif not p.is_dir():raise ContractError('nonregular asset')
    if not existing<=set(wanted):raise ContractError('unexpected retrieval model files')
    total=0;missing=0
    for f in wanted:
        m=siblings[f]
        if type(m.size) is not int or m.size<=0:raise ContractError('missing asset size metadata')
        total+=m.size
        if f not in existing:missing+=m.size
    if total>512*1024**2 or shutil.disk_usage(root).free<missing+1024**3:raise ContractError('retrieval model storage limit')
    def verify(path,f):
        m=siblings[f]
        if path.stat().st_size!=m.size:raise ContractError('retrieval asset size mismatch')
        if m.lfs is not None:
            expected=require_sha(m.lfs.sha256)
            if sha256_file(path)!=expected:raise ContractError('retrieval asset LFS hash mismatch')
        else:
            expected=require_sha(m.blob_id,40);h=hashlib.sha1(f'blob {m.size}\0'.encode())
            with path.open('rb') as stream:
                for part in iter(lambda:stream.read(1024*1024),b''):h.update(part)
            if h.hexdigest()!=expected:raise ContractError('retrieval asset Git hash mismatch')
        return sha256_file(path)
    # Validate existing files before downloading any other file. No overwrite of bad bytes.
    hashes={f:verify(safe_relative(root,f),f) for f in sorted(existing)}
    for f in wanted:
        if f in hashes:continue
        cached=Path(download(repo_id=repo,filename=f,revision=revision,token=False,endpoint='https://huggingface.co'))
        hashes[f]=verify(cached,f)
        dest=safe_relative(root,f);dest.parent.mkdir(parents=True,exist_ok=True)
        # Stage outside the inventoried model root. A killed process may leave a
        # staging file, but cannot publish partial bytes or poison the next install.
        fd,tmp=tempfile.mkstemp(prefix='.alie-model-',dir=root.parent)
        tmp=Path(tmp)
        try:
            with os.fdopen(fd,'wb') as out,cached.open('rb') as src:
                shutil.copyfileobj(src,out,1024*1024);out.flush();os.fsync(out.fileno())
            if verify(tmp,f)!=hashes[f]:raise ContractError('retrieval model copy failed verification')
            # Atomic no-overwrite publication on local NTFS / POSIX filesystems.
            os.link(tmp,dest)
        finally:tmp.unlink(missing_ok=True)
    data={'root':str(root),'files':hashes,'package_version':version,'model':model}
    if manifest.exists():
        from .common import read_json
        if read_json(manifest)!=data:raise ContractError('existing embedding manifest differs; use new path')
    else:atomic_write(manifest,canonical(data))
    return {'candidate':candidate,'repo':repo,'revision':revision,'manifest':str(manifest),'bytes':total,'production_approved':False}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--candidate',choices=CANDIDATES,required=True);p.add_argument('--revision',required=True);p.add_argument('--root',type=Path,required=True);p.add_argument('--manifest',type=Path,required=True);p.add_argument('--reviewed-model',action='store_true',required=True);a=p.parse_args(argv)
    try:print(json.dumps(prepare(a.candidate,a.revision,a.root,a.manifest),indent=2));return 0
    except Exception as e:print(json.dumps({'completed':False,'error':str(e) if isinstance(e,ContractError) else type(e).__name__}));return 1

if __name__=='__main__':raise SystemExit(main())
