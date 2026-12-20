"""Fetch candidate pins without running upstream build scripts or model code."""
from pathlib import Path
import subprocess, re, tempfile, os
from .common import ContractError, require_sha, sha256_file, safe_relative

ALLOWED = {'llama-swap':'https://github.com/mostlygeek/llama-swap.git',
           'llama.cpp':'https://github.com/ggml-org/llama.cpp.git'}

def git(args, cwd=None):
    try:
        with tempfile.TemporaryDirectory(prefix='alie-no-hooks-') as hooks:
            return subprocess.run(['git','-c',f'core.hooksPath={hooks}','-c','protocol.file.allow=never',
                                   '-c','protocol.ext.allow=never','-c','protocol.allow=never','-c','protocol.https.allow=always',*args],
                                  cwd=cwd, check=True, text=True, capture_output=True, timeout=300,
                                  env={**os.environ,'GIT_TERMINAL_PROMPT':'0'}).stdout.strip()
    except (subprocess.SubprocessError, OSError) as e:
        raise ContractError(f'git operation failed: {args[0]}') from e

def inspect(dep, root: Path, fetch=False):
    name=dep['id']; url=dep['url']; commit=require_sha(dep['commit'],40)
    tag=dep['tag']
    if ALLOWED.get(name)!=url or (tag is not None and (not isinstance(tag,str) or not re.fullmatch(r'v[0-9.]+',tag))):
        raise ContractError('unexpected upstream')
    path=root/name
    if path.is_symlink(): raise ContractError('symlink checkout refused')
    if not path.exists():
        if not fetch: raise ContractError(f'missing checkout: {name}')
        root.mkdir(parents=True,exist_ok=True)
        if tag is not None:
            git(['clone','--no-checkout','--depth','1','--branch',tag,url,str(path)])
        else:
            # Exact untagged candidate, not a moving default branch.
            path.mkdir(exist_ok=False)
            git(['init'],path);git(['remote','add','origin',url],path)
            git(['fetch','--depth','1','origin',commit],path)
        git(['checkout','--detach',commit],path)
    if git(['remote','get-url','origin'],path)!=url: raise ContractError('origin mismatch')
    if git(['rev-parse','HEAD'],path)!=commit: raise ContractError('commit mismatch; no automatic reset')
    if git(['status','--porcelain','--untracked-files=all'],path): raise ContractError('dirty checkout')
    evidence={}
    for item in dep['audit_paths']:
        f=safe_relative(path,item)
        if not f.is_file(): raise ContractError(f'missing source audit path: {item}')
        evidence[item]=sha256_file(f)
    return {'id':name,'commit':commit,'source_files':evidence,'status':'checkout_verified_not_built'}
