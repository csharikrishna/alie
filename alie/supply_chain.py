"""Local dependency evidence and detached standard Ed25519 release verification.
No key creation, signature generation, network requests or vulnerability claims.
"""
from importlib import metadata
from pathlib import Path
import hashlib
import tomllib
from .common import ContractError, canonical, digest, require_sha, safe_relative, sha256_file, reject_link
from .knowledge_cli import read_json_bounded


def inventory(repo, extras=()):
    """CycloneDX 1.5 JSON for the currently installed declared dependency closure.

    Missing, incompatible and native components are separately listed; this is
    not a lockfile and does not assert an exhaustive binary dependency graph.
    """
    try:
        from packaging.requirements import Requirement
        from packaging.utils import canonicalize_name
        from packaging.markers import default_environment
    except ImportError as e:raise ContractError('optional packaging inventory dependency not installed') from e
    repo=Path(repo).absolute()
    project=tomllib.loads(safe_relative(repo,'pyproject.toml').read_text(encoding='utf-8'))['project']
    optional=project.get('optional-dependencies',{})
    if any(e not in optional for e in extras):raise ContractError('unknown dependency extra')
    reqs=[(r,'') for r in project['dependencies']]+[(r,e) for e in sorted(set(extras)) for r in optional[e]]
    root_ref='application:'+project['name']+'@'+project['version']
    pending=[(root_ref,Requirement(r),e) for r,e in reqs]
    components={};edges={root_ref:set()};seen=set();issues=[]
    env=default_environment()
    while pending:
        parent,req,extra=pending.pop()
        if req.marker and not req.marker.evaluate({**env,'extra':extra}):continue
        name=canonicalize_name(req.name)
        try:dist=metadata.distribution(name)
        except metadata.PackageNotFoundError:
            issues.append({'parent':parent,'requirement':str(req),'status':'missing'});continue
        version=dist.version;ref='pkg:pypi/'+name+'@'+version
        edges.setdefault(parent,set()).add(ref);edges.setdefault(ref,set())
        if req.specifier and not req.specifier.contains(version,prereleases=True):
            issues.append({'parent':parent,'requirement':str(req),'installed':version,'status':'incompatible'})
        if ref not in components:
            comp={'type':'library','name':name,'version':version,'bom-ref':ref,'purl':ref}
            license_expr=dist.metadata.get('License-Expression')
            if license_expr:comp['licenses']=[{'expression':license_expr}]
            components[ref]=comp
        for selected in ('',*sorted(req.extras)):
            key=(ref,selected)
            if key in seen:continue
            seen.add(key)
            for dependency in dist.requires or []:pending.append((ref,Requirement(dependency),selected))
        if len(seen)>4096:raise ContractError('dependency graph exceeds inventory bound')
    for name in ('upstream-core.zip','knowledge-vec-source.zip'):
        p=safe_relative(repo,name)
        if p.is_file():
            ref='file:'+name
            components[ref]={'type':'file','name':name,'bom-ref':ref,'hashes':[{'alg':'SHA-256','content':sha256_file(p)}]}
            edges[root_ref].add(ref);edges[ref]=set()
    # CycloneDX extension data represented as namespaced properties.
    properties=[{'name':'alie:scope','value':'installed Python dependency closure for selected extras plus bundled source archives'},
                {'name':'alie:unresolved','value':canonical(issues).decode()},
                {'name':'alie:extras','value':','.join(sorted(set(extras)))},
                {'name':'alie:vulnerability_scan','value':'not executed'},
                {'name':'alie:native_binary_coverage','value':'not resolved'}]
    return {'bomFormat':'CycloneDX','specVersion':'1.5','version':1,
            'metadata':{'component':{'type':'application','name':project['name'],'version':project['version'],'bom-ref':root_ref},'properties':properties},
            'components':[components[k] for k in sorted(components)],
            'dependencies':[{'ref':k,'dependsOn':sorted(v)} for k,v in sorted(edges.items())]}


def _read(path,size):
    path=Path(path).absolute()
    for p in (path,*path.parents):reject_link(p)
    if not path.is_file() or path.stat().st_nlink!=1:raise ContractError('missing or aliased signature input')
    with path.open('rb') as f:data=f.read(size+1)
    if len(data)>size:raise ContractError('signature input too large')
    return data


def verify_signed_release(source, manifest_path, signature_path, public_key_path, trusted_key_sha256):
    """The trusted digest identifies the exact raw 32-byte public key, supplied
    independently of the release. Signatures are raw 64-byte Ed25519 over the
    canonical JSON manifest, not the archive. Caller retains trust/revocation.
    """
    from .m5_release import verify_clean
    require_sha(trusted_key_sha256)
    key=_read(public_key_path,32);sig=_read(signature_path,64)
    if len(key)!=32 or len(sig)!=64 or hashlib.sha256(key).hexdigest()!=trusted_key_sha256:
        raise ContractError('untrusted key or malformed Ed25519 signature')
    manifest=read_json_bounded(manifest_path,1024**2)
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
        from cryptography.exceptions import InvalidSignature
    except ImportError as e:raise ContractError('optional cryptography verifier is not installed') from e
    try:Ed25519PublicKey.from_public_bytes(key).verify(sig,canonical(manifest))
    except (InvalidSignature,ValueError) as e:raise ContractError('release signature verification failed') from e
    rid=verify_clean(source,manifest,digest(manifest))
    return {'schema':1,'release_id':rid,'signature_verified':True,'key_sha256':trusted_key_sha256,'production_approved':False,'runtime_start_authorized':False}
