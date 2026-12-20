"""Offline installation recovery evidence + verified database snapshots.

Restore is a detached recovery bundle, never an installed runtime. Model bytes,
secrets, process leases and arbitrary files are deliberately excluded.
"""
import hashlib
import os
from pathlib import Path
import tempfile
from .common import ContractError, atomic_write, canonical, digest, require_sha, safe_relative, reject_link, sha256_file
from .profiles import exact, integer
from .knowledge_cli import read_json_bounded
from .install import setup_lock, _previous_receipt, installed_manifest, make_manifest
from .backup_set import create_set, verify_set, restore_set
from .lifecycle import read_state, live
from .architect import CATALOG

MAX_METADATA=1024**2
PROFILE_FILE="reviewed.worker.profile.json"
SETTINGS_FILE="reviewed.worker.settings.json"


def _reviewed_profile(receipt,manifest,profile,settings=None):
    from .profiles import Profile,PHASES
    from .worker_tuning import validate_worker_settings
    from .lab_deploy import trial_profile
    p=Profile.parse(profile)
    if p.alias!="local-worker":raise ContractError("reviewed worker profile required")
    settings=validate_worker_settings(settings) if settings is not None else None
    host=receipt["stages"]["host"]["host_hash"]
    require_sha(host)
    expected=trial_profile(manifest,p.context,settings,None,host,p.record["peaks"],p.output)
    if p.id!=Profile.parse(expected).id or any(p.peak(phase)[r]<=0 for phase in PHASES for r in ("ram","vram","commit")):
        raise ContractError("reviewed profile differs from saved runtime, host or settings")
    return p.record,settings



def _metadata_names(receipt):
    names={'install.json','worker.manifest.json'}
    if receipt.get('architect_manifest'):
        name=Path(receipt['architect_manifest']).name
        if name.removesuffix('.manifest.json') not in CATALOG or not name.endswith('.manifest.json'):raise ContractError('invalid architect metadata identity')
        names.add(name)
    return names


def _verify_metadata(root,records):
    if not isinstance(records,list) or not 2<=len(records)<=6:raise ContractError('invalid installation metadata inventory')
    names=set()
    for row in records:
        exact(row,('path','bytes','sha256'));integer(row['bytes'],1,MAX_METADATA);require_sha(row['sha256'])
        if not isinstance(row['path'],str) or '/' in row['path'] or row['path'] in names:raise ContractError('invalid installation metadata path')
        p=safe_relative(root,row['path'])
        if not p.is_file() or p.stat().st_nlink!=1 or p.stat().st_size!=row['bytes'] or sha256_file(p)!=row['sha256']:raise ContractError('installation metadata mismatch')
        names.add(row['path'])
    r=read_json_bounded(safe_relative(root,'install.json'),MAX_METADATA)
    if not isinstance(r,dict) or type(r.get('schema')) is not int or r['schema']!=1 or r.get('status')!='installed_unqualified' or r.get('runtime_start_authorized') is not False or r.get('production_approved') is not False:raise ContractError('invalid saved installation receipt')
    required=_metadata_names(r)
    optional={'lifecycle.json',PROFILE_FILE,SETTINGS_FILE}
    if not required<=names or names-required-optional or SETTINGS_FILE in names and PROFILE_FILE not in names:raise ContractError('unexpected installation metadata')
    groups=r.get('stages',{}).get('native_builds',{})
    if not isinstance(groups.get('runtime_files'),list) or not isinstance(groups.get('swap_files'),list):raise ContractError('missing saved native inventory')
    for name in required-{'install.json'}:
        manifest=read_json_bounded(safe_relative(root,name),MAX_METADATA)
        model=name.removesuffix('.manifest.json')
        if model=='worker':
            from .hardware_profiles import LIGHT_MODEL
            model=r.get('worker_model','worker')
            if model not in ('worker',LIGHT_MODEL):raise ContractError('unsupported saved worker identity')
        if manifest!=make_manifest(model,groups['runtime_files'],groups['swap_files']):raise ContractError('saved runtime manifest differs from receipt')
    if PROFILE_FILE in names:
        _reviewed_profile(r,read_json_bounded(root/'worker.manifest.json',MAX_METADATA),read_json_bounded(root/PROFILE_FILE,16384),read_json_bounded(root/SETTINGS_FILE,16384) if SETTINGS_FILE in names else None)
    if {p.name for p in root.iterdir()}!=names:raise ContractError('unexpected installation metadata file')
    if 'lifecycle.json' in names:
        state=read_state(root)
        if not state or state['state']!='stopped':raise ContractError('only stopped lifecycle evidence is supported')
    return names


def verify_installation(root,expected):
    require_sha(expected);root=Path(root).absolute()
    p=safe_relative(root,'installation-backup.json')
    if not p.is_file() or p.stat().st_nlink!=1:raise ContractError('invalid installation backup manifest')
    m=read_json_bounded(p,32768)
    exact(m,('schema','metadata','database_set_sha256','offline_reviewed','runtime_start_authorized','production_approved'))
    if type(m['schema']) is not int or m['schema']!=1 or digest(m)!=expected or m['offline_reviewed'] is not True or m['runtime_start_authorized'] is not False or m['production_approved'] is not False:raise ContractError('installation backup identity mismatch')
    if {p.name for p in root.iterdir()}!={'installation-backup.json','metadata','databases'}:raise ContractError('unexpected installation backup file')
    _verify_metadata(safe_relative(root,'metadata'),m['metadata'])
    verify_set(safe_relative(root,'databases'),m['database_set_sha256'])
    return m


def backup_installation(work,destination,entries,*,offline_reviewed=False,profile=None,worker_settings=None):
    if offline_reviewed is not True:raise ContractError('explicit offline quiescence review required')
    if worker_settings is not None and profile is None:raise ContractError('reviewed profile required with worker settings')
    work,destination=Path(work).absolute(),Path(destination).absolute()
    for p in (destination,*destination.parents):reject_link(p)
    if not work.is_dir() or destination.exists() or destination.is_relative_to(work):raise ContractError('existing installation and independent new destination required')
    with setup_lock(work):
        r=_previous_receipt(work)
        if not r or r['status']!='installed_unqualified' or safe_relative(work,'bootstrap.pending').exists():raise ContractError('completed installation required')
        state=read_state(work)
        if state and (state['state']!='stopped' or live(state)):raise ContractError('managed lifecycle must be stopped and quiescent')
        names=_metadata_names(r)
        manifests={}
        for name in names-{'install.json'}:
            model_key=name.removesuffix('.manifest.json')
            manifests[model_key]=installed_manifest(work,model_key,r)
        if state:names.add('lifecycle.json')
        extra={}
        if profile is not None:
            p,settings=_reviewed_profile(r,manifests['worker'],read_json_bounded(profile,16384),read_json_bounded(worker_settings,16384) if worker_settings is not None else None)
            extra[PROFILE_FILE]=p
            if settings is not None:extra[SETTINGS_FILE]=settings
        destination.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        with tempfile.TemporaryDirectory(prefix='.alie-install-backup-',dir=destination.parent) as tmp:
            stage=Path(tmp)/'bundle';stage.mkdir(mode=0o700);metadata=stage/'metadata';metadata.mkdir(mode=0o700)
            records=[]
            for name in sorted(names):
                src=safe_relative(work,name)
                if not src.is_file() or src.stat().st_nlink!=1 or not 1<=src.stat().st_size<=MAX_METADATA:raise ContractError('invalid installation metadata source')
                data=src.read_bytes();dst=safe_relative(metadata,name);atomic_write(dst,data)
                records.append({'path':name,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
            for name,value in sorted(extra.items()):
                data=canonical(value);dst=safe_relative(metadata,name);atomic_write(dst,data)
                records.append({'path':name,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()})
            db=create_set(stage/'databases',entries,offline_reviewed=True)
            m={'schema':1,'metadata':records,'database_set_sha256':db['manifest_sha256'],'offline_reviewed':True,'runtime_start_authorized':False,'production_approved':False}
            manifest_bytes=canonical(m);expected=hashlib.sha256(manifest_bytes).hexdigest()
            atomic_write(stage/'installation-backup.json',manifest_bytes)
            if {p.name for p in stage.iterdir()}!={'installation-backup.json','metadata','databases'}:raise ContractError('unexpected installation backup file')
            if destination.exists():raise ContractError('installation backup destination appeared')
            os.rename(stage,destination)
    return {'manifest_sha256':expected,'runtime_start_authorized':False,'production_approved':False}


def restore_installation(root,destination,expected,*,offline_reviewed=False):
    if offline_reviewed is not True:raise ContractError('explicit offline restoration review required')
    root,destination=Path(root).absolute(),Path(destination).absolute()
    for p in (destination,*destination.parents):reject_link(p)
    if destination.exists() or destination.is_relative_to(root):raise ContractError('new independent recovery destination required')
    m=verify_installation(root,expected)
    destination.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
    with tempfile.TemporaryDirectory(prefix='.alie-install-restore-',dir=destination.parent) as tmp:
        stage=Path(tmp)/'bundle';stage.mkdir(mode=0o700);metadata=stage/'metadata';metadata.mkdir(mode=0o700)
        for row in m['metadata']:
            src=safe_relative(root,'metadata/'+row['path']);dst=safe_relative(metadata,row['path'])
            data=src.read_bytes();atomic_write(dst,data)
            if dst.stat().st_size!=row['bytes'] or sha256_file(dst)!=row['sha256']:raise ContractError('restored installation metadata mismatch')
        restore_set(root/'databases',stage/'databases',m['database_set_sha256'],offline_reviewed=True)
        atomic_write(stage/'installation-backup.json',canonical(m))
        if {p.name for p in stage.iterdir()}!={'installation-backup.json','metadata','databases'}:raise ContractError('unexpected installation backup file')
        if destination.exists():raise ContractError('installation recovery destination appeared')
        os.rename(stage,destination)
    return {'restored':True,'detached_recovery_only':True,'manifest_sha256':expected,'runtime_start_authorized':False,'production_approved':False}
