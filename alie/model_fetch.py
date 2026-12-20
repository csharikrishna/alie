"""Revision-pinned, opt-in artifact acquisition. Never load repository code."""
from pathlib import Path
import os
import shutil
from .architect import candidate
from .configure import WORKER_SOURCE,WORKER_REVISION,WORKER_BYTES,WORKER_HASH
from .common import ContractError,safe_relative,reject_link
from .artifacts import verify_artifacts


def model_record(name):
    if name=='worker':
        return {'source':WORKER_SOURCE,'revision':WORKER_REVISION,'quantization':'Q6_K','files':[{'path':'Ornith-1.5-9B-Q6_K.gguf','bytes':WORKER_BYTES,'sha256':WORKER_HASH}]}
    from .hardware_profiles import LIGHT_MODEL,LIGHT_RECORD
    if name==LIGHT_MODEL:
        import copy
        return copy.deepcopy(LIGHT_RECORD)
    return candidate(name)


def fetch_model(name,root,download=False,api=None):
    data=model_record(name);root=Path(root).absolute()
    if type(download) is not bool:raise ContractError('invalid download policy')
    for part in (root,*root.parents):reject_link(part)
    for item in data['files']:safe_relative(root,item['path'])
    if download:
        from .resource_gate import ResourceGate
        with ResourceGate(safe_relative(root,'.model-download.lock')):
            return _fetch(data,name,root,True,api)
    return _fetch(data,name,root,False,api)


def _fetch(data,name,root,download,api):
    def result(pointer,cached):
        return {'candidate':name,'revision':data['revision'],'pointer_verified':pointer,
                'download_verified':download,'cached':cached,'files':data['files'],'production_approved':False}
    if download:
        # Reject local corruption before any network work; complete verified bytes
        # already establish the pinned artifact identity without a pointer request.
        for x in data['files']:
            if safe_relative(root,x['path']).exists():verify_artifacts(root,[x],gguf=False)
        if all(safe_relative(root,x['path']).is_file() for x in data['files']):
            verify_artifacts(root,data['files'],gguf=True)
            return result(False,True)
    if api is None:
        from huggingface_hub import hf_hub_url,get_hf_file_metadata,hf_hub_download
        api=(hf_hub_url,get_hf_file_metadata,hf_hub_download)
    url,metadata,get=api;repo=data['source'].removeprefix('https://huggingface.co/')
    for x in data['files']:
        m=metadata(url(repo_id=repo,filename=x['path'],revision=data['revision'],endpoint='https://huggingface.co'),token=False,timeout=15)
        if m.commit_hash!=data['revision'] or m.size!=x['bytes'] or m.etag.strip('"')!=x['sha256']:raise ContractError('revision pointer mismatch; do not download')
    if download:
        stage=safe_relative(root,'.model-downloads/'+name+'-'+data['revision'])
        stage.mkdir(parents=True,exist_ok=True)
        missing=0
        for x in data['files']:
            if safe_relative(root,x['path']).exists():continue
            staged=safe_relative(stage,x['path'])
            if staged.exists():verify_artifacts(stage,[x],gguf=False)
            else:missing+=x['bytes']
        if shutil.disk_usage(root).free<missing+2*1024**3:raise ContractError('insufficient disk headroom')
        for x in data['files']:
            dest=safe_relative(root,x['path'])
            if dest.exists():continue
            staged=safe_relative(stage,x['path'])
            if not staged.exists():
                p=Path(get(repo_id=repo,filename=x['path'],revision=data['revision'],local_dir=stage,token=False,endpoint='https://huggingface.co')).absolute()
                for part in (p,*p.parents):reject_link(part)
                if p!=staged:raise ContractError('download path mismatch')
            verify_artifacts(stage,[x],gguf=False)
            with staged.open('rb') as f:
                if staged.suffix.lower()!='.gguf' or f.read(4)!=b'GGUF':raise ContractError('not GGUF')
            # Same filesystem rename under the cooperating download lock. A killed
            # transfer leaves only staging data, never a partial final model.
            if dest.exists():raise ContractError('model destination appeared')
            dest.parent.mkdir(parents=True,exist_ok=True)
            os.replace(staged,dest)
        verify_artifacts(root,data['files'],gguf=True)
    return result(True,False)
