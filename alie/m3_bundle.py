"""Bind M3 advisory evidence to exact local files and registered identities.
Hashes establish content integrity, not trusted collection or physical provenance.
This is a read-only lab operation; nothing is launched or promoted.
"""
from pathlib import Path
from .architect import identity_matches, validate_settings
from .artifacts import verify_artifacts
from .common import ContractError, digest, require_sha, read_json, safe_relative
from .profiles import exact
from .m3_evidence import suite, run_result


def verify_bundle(profile, run, suite_data, bundle, root: Path):
    """Verify configuration, raw evidence and per-task output file bindings.
    A canonical JSON configuration must include `settings` and the exact runtime,
    model and host identities. Other configuration fields are allowed and hashed.
    """
    exact(bundle, ('schema','profile_id','suite_hash','configuration','files','tasks','report_file','trace_file'))
    if type(bundle['schema']) is not int or bundle['schema'] != 1:
        raise ContractError('invalid bundle schema')
    if bundle['profile_id']!=profile.id or bundle['suite_hash']!=digest(suite_data) or digest(bundle)!=run.get('evidence_bundle_hash'):
        raise ContractError('evidence bundle identity mismatch')
    tasks=suite(suite_data)
    if not isinstance(bundle['files'],list) or not 4<=len(bundle['files'])<=256:
        raise ContractError('invalid bundle file count')
    for f in bundle['files']:
        exact(f,('path','bytes','sha256'))
        require_sha(f['sha256'])
    index={f['path']:f for f in bundle['files']}
    if len(index)!=len(bundle['files']):raise ContractError('duplicate bundle path')
    def entry(name):
        if not isinstance(name,str) or name not in index:raise ContractError('evidence file missing from manifest')
        return index[name]
    conf=entry(bundle['configuration']); report=entry(bundle['report_file']); tr=entry(bundle['trace_file'])
    if len({conf['path'],report['path'],tr['path']})!=3:raise ContractError('evidence roles must be distinct')
    if report['sha256'] != run['report']['evidence_hash']:
        raise ContractError('raw report evidence hash mismatch')
    if not isinstance(bundle['tasks'],dict) or set(bundle['tasks'])!=set(tasks):
        raise ContractError('bundle task coverage mismatch')
    by_id={r['id']:r for r in run['task_results']}
    used={conf['path'],report['path'],tr['path']}
    for tid,name in bundle['tasks'].items():
        f=entry(name)
        if name in used or tid not in by_id or f['sha256']!=by_id[tid]['evidence_hash']:
            raise ContractError('task evidence reuse or mismatch')
        used.add(name)
    # Refuse excessive local reads; raw logs can be large but are hashed by streaming.
    if conf['bytes']>4*1024**2 or tr['bytes']>64*1024**2:
        raise ContractError('configuration or trace file too large')
    verify_artifacts(root,bundle['files'])
    cfg=read_json(safe_relative(root,conf['path']))
    if not isinstance(cfg,dict) or digest(cfg)!=profile.record['config_hash']:
        raise ContractError('configuration digest mismatch')
    if any(cfg.get(k)!=profile.record[k] for k in ('host_hash','runtime_hash','model_hash')) or validate_settings(cfg.get('settings'))!=run['settings']:
        raise ContractError('configuration settings or identity mismatch')
    if read_json(safe_relative(root,tr['path']))!=run['trace']:
        raise ContractError('trace differs from bound local evidence')
    result=run_result(profile,run,tasks,digest(suite_data))
    return {'bundle_hash':digest(bundle),'content_verified':True,'file_count':len(index),
            'assessment':result,'production_approved':False,'runtime_start_authorized':False}


def verify_registered_architect(registry, profile, name, model_root, runtime_root):
    profile.validate()
    if profile.alias!='local-architect':raise ContractError('architect profile required')
    if registry.get('profiles',profile.id)!=profile.record:raise ContractError('profile registry mismatch')
    model=registry.get('models',profile.record['model_hash'])
    runtime=registry.get('runtimes',profile.record['runtime_hash'])
    if not identity_matches(name,model):raise ContractError('candidate identity mismatch')
    from .registry import manifest
    manifest('models',model,model_root);manifest('runtimes',runtime,runtime_root)
    return {'candidate':name,'profile_id':profile.id,'model_hash':digest(model),'runtime_hash':digest(runtime),
            'artifact_content_verified':True,'production_approved':False,'runtime_start_authorized':False}
