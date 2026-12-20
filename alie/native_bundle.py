"""Reviewed host-bound native binary transfer, not publisher authentication.

The expected manifest digest must arrive from an independently trusted channel.
No binaries are executed by export or verification. Setup still runs prechecks.
"""
import os
from pathlib import Path
import tempfile
from .common import ContractError, canonical, digest, require_sha, safe_relative, reject_link, atomic_write, read_json
from .profiles import exact
from .knowledge_cli import read_json_bounded
from .install import CORE, setup_lock, _previous_receipt, _verified_runtime_stage, native_checkpoint_binding, stage_binaries, target_gpu
from .lab_monitor import fingerprint
from .artifacts import verify_artifacts

NATIVE=(('runtime',CORE[0],'cuda'),('swap',CORE[1],'cpu'))


def verify_bundle(root, expected, host_id, catalog):
    require_sha(expected);require_sha(host_id)
    root=Path(root).absolute();path=safe_relative(root,'native-bundle.json')
    if not path.is_file() or path.stat().st_nlink!=1:raise ContractError('missing or aliased native bundle manifest')
    m=read_json_bounded(path,1024**2)
    exact(m,('schema','components','runtime_start_authorized','production_approved'))
    if type(m['schema']) is not int or m['schema']!=1 or digest(m)!=expected or m['runtime_start_authorized'] is not False or m['production_approved'] is not False:raise ContractError('native bundle identity mismatch')
    exact(m['components'],('runtime','swap'))
    for directory,name,backend in NATIVE:
        row=m['components'][directory];exact(row,('binding','files'))
        if row['binding']!=native_checkpoint_binding(host_id,catalog,name,backend):raise ContractError('native bundle host or upstream identity changed')
        _verified_runtime_stage(root,directory,row['files'])
    actual={p.name for p in root.iterdir()}
    if actual!={'native-bundle.json','runtime','swap'}:raise ContractError('unexpected native bundle artifact')
    return m['components']


def export_bundle(repo,work,destination,*,offline_reviewed=False):
    if offline_reviewed is not True:raise ContractError('explicit offline native bundle review required')
    work,destination=Path(work).absolute(),Path(destination).absolute()
    for p in (destination,*destination.parents):reject_link(p)
    if destination.exists() or destination.is_relative_to(work):raise ContractError('new independent native bundle destination required')
    if not work.is_dir():raise ContractError('existing installation required')
    with setup_lock(work):
        receipt=_previous_receipt(work)
        if receipt is None or receipt['status']!='installed_unqualified':raise ContractError('successful installation required')
        from .runtime_retirement import require_active_installation
        require_active_installation(work)
        if safe_relative(work,'bootstrap.pending').exists():raise ContractError('bootstrap incomplete')
        host,gpu=target_gpu(work);host_id=fingerprint(host,gpu)
        catalog=read_json(safe_relative(Path(repo),'config/upstream-restored.json'))
        m={'schema':1,'components':{},'runtime_start_authorized':False,'production_approved':False}
        destination.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        with tempfile.TemporaryDirectory(prefix='.alie-native-',dir=destination.parent) as tmp:
            stage=Path(tmp)/'bundle';stage.mkdir(mode=0o700)
            for directory,name,backend in NATIVE:
                row=receipt['stages'].get(directory+'_checkpoint');exact(row,('binding','files'))
                if row['binding']!=native_checkpoint_binding(host_id,catalog,name,backend):raise ContractError('native checkpoint identity changed')
                paths=verify_artifacts(work/'artifacts',_verified_runtime_stage(work/'artifacts',directory,row['files']))
                stage_binaries(paths,stage,directory,expected=row['files']);m['components'][directory]=row
            atomic_write(stage/'native-bundle.json',canonical(m));expected=digest(m)
            verify_bundle(stage,expected,host_id,catalog)
            if destination.exists():raise ContractError('native bundle destination appeared')
            os.rename(stage,destination)
    return {'manifest_sha256':expected,'runtime_start_authorized':False,'production_approved':False}
