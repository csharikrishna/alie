"""Reversible native-runtime retirement under the installation lock.

Never recursively delete user state. Only two exact verified executable groups
are moved into an installation-local recovery directory. A write-ahead record
blocks setup and startup until retirement or explicit restoration is resolved.
Operator quiescence is required; this is not a full Windows uninstaller.
"""
from contextlib import nullcontext
import os
from pathlib import Path
from .common import ContractError,atomic_write,canonical,digest,require_sha,safe_relative
from .knowledge_cli import read_json_bounded
from .profiles import exact
from .resource_gate import default_gate
from .lifecycle import read_state,live

MARKER='native-retirement.json'
GROUPS=('runtime','swap')


def require_active_installation(work):
    if safe_relative(work,MARKER).exists():
        raise ContractError('native runtime retired or retirement incomplete; restore explicitly')


def _receipt(work):
    from .install import _previous_receipt, installed_manifest
    r=_previous_receipt(work)
    if not r or r['status']!='installed_unqualified' or safe_relative(work,'bootstrap.pending').exists():
        raise ContractError('completed installation required')
    manifest=installed_manifest(work,'worker',r)
    return r,manifest


def _quiet(work):
    state=read_state(work)
    if state and (state['state']!='stopped' or live(state)):
        raise ContractError('managed controller must be stopped and quiescent')


def _plan(work):
    r,m=_receipt(work)
    return {'schema':1,'receipt_sha256':digest(r),'groups':{d:m[d+'_files'] for d in GROUPS},
            'user_data_preserved':True,'runtime_start_authorized':False,'production_approved':False}


def _location(work,plan):
    return safe_relative(work,'retired-native/'+digest(plan))


def _marker(work,plan):
    path=safe_relative(work,MARKER)
    if not path.exists():return None
    row=read_json_bounded(path,1024**2)
    exact(row,('schema','plan','state'))
    if type(row['schema']) is not int or row['schema']!=1 or row['plan']!=plan or row['state'] not in ('retiring','retired','restoring'):
        raise ContractError('invalid retirement intent; preserve evidence')
    return row


def _inventory(work,plan):
    from .install import _verified_runtime_stage
    artifact=safe_relative(work,'artifacts');retired=_location(work,plan)
    states={}
    if retired.exists():
        if not retired.is_dir() or any(p.name not in (*GROUPS,'completed.json') for p in retired.iterdir()):raise ContractError('unexpected retirement directory contents')
    for group in GROUPS:
        active=safe_relative(artifact,group);saved=safe_relative(retired,group)
        if active.exists()==saved.exists():raise ContractError('ambiguous or missing native runtime group')
        side=artifact if active.exists() else retired
        _verified_runtime_stage(side,group,plan['groups'][group]);states[group]='active' if side==artifact else 'retired'
    return states


def retirement_plan(work):
    work=Path(work).absolute();_quiet(work)
    plan=_plan(work);row=_marker(work,plan);states=_inventory(work,plan)
    if row is None and any(v!='active' for v in states.values()):raise ContractError('missing retirement intent')
    return {'plan':plan,'plan_sha256':digest(plan),'state':row['state'] if row else 'active','groups':states,
            'native_bytes':sum(f['bytes'] for files in plan['groups'].values() for f in files),'deletes_files':False}


def change_retirement(work,expected,*,offline_reviewed=False,restore=False):
    from .install import setup_lock
    if offline_reviewed is not True:raise ContractError('explicit offline quiescence review required')
    if type(restore) is not bool:raise ContractError('invalid retirement operation')
    require_sha(expected);work=Path(work).absolute()
    if not work.is_dir():raise ContractError('existing installation required')
    with setup_lock(work):
        gate=default_gate()
        with (gate if gate else nullcontext()):
            _quiet(work);plan=_plan(work)
            if digest(plan)!=expected:raise ContractError('retirement plan changed')
            row=_marker(work,plan);states=_inventory(work,plan)
            if row is None and (restore or any(v!='active' for v in states.values())):raise ContractError('existing retirement intent required')
            if row and row['state']=='restoring' and not restore:raise ContractError('finish interrupted restoration first')
            marker=safe_relative(work,MARKER);retired=_location(work,plan);artifact=safe_relative(work,'artifacts')
            # Reuse a completed retirement only for its own restoration; a
            # second retirement with the same receipt is explicitly supported.
            evidence=safe_relative(retired,'completed.json')
            if evidence.exists():
                if row is None:
                    # A prior restoration's evidence remains immutable. New
                    # retirement can reuse the empty verified storage groups.
                    if read_json_bounded(evidence,1024**2)!={'schema':1,'plan':plan,'restored':True}:raise ContractError('retirement evidence mismatch')
                elif read_json_bounded(evidence,1024**2)!={'schema':1,'plan':plan,'restored':True}:raise ContractError('retirement evidence mismatch')
            intent={'schema':1,'plan':plan,'state':'restoring' if restore else 'retiring'}
            atomic_write(marker,canonical(intent))
            retired.mkdir(parents=True,exist_ok=True,mode=0o700)
            for group in GROUPS:
                states=_inventory(work,plan)
                desired='active' if restore else 'retired'
                if states[group]!=desired:
                    src=safe_relative(retired if restore else artifact,group)
                    dst=safe_relative(artifact if restore else retired,group)
                    if dst.exists():raise ContractError('retirement destination appeared')
                    os.rename(src,dst)
            if any(v!=('active' if restore else 'retired') for v in _inventory(work,plan).values()):raise ContractError('retirement verification failed')
            if restore:
                atomic_write(evidence,canonical({'schema':1,'plan':plan,'restored':True}));marker.unlink()
            else:atomic_write(marker,canonical(dict(intent,state='retired')))
            return {'state':'restored' if restore else 'retired','plan_sha256':expected,'user_data_preserved':True,
                    'runtime_start_authorized':False,'production_approved':False,'deletes_files':False}
