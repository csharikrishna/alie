"""Cooperative control of a foreground, existing worker lab. Never kill by PID.

The setup lock remains the ownership authority. State and stop requests are local
operator-owned files, not a security boundary against the same Windows user.
"""
import time
import uuid
from pathlib import Path
import psutil
from .common import ContractError, atomic_write, canonical, safe_relative, require_sha
from .knowledge_cli import read_json_bounded
from .profiles import exact, integer, number


def read_state(work):
    p=safe_relative(work,'lifecycle.json')
    if not p.exists():return None
    if not p.is_file() or p.stat().st_nlink!=1:raise ContractError('invalid lifecycle file')
    data=read_json_bounded(p,16384)
    exact(data,('schema','run_id','pid','created','state'))
    if type(data['schema']) is not int or data['schema']!=1 or data['state'] not in ('starting','running','stopped','failed'):
        raise ContractError('invalid lifecycle record')
    require_sha(data['run_id'],32);integer(data['pid'],1);number(data['created'],1,1e12)
    return data


def live(record):
    try:
        p=psutil.Process(record['pid'])
        return p.create_time()==record['created'] and p.is_running() and p.status()!=psutil.STATUS_ZOMBIE
    except psutil.NoSuchProcess:return False
    except psutil.Error as e:raise ContractError('cannot verify lifecycle process identity') from e


def status(work):
    data=read_state(work)
    state='not_managed'
    if data is not None:
        state=data['state']
        if state in ('starting','running'):
            state='controller_present' if live(data) else 'recovery_required'
    return {'schema':1,'state':state,'record':data,'runtime_health_verified':False,'production_approved':False}


class ForegroundRun:
    def __init__(self,work):
        self.work=Path(work).absolute();self.path=safe_relative(self.work,'lifecycle.json')
        previous=read_state(self.work)
        if previous and previous['state'] in ('starting','running','failed'):
            raise ContractError('prior managed run needs reconciliation; do not replace lifecycle state')
        p=psutil.Process()
        self.record={'schema':1,'run_id':uuid.uuid4().hex,'pid':p.pid,'created':p.create_time(),'state':'starting'}
        self.stop_path=safe_relative(self.work,'stop-'+self.record['run_id']+'.json')
        self.publish('starting')
    def publish(self,state):
        allowed={'starting':{'starting','running','stopped','failed'},'running':{'running','stopped','failed'},'stopped':set(),'failed':set()}
        if state not in allowed.get(self.record['state'],set()):raise ContractError('invalid lifecycle transition')
        updated=dict(self.record,state=state);atomic_write(self.path,canonical(updated));self.record=updated
    def stop_requested(self):
        p=safe_relative(self.work,self.stop_path.name)
        if not p.exists():return False
        if not p.is_file() or p.stat().st_nlink!=1:raise ContractError('invalid stop marker file')
        if read_json_bounded(p,1024)!={'schema':1,'run_id':self.record['run_id']}:raise ContractError('invalid stop marker')
        return True


def request_stop(work, *, wait_seconds=30, expected_run=None):
    integer(wait_seconds,0,120)
    data=read_state(work)
    if expected_run is not None:
        require_sha(expected_run,32)
        if not data or data['run_id']!=expected_run:raise ContractError('stop target changed')
    if not data or data['state'] not in ('starting','running') or not live(data):
        raise ContractError('no verified live managed controller; no process was signaled')
    stop=safe_relative(work,'stop-'+data['run_id']+'.json')
    if stop.exists() and (not stop.is_file() or stop.stat().st_nlink!=1):raise ContractError('invalid stop marker file')
    atomic_write(stop,canonical({'schema':1,'run_id':data['run_id']}))
    until=time.monotonic()+wait_seconds
    while time.monotonic()<until:
        current=read_state(work)
        if current and current['run_id']==data['run_id'] and current['state'] in ('stopped','failed'):
            return {'stop_requested':True,'state':current['state'],'production_approved':False}
        if not live(data):break
        time.sleep(.2)
    return {'stop_requested':True,'state':'pending_or_recovery_required','production_approved':False}


def reconcile(work, expected_run, *, containment_reviewed=False):
    """Clear a stale/failed controller only after explicit containment review.

    No PID is signaled and no ledger is changed. Port checks are a supplementary
    observation, not proof of GPU eviction or OS-wide containment.
    """
    from contextlib import nullcontext
    from .install import setup_lock
    from .resource_gate import default_gate
    require_sha(expected_run,32)
    if containment_reviewed is not True:raise ContractError('explicit containment and quiescence review required')
    work=Path(work).absolute()
    if read_state(work) is None:raise ContractError('existing lifecycle record required')
    with setup_lock(work):
        gate=default_gate()
        with (gate if gate else nullcontext()):
            record=read_state(work)
            if not record or record['run_id']!=expected_run or record['state']=='stopped':raise ContractError('stale or already stopped lifecycle record')
            if live(record):raise ContractError('managed controller still present')
            try:
                if any(c.status==psutil.CONN_LISTEN and c.laddr.port in (8090,8091,8101) for c in psutil.net_connections(kind='tcp')):
                    raise ContractError('lab listener still present; do not reconcile')
            except psutil.Error as e:raise ContractError('cannot observe lab listeners') from e
            archive=safe_relative(work,'reconciled-'+expected_run+'.json')
            evidence={'schema':1,'prior':record,'operator_containment_reviewed':True,'runtime_health_verified':False,'production_approved':False}
            if archive.exists():
                if not archive.is_file() or archive.stat().st_nlink!=1 or read_json_bounded(archive,16384)!=evidence:raise ContractError('existing reconciliation evidence mismatch')
            else:atomic_write(archive,canonical(evidence))
            atomic_write(safe_relative(work,'lifecycle.json'),canonical(dict(record,state='stopped')))
            return {'reconciled':True,'run_id':expected_run,'state':'stopped','runtime_health_verified':False,'production_approved':False,'runtime_start_authorized':False}
