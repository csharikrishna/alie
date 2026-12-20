"""Detached worker LAB supervision using the existing managed runtime.

No persistent API key file, arbitrary command, kill-by-PID or automatic retry.
The child holds the same setup and native resource locks as foreground startup.
A lost startup acknowledgement is uncertain and requires explicit recovery.
"""
import os
from pathlib import Path
import secrets
import subprocess
import sys
import time
from .common import ContractError, reject_link, require_sha
from .lifecycle import read_state, live, request_stop
from .profiles import integer


def _owns_pid(row_pid, child_pid, *, row_created=None, child_created=None):
    import psutil
    try:
        if row_created is not None and child_created is not None and row_created < child_created:
            return False
        if row_pid == child_pid:
            if row_created is not None:
                p = psutil.Process(row_pid)
                if not p.is_running() or p.status() == psutil.STATUS_ZOMBIE:
                    return False
                if p.create_time() != row_created or (child_created is not None and row_created != child_created):
                    return False
            return True
        if os.name != 'nt':
            return False
        row_proc = psutil.Process(row_pid)
        child_proc = psutil.Process(child_pid)
        if row_proc.ppid() != child_pid:
            return False
        if (not row_proc.is_running() or row_proc.status() == psutil.STATUS_ZOMBIE
                or not child_proc.is_running() or child_proc.status() == psutil.STATUS_ZOMBIE):
            return False
        c_time = child_proc.create_time()
        r_time = row_proc.create_time()
        if child_created is not None and c_time != child_created:
            return False
        if row_created is not None and r_time != row_created:
            return False
        if r_time < c_time:
            return False
        child_exe = os.path.normcase(os.path.realpath(child_proc.exe()))
        row_exe = os.path.normcase(os.path.realpath(row_proc.exe()))
        expected_launcher = os.path.normcase(os.path.realpath(sys.executable))
        expected_base = os.path.normcase(os.path.realpath(getattr(sys, '_base_executable', sys.executable)))
        if expected_launcher == expected_base:
            return False
        if child_exe != expected_launcher or row_exe != expected_base:
            return False
        return Path(child_exe).name.casefold() in ('python.exe', 'pythonw.exe')
    except (psutil.Error, OSError):
        return False


def _ready_to_start(work, expected=None, *, allow_self=False):
    state=read_state(work)
    if expected is not None:
        require_sha(expected,32)
        if not state or state['run_id']!=expected or state['state']!='stopped':
            raise ContractError('expected stopped controller changed')
    # A foreground library caller may run successive labs in the same
    # interpreter, once the previous run is stopped and setup lock is owned.
    same_caller=allow_self and state and state['pid']==os.getpid() and expected is None
    if state and (state['state']!='stopped' or (live(state) and not same_caller)):
        raise ContractError('prior controller not confirmed stopped; reconcile explicitly')
    return state


def _input_file(path):
    from .knowledge_cli import read_json_bounded
    p=Path(path).absolute()
    read_json_bounded(p,16384)
    return p


def _validated_inputs(peaks,profile,settings):
    from .knowledge_cli import read_json_bounded
    from .profiles import Profile, PHASES, budget, exact
    from .worker_tuning import validate_worker_settings
    peaks=_input_file(peaks) if peaks else None
    profile=_input_file(profile) if profile else None
    settings=_input_file(settings) if settings else None
    if profile:
        p=Profile.parse(read_json_bounded(profile,16384))
        if p.alias!='local-worker':raise ContractError('reviewed worker profile required')
        limits=p.record['peaks']
    else:
        limits=read_json_bounded(peaks,16384);exact(limits,PHASES)
    if any(budget(limits[phase])[r]<=0 for phase in PHASES for r in ('ram','vram','commit')):
        raise ContractError('positive reviewed resource budgets required')
    if settings:validate_worker_settings(read_json_bounded(settings,16384))
    return peaks,profile,settings


def _spawn(work, peaks, profile, settings, context, key, expected, *, client_compat=None, enable_web_rag=False):
    root=Path(__file__).resolve().parent.parent
    bootstrap="import sys,runpy; sys.path.insert(0,sys.argv.pop(1)); runpy.run_module('alie.lifecycle_supervisor',run_name='__main__')"
    argv=[sys.executable,'-I','-B','-c',bootstrap,str(root),'--work',str(work)]
    if context is not None:argv+=['--context',str(context)]
    argv+=['--peaks',str(peaks)] if peaks else ['--profile',str(profile)]
    if settings:argv+=['--worker-settings',str(settings)]
    if expected:argv+=['--expected-stopped-run',expected]
    if client_compat:argv+=['--client-compat',client_compat]
    if enable_web_rag:argv+=['--enable-web-rag']
    allowed={'PATH','SYSTEMROOT','WINDIR','SYSTEMDRIVE','TEMP','TMP','TMPDIR','HOME','USERPROFILE','LOCALAPPDATA','APPDATA','LANG','LC_ALL','COMSPEC'}
    env={k:v for k,v in os.environ.items() if k.upper() in allowed}
    env['PYTHONNOUSERSITE']='1'
    platform_args=({'creationflags':subprocess.DETACHED_PROCESS|subprocess.CREATE_NEW_PROCESS_GROUP} if os.name=='nt' else {'start_new_session':True})
    child=subprocess.Popen(argv,cwd=str(root),env=env,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,close_fds=True,**platform_args)
    try:
        child.stdin.write((key+'\n').encode('ascii'));child.stdin.flush()
    except OSError as e:
        raise ContractError('detached credential transfer failed; inspect controller state before retry') from e
    finally:child.stdin.close()
    return child


def start_detached(work,peaks=None,context=None,*,profile=None,settings=None,expected_stopped_run=None,wait_seconds=60,client_compat=None,enable_web_rag=False):
    integer(wait_seconds,1,120)
    if client_compat not in (None,'zcode'):raise ContractError('unsupported client compat')
    if (peaks is None)==(profile is None):raise ContractError('choose reviewed peaks or profile')
    if context is not None and context not in (1024,2048,4096,8192,16384,32768):raise ContractError('unsupported context')
    work=Path(work).absolute()
    for p in (work,*work.parents):reject_link(p)
    from .install import _previous_receipt
    from .runtime_retirement import require_active_installation
    require_active_installation(work)
    receipt=_previous_receipt(work)
    if not receipt or receipt['status']!='installed_unqualified':raise ContractError('completed installation required')
    previous=_ready_to_start(work,expected_stopped_run)
    # Bind the request to the observed prior state. The child repeats this
    # check under its existing setup lock before any startup side effects.
    expected=previous['run_id'] if previous else None
    peaks,profile,settings=_validated_inputs(peaks,profile,settings)
    key='sk-alie-lab-'+secrets.token_urlsafe(32)
    child=_spawn(work,peaks,profile,settings,context,key,expected,**({'client_compat':client_compat} if client_compat else {}),**({'enable_web_rag':True} if enable_web_rag else {}))
    import psutil
    try:child_created=psutil.Process(child.pid).create_time()
    except psutil.Error:child_created=None
    deadline=time.monotonic()+wait_seconds
    run_id=None
    while time.monotonic()<deadline:
        if child.poll() is not None:
            raise ContractError('detached controller exited before readiness; inspect lifecycle and doctor')
        row=read_state(work)
        if row and _owns_pid(row['pid'],child.pid,row_created=row['created'],child_created=child_created) and (previous is None or row['run_id']!=previous['run_id']) and live(row):
            run_id=row['run_id']
            if row['state']=='running':
                # Key is returned once to the requesting CLI, never persisted.
                return {'state':'controller_present','run_id':run_id,'client_key':key,'endpoint':'http://127.0.0.1:8090/v1','runtime_health_verified':False,'production_approved':False}
            if row['state'] in ('failed','stopped'):break
        time.sleep(.2)
    # Do not kill or restart a potentially active native runtime on timeout.
    return {'state':'startup_unconfirmed','run_id':run_id,'production_approved':False,'runtime_health_verified':False,'notice':'Inspect status and stop/reconcile before another startup. No automatic retry.'}


def restart(work,run_id,peaks=None,context=None,*,profile=None,settings=None,wait_seconds=60,client_compat=None):
    require_sha(run_id,32);integer(wait_seconds,1,120)
    if client_compat not in (None,'zcode'):raise ContractError('unsupported client compat')
    if (peaks is None)==(profile is None):raise ContractError('choose reviewed peaks or profile')
    if context is not None and context not in (1024,2048,4096,8192,16384,32768):raise ContractError('unsupported context')
    # Validate proposed inputs before stopping a healthy controller.
    peaks,profile,settings=_validated_inputs(peaks,profile,settings)
    row=read_state(work)
    if not row or row['run_id']!=run_id:raise ContractError('restart target changed')
    if row['state']!='stopped':
        result=request_stop(work,wait_seconds=wait_seconds,expected_run=run_id)
        if result['state']!='stopped':raise ContractError('shutdown not confirmed; restart refused')
    deadline=time.monotonic()+wait_seconds
    while live(row):
        if time.monotonic()>=deadline:raise ContractError('old controller still present; restart refused')
        time.sleep(.2)
    return start_detached(work,peaks,context,profile=profile,settings=settings,expected_stopped_run=run_id,wait_seconds=wait_seconds,**({'client_compat':client_compat} if client_compat else {}))


def child_main(argv=None):
    import argparse
    from .install import launch_worker
    p=argparse.ArgumentParser(description='Internal reviewed detached worker controller')
    p.add_argument('--work',type=Path,required=True);p.add_argument('--context',type=int)
    group=p.add_mutually_exclusive_group(required=True);group.add_argument('--peaks',type=Path);group.add_argument('--profile',type=Path)
    p.add_argument('--worker-settings',type=Path);p.add_argument('--expected-stopped-run');p.add_argument('--client-compat',choices=['zcode']);p.add_argument('--enable-web-rag',action='store_true')
    a=p.parse_args(argv)
    key=sys.stdin.buffer.readline(128).decode('ascii').rstrip('\n')
    import re
    if not re.fullmatch(r'sk-alie-lab-[A-Za-z0-9_-]{43}',key):raise ContractError('invalid detached credential')
    launch_worker(a.work,a.peaks,a.context,managed=True,reviewed_profile=a.profile,worker_settings=a.worker_settings,client_key=key,expected_stopped_run=a.expected_stopped_run,detached=True,**({'client_compat':a.client_compat} if a.client_compat else {}),**({'enable_web_rag':True} if a.enable_web_rag else {}))


if __name__=='__main__':child_main()
