"""Run explicitly authorized worker restart cycles on the reviewed local lab.

No retry, forced termination, production activation or key persistence. Stop at
first uncertain outcome; inspect controller and trial evidence before recovery.
"""
import argparse
import json
import time
from pathlib import Path
from .common import ContractError, atomic_write, canonical, require_sha, reject_link
from .profiles import integer
from .lifecycle import read_state, live, request_stop
from .lifecycle_supervisor import start_detached, _ready_to_start, _validated_inputs
from .probe import local_client, bounded_json, chat
from .m5_checks import health_identity, soak_payload, validate_completion_metrics


def run(work, report, *, peaks=None, profile=None, settings=None, context=None, cycles=20, wait_seconds=120, reviewed=False):
    if reviewed is not True:raise ContractError('reviewed budgets and explicit cycle authorization required')
    integer(cycles,1,20);integer(wait_seconds,1,120)
    if (peaks is None)==(profile is None) or (context is not None and context not in (1024,2048,4096,8192,16384,32768)):raise ContractError('invalid restart configuration')
    work=Path(work).absolute();report=Path(report).absolute()
    for p in (report,*report.parents,work,*work.parents):reject_link(p)
    if report.exists():raise ContractError('restart report must be new')
    if not work.is_dir():raise ContractError('installation directory missing')
    peaks,profile,settings=_validated_inputs(peaks,profile,settings)
    prior=_ready_to_start(work)
    result={'schema':1,'mode':'LAB_ONLY','planned_cycles':cycles,'completed':False,'rows':[],'production_approved':False,'review_eligible':False,'error_type':None,'limitations':['Verified controller exits and gateway protocol; not independent physical GPU eviction or production qualification.']}
    def save():atomic_write(report,canonical(result))
    save()
    try:
        expected=prior['run_id'] if prior else None
        seen=set();plan=None;host=None
        for i in range(cycles):
            row={'cycle':i+1,'status':'starting'};result['rows'].append(row);save()
            t=time.monotonic()
            start=start_detached(work,peaks,context,profile=profile,settings=settings,expected_stopped_run=expected,wait_seconds=wait_seconds)
            row['startup_s']=time.monotonic()-t
            if start.get('state')!='controller_present':raise ContractError('restart startup unconfirmed')
            run_id=require_sha(start.get('run_id'),32)
            if run_id==expected or run_id in seen:raise ContractError('reused run identity')
            seen.add(run_id);row.update(run_id=run_id,status='probing');save()
            with local_client(8090,start['client_key']) as client:
                with client.stream('GET','/health') as r:h=bounded_json(r)
                current_plan=require_sha(h['plan_id']);current_host=require_sha(h['host_hash'])
                # Trial plan identity may include per-run state; keep it in
                # evidence, enforce a constant hardware identity, never assume equality.
                if host is not None and current_host!=host:raise ContractError('hardware identity changed')
                host=current_host;plan=current_plan
                ident=health_identity(client,plan,host)
                with client.stream('GET','/v1/models') as r:catalog=bounded_json(r)
                if [m['id'] for m in catalog['data']]!=['local-worker']:raise ContractError('restart suite requires worker-only catalog')
                payload=soak_payload('local-worker',False)
                metric=chat(client,payload,expected_text='OK');validate_completion_metrics(metric,payload)
                if health_identity(client,plan,host)!=ident:raise ContractError('lab restarted during probe')
            # Do not store the credential or raw response content.
            row.update(plan_id=plan,host_hash=host,identity=ident,metrics=metric,status='stopping');save()
            record=read_state(work)
            if not record or record['run_id']!=run_id or not live(record):raise ContractError('controller identity changed before shutdown')
            t=time.monotonic();stopped=request_stop(work,wait_seconds=wait_seconds,expected_run=run_id)
            if stopped.get('state')!='stopped':raise ContractError('shutdown unconfirmed')
            deadline=time.monotonic()+wait_seconds
            while live(record):
                if time.monotonic()>=deadline:raise ContractError('controller exit unconfirmed')
                time.sleep(.2)
            final=read_state(work)
            if not final or final['run_id']!=run_id or final['state']!='stopped':raise ContractError('stopped controller state changed')
            row.update(status='passed',shutdown_s=time.monotonic()-t);save();expected=run_id
        result['completed']=True
    except BaseException as e:
        result['error_type']=type(e).__name__
        if result['rows'] and result['rows'][-1]['status']!='passed':result['rows'][-1]['status']='failed_or_interrupted'
        result['recovery']='Inspect current lifecycle, trial logs and containment before any retry. No automatic cleanup or replay.'
        if not isinstance(e,Exception):raise
    finally:save()
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--work',type=Path,required=True);p.add_argument('--report',type=Path,required=True);g=p.add_mutually_exclusive_group(required=True);g.add_argument('--peaks',type=Path);g.add_argument('--profile',type=Path);p.add_argument('--worker-settings',type=Path);p.add_argument('--context',type=int);p.add_argument('--cycles',type=int,default=20);p.add_argument('--wait-seconds',type=int,default=120);p.add_argument('--reviewed-budgets',action='store_true',required=True);p.add_argument('--isolated-lab',action='store_true',required=True);a=p.parse_args(argv)
    try:
        r=run(a.work,a.report,peaks=a.peaks,profile=a.profile,settings=a.worker_settings,context=a.context,cycles=a.cycles,wait_seconds=a.wait_seconds,reviewed=a.reviewed_budgets)
        print(json.dumps(r,indent=2));return 0 if r['completed'] else 1
    except (ValueError,OSError) as e:print(str(e));return 1

if __name__=='__main__':raise SystemExit(main())
