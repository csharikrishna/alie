from pathlib import Path
import re
from .common import ContractError, safe_relative, require_sha, sha256_file

SHARD=re.compile(r'^(.*)-(\d{5})-of-(\d{5})\.gguf$')

def verify_artifacts(root: Path, entries: list[dict], gguf=False):
    if not entries: raise ContractError('empty artifact manifest')
    seen=set(); groups={}; totals={}; verified=[]
    for item in entries:
        p=safe_relative(root,item['path']); key=str(p).casefold()
        if key in seen: raise ContractError('duplicate artifact')
        seen.add(key)
        expected=require_sha(item['sha256'])
        size=item['bytes']
        if type(size) is not int or size<=0: raise ContractError('invalid size')
        if not p.is_file() or p.stat().st_size!=size: raise ContractError(f'missing or wrong size: {p.name}')
        if p.stat().st_nlink!=1: raise ContractError('artifact must be an unaliased regular file')
        if gguf:
            with p.open('rb') as f:
                if f.read(4)!=b'GGUF': raise ContractError('not GGUF')
            if p.suffix.lower()!='.gguf': raise ContractError('wrong artifact type')
            if m:=SHARD.match(p.name):
                prefix,i,total=m.groups(); i=int(i); total=int(total)
                base=(str(p.parent).casefold(),prefix.casefold())
                if totals.setdefault(base,total)!=total: raise ContractError('inconsistent GGUF shard totals')
                group=(*base,total)
                if not 1<=i<=total<=1024: raise ContractError('invalid shard index')
                groups.setdefault(group,set()).add(i)
        if sha256_file(p)!=expected: raise ContractError(f'hash mismatch: {p.name}')
        verified.append(p)
    for (_,_,total), indices in groups.items():
        if indices!=set(range(1,total+1)): raise ContractError('incomplete GGUF shard group')
    return verified
