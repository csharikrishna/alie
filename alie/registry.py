"""Content-addressed local records. No runtime launch, network install or activation."""
from pathlib import Path
from .common import ContractError, atomic_write, canonical, digest, read_json, require_sha
from .profiles import Profile, exact
from .artifacts import verify_artifacts

KINDS=('models','runtimes','profiles','evidence')

def manifest(kind, data, root):
    if kind=='models':
        exact(data,('schema','source','revision','lineage','quantization','template_hash','tokenizer_hash','license','files','capabilities'))
        if not isinstance(data['source'],str) or not data['source'].startswith('https://huggingface.co/') or any(c in data['source'] for c in ('?','#','@','\\')):raise ContractError('model source not supported')
        require_sha(data['revision'],40)
        for k in ('template_hash','tokenizer_hash'):require_sha(data[k])
    elif kind=='runtimes':
        exact(data,('schema','name','commit','platform','build_flags','adapter_version','license','files','capabilities'))
        if data['name'] not in ('llama.cpp','tandem.cpp','RustingStrata','Betelgeuse') or data['platform']!='windows-x64':raise ContractError('unsupported runtime')
        require_sha(data['commit'],40)
        if not isinstance(data['build_flags'],list) or any(not isinstance(x,str) for x in data['build_flags']):raise ContractError('invalid build flags')
    else:raise ContractError('invalid manifest kind')
    if type(data['schema']) is not int or data['schema']!=1:raise ContractError('invalid manifest schema')
    for k in (('lineage','quantization','license') if kind=='models' else ('license','adapter_version')):
        if not isinstance(data[k],str) or not data[k].strip() or len(data[k])>512:raise ContractError('invalid metadata')
    if not isinstance(data['capabilities'],dict) or any(type(v) is not bool for v in data['capabilities'].values()):raise ContractError('invalid capabilities')
    if not isinstance(data['files'],list) or any(not isinstance(x,dict) or set(x)!= {'path','sha256','bytes'} for x in data['files']):raise ContractError('invalid artifact entries')
    verify_artifacts(root,data['files'],gguf=kind=='models')
    return digest(data)

class Registry:
    def __init__(self,root:Path):self.root=Path(root)
    def _path(self,kind,id):
        if kind not in KINDS:raise ContractError('unknown record kind')
        return self.root/kind/(require_sha(id)+'.json')
    def get(self,kind,id):
        p=self._path(kind,id)
        if not p.is_file():raise ContractError('missing registry record')
        data=read_json(p)
        if digest(data)!=id:raise ContractError('registry integrity mismatch')
        return data
    def _put(self,kind,data):
        id=digest(data);p=self._path(kind,id)
        if p.exists():self.get(kind,id)
        else:atomic_write(p,canonical(data))
        return id
    def add_manifest(self,kind,data,artifacts):
        manifest(kind,data,artifacts)
        return self._put(kind,data)
    def add_profile(self,data):
        p=Profile.parse(data)
        self.get('models',data['model_hash']);self.get('runtimes',data['runtime_hash'])
        return self._put('profiles',data)
    def add_evidence(self,report):
        from .profiles import assess
        p=Profile.parse(self.get('profiles',report['profile_id']))
        verdict=assess(p,report)
        return {'evidence_id':self._put('evidence',report),'verdict':verdict}
