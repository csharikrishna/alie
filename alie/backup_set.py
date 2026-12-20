"""Offline multi-database recovery bundle; does not restore or activate inference leases.
Operator must quiesce all writers before taking the set. No global transactional
snapshot is asserted across independent SQLite databases.
"""
import hashlib
import os
import tempfile
from pathlib import Path
from .common import ContractError, atomic_write, canonical, digest, safe_relative, require_sha, sha256_file, reject_link, portable_parts
from .profiles import exact, integer
from .state_backup import snapshot_state, verify_state
from .db_scope import check_path
from .knowledge_cli import read_json_bounded
import sqlite3
from contextlib import closing


def create_set(destination, entries, *, offline_reviewed=False):
    if offline_reviewed is not True:raise ContractError('explicit offline quiescence review required')
    if not isinstance(entries,list) or not 1<=len(entries)<=16:raise ContractError('invalid recovery set size')
    destination=Path(destination).absolute()
    for p in (destination,*destination.parents):reject_link(p)
    if destination.exists():raise ContractError('new recovery set destination required')
    paths=[];names=set();sources=set()
    for e in entries:
        exact(e,('name','domain','source'))
        import re
        if not isinstance(e['name'],str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,48}',e['name']) or e['name'].casefold() in names:raise ContractError('invalid or duplicate recovery entry name')
        portable_parts(e['name']+'.sqlite')
        if e['domain'] not in ('agent','knowledge'):raise ContractError('unsupported recovery domain')
        p=Path(e['source']).absolute();check_path(p)
        if not p.is_file() or p in sources:raise ContractError('missing or duplicate recovery source')
        names.add(e['name'].casefold());sources.add(p);paths.append((e,p))
    destination.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with tempfile.TemporaryDirectory(prefix='.alie-set-',dir=destination.parent) as tmp:
        stage=Path(tmp)/'bundle';stage.mkdir(mode=0o700)
        records=[]
        for e,p in paths:
            name=e['name']+'.sqlite'
            result=snapshot_state(p,stage/name,e['domain'])
            records.append({'path':name,'domain':e['domain'],'bytes':result['bytes'],'sha256':result['sha256']})
        manifest={'schema':1,'entries':records,'offline_reviewed':True,'cross_database_atomic':False,'runtime_start_authorized':False,'production_approved':False}
        manifest_bytes=canonical(manifest)
        manifest_sha=hashlib.sha256(manifest_bytes).hexdigest()
        atomic_write(stage/'bundle.json',manifest_bytes)
        expected_names={'bundle.json',*(r['path'].casefold() for r in records)}
        actual=list(stage.iterdir())
        if len(actual)!=len(expected_names) or {p.name.casefold() for p in actual}!=expected_names:raise ContractError('unexpected recovery artifact')
        if destination.exists():raise ContractError('recovery destination appeared')
        os.rename(stage,destination)
    return {'manifest_sha256':manifest_sha,'manifest':manifest}


def _verify_set(root, expected):
    require_sha(expected);root=Path(root).absolute()
    manifest_path=safe_relative(root,'bundle.json');check_path(manifest_path)
    manifest=read_json_bounded(manifest_path,32768)
    exact(manifest,('schema','entries','offline_reviewed','cross_database_atomic','runtime_start_authorized','production_approved'))
    if digest(manifest)!=expected or type(manifest['schema']) is not int or manifest['schema']!=1 or manifest['offline_reviewed'] is not True or any(manifest[k] is not False for k in ('cross_database_atomic','runtime_start_authorized','production_approved')):raise ContractError('recovery manifest identity mismatch')
    if not isinstance(manifest['entries'],list) or not 1<=len(manifest['entries'])<=16:raise ContractError('invalid recovery inventory')
    seen={'bundle.json'}
    for e in manifest['entries']:
        exact(e,('path','domain','bytes','sha256'));require_sha(e['sha256']);integer(e['bytes'],1,1024**3)
        if not isinstance(e['path'],str) or '/' in e['path'] or not e['path'].endswith('.sqlite') or e['path'].casefold() in seen:raise ContractError('invalid recovery inventory path')
        path=safe_relative(root,e['path']);check_path(path)
        if not path.is_file() or path.stat().st_size!=e['bytes'] or sha256_file(path)!=e['sha256']:raise ContractError('recovery artifact mismatch')
        with closing(sqlite3.connect(path.as_uri()+'?mode=ro&immutable=1',uri=True)) as db:
            verify_state(db,e['domain'])
        seen.add(e['path'].casefold())
    actual=list(root.iterdir())
    if len(actual)!=len(seen) or {p.name.casefold() for p in actual}!=seen:raise ContractError('unexpected recovery artifact')
    return {'verified':True,'manifest_sha256':expected,'entries':len(manifest['entries']),'runtime_start_authorized':False,'production_approved':False}, manifest


def verify_set(root, expected):
    return _verify_set(root, expected)[0]


def restore_set(root, destination, expected, *, offline_reviewed=False):
    """Copy an independently verified set to a NEW path; never activate state."""
    if offline_reviewed is not True:raise ContractError('explicit offline restoration review required')
    import shutil
    root=Path(root).absolute();destination=Path(destination).absolute()
    for p in (destination,*destination.parents):reject_link(p)
    if destination.exists() or destination.is_relative_to(root):raise ContractError('new independent recovery destination required')
    _, manifest=_verify_set(root,expected)
    destination.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with tempfile.TemporaryDirectory(prefix='.alie-restore-',dir=destination.parent) as tmp:
        stage=Path(tmp)/'bundle';stage.mkdir(mode=0o700)
        seen={'bundle.json'}
        for e in manifest['entries']:
            src=safe_relative(root,e['path']);dst=safe_relative(stage,e['path'])
            with src.open('rb') as i, dst.open('xb') as o:
                shutil.copyfileobj(i,o,1024**2);o.flush();os.fsync(o.fileno())
            os.chmod(dst,0o600)
            if dst.stat().st_size!=e['bytes'] or sha256_file(dst)!=e['sha256']:raise ContractError('restored recovery artifact mismatch')
            seen.add(e['path'].casefold())
        atomic_write(stage/'bundle.json',canonical(manifest))
        actual=list(stage.iterdir())
        if len(actual)!=len(seen) or {p.name.casefold() for p in actual}!=seen:raise ContractError('unexpected recovery artifact')
        if destination.exists():raise ContractError('restore destination appeared')
        os.rename(stage,destination)
    return {'restored':True,'manifest_sha256':expected,'entries':len(manifest['entries']),'runtime_start_authorized':False,'production_approved':False}
