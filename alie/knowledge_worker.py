"""Bounded subprocess entry point; only caller-created JSON requests are accepted."""
import base64
import sys
import os
import time
import threading
from contextlib import nullcontext
from .resource_gate import default_gate, memory_check
from .common import strict_json, canonical, ContractError
from .profiles import exact


def supervised():
    """The child owns the lock; an abandoned caller cannot release it prematurely."""
    gate=default_gate()
    if gate is None:return nullcontext()
    return gate


def watch_parent(parent, started, stop):
    import psutil
    while not stop.wait(.25):
        try:
            p=psutil.Process(parent)
            if p.create_time()!=started or not p.is_running() or p.status()==psutil.STATUS_ZOMBIE:raise RuntimeError('caller exited')
            if sys.platform=='win32':memory_check()
        except Exception:
            os._exit(73)  # Never return a partial parser/embedding result.


def _verify_parent_identity():
    import math
    import psutil
    import ntpath
    try:
        parent=int(os.environ.get('ALIE_WORKER_PARENT_PID','0'))
        started=float(os.environ.get('ALIE_WORKER_PARENT_CREATED','0'))
        if parent<=0 or not math.isfinite(started) or started<=0:return None
        me=psutil.Process()
        ppid=os.getppid()
        parent_proc=psutil.Process(parent)
        if not parent_proc.is_running() or parent_proc.status()==psutil.STATUS_ZOMBIE:return None
        if parent_proc.create_time()!=started or me.create_time()<started:return None
        if ppid==parent:return parent,started
        if sys.platform!='win32':return None
        # Windows venv launcher (Scripts/python.exe) spawns base python.exe as its child.
        launcher=psutil.Process(ppid)
        if not launcher.is_running() or launcher.status()==psutil.STATUS_ZOMBIE:return None
        if launcher.ppid()!=parent or not (started<=launcher.create_time()<=me.create_time()):return None
        launcher_exe=os.path.normcase(os.path.realpath(launcher.exe()))
        me_exe=os.path.normcase(os.path.realpath(me.exe()))
        expected_launcher=os.path.normcase(os.path.realpath(sys.executable))
        expected_base=os.path.normcase(os.path.realpath(getattr(sys,'_base_executable',sys.executable)))
        if expected_launcher==expected_base:return None
        if launcher_exe!=expected_launcher or me_exe!=expected_base:return None
        if ntpath.basename(launcher_exe).casefold() not in ('python.exe','pythonw.exe'):return None
        return parent,started
    except (psutil.Error,OSError,ValueError):return None


def main():
    with supervised():
        stop=threading.Event()
        # Parent identity is captured before spawn, so an already orphaned child
        # cannot accidentally adopt an unrelated reaper as its controller.
        if sys.platform=='win32':memory_check(start=True)
        identity=_verify_parent_identity()
        if identity is None:raise ContractError('knowledge worker parent identity mismatch')
        parent,started=identity
        if sys.platform.startswith('linux'):
            import resource
            cap=16*1024**2+4096
            soft,hard=resource.getrlimit(resource.RLIMIT_FSIZE)
            cap=min(v for v in (cap,soft,hard) if v!=resource.RLIM_INFINITY)
            resource.setrlimit(resource.RLIMIT_FSIZE,(cap,cap))
        threading.Thread(target=watch_parent,args=(parent,started,stop),daemon=True).start()
        try:return dispatch()
        finally:stop.set()


def dispatch():
    try:
        b=sys.stdin.buffer.read(4*1024**2+1)
        if len(b)>4*1024**2:raise ContractError('worker input too large')
        cmd=strict_json(b);op=cmd['op']
        if op=='fetch':
            exact(cmd,('op','url'))
            from .knowledge_web import fetch
            result=fetch(cmd['url']);result['raw']=base64.b64encode(result['raw']).decode('ascii')
        elif op=='search':
            exact(cmd,('op','query','port','k'))
            from .knowledge_web import search
            result=search(cmd['query'],cmd['port'],cmd['k'])
        elif op=='embed':
            exact(cmd,('op','spec','items','query'))
            from .knowledge_embed import embed
            result=embed(cmd['spec'],cmd['items'],cmd['query'])
        elif op=='parse-document':
            exact(cmd,('op','suffix','raw'))
            from .knowledge_documents import parse_document, limit_parser_process
            containment=limit_parser_process()
            # Keep handle alive until worker exits; no spawned children allowed on Windows.
            result=parse_document(cmd['suffix'],base64.b64decode(cmd['raw'],validate=True))
        elif op=='rerank':
            exact(cmd,('op','spec','query','items'))
            from .knowledge_embed import rerank
            result=rerank(cmd['spec'],cmd['query'],cmd['items'])
        else:raise ContractError('unsupported worker operation')
        data=canonical({'ok':True,'result':result})
        if len(data)>16*1024**2:raise ContractError('worker output limit')
        sys.stdout.buffer.write(data);return 0
    except Exception as e:
        sys.stdout.buffer.write(canonical({'ok':False,'error':str(e) if isinstance(e,ContractError) else type(e).__name__}));return 1

if __name__=='__main__':
    try:raise SystemExit(main())
    except (ContractError,OSError,ValueError) as e:
        sys.stdout.buffer.write(canonical({'ok':False,'error':str(e) if isinstance(e,ContractError) else type(e).__name__}));raise SystemExit(1)
