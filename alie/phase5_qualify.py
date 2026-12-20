"""Run a reviewed managed LAB qualification with bounded passive resource samples.
Does not start, stop, calibrate, authorize or promote a runtime. Resource sampling
is diagnostic, not an admission control or complete physical allocation trace.
"""
import argparse
import getpass
import json
import os
from pathlib import Path
import threading
import time
import psutil

from .common import ContractError, digest, require_sha, reject_link, sha256_file
from .desktop_acceptance import collect as desktop_collect
from .knowledge_cli import read_json_bounded
from .lifecycle import read_state, live
from .profiles import integer, number
from .qualification_bundle import verify as verify_desktop
from .resource_profile import sample_tree, summary, write_report


def _controller(work):
    state=read_state(work)
    if not state or state['state']!='running' or not live(state):
        raise ContractError('verified running managed controller required')
    return {k:state[k] for k in ('pid','created','run_id')}


def _owns_listener(controller, port):
    try:
        process=psutil.Process(controller['pid'])
        if process.create_time()!=controller['created'] or not any(
            c.status==psutil.CONN_LISTEN and c.laddr and c.laddr.ip=='127.0.0.1' and c.laddr.port==port
            for c in process.net_connections(kind='tcp')
        ) or process.create_time()!=controller['created']:
            raise ContractError('gateway listener not owned by managed controller')
    except psutil.Error as e:raise ContractError('gateway listener ownership unavailable') from e


def _stage(path):
    if not path.exists():return 'before_collection'
    data=read_json_bounded(path)
    if data.get('completed') is True:return 'after_collection'
    rows=data.get('stages',[])
    if rows and rows[-1].get('status')=='running':return rows[-1]['stage']
    return 'between_stages'


def collect(work, port, key, output, *, release_id, smoke=False, soak_seconds=0,
            fixtures=(), dual=False, interval=10, max_samples=600, gpu=True,
            process_gpu=False):
    require_sha(release_id);integer(port,1024,65535);integer(max_samples,2,600);number(interval,1,300)
    if any(type(x) is not bool for x in (smoke,dual,gpu,process_gpu)) or (process_gpu and interval<6):
        raise ContractError('invalid sampling configuration')
    if type(soak_seconds) is not int or soak_seconds not in (0,1800,28800,86400) or (smoke and soak_seconds):
        raise ContractError('smoke and sustained scopes must be separate')
    if not isinstance(key,str) or not key or not isinstance(fixtures,(list,tuple)) or len(fixtures)>32:
        raise ContractError('invalid qualification input')
    work,output=Path(work).absolute(),Path(output).absolute()
    for p in (work,*work.parents,output,*output.parents):reject_link(p)
    if output==work or output.is_relative_to(work) or work.is_relative_to(output):
        raise ContractError('evidence must be separate from managed installation')
    controller=_controller(work)
    _owns_listener(controller,port)
    if soak_seconds and (max_samples-2)*interval<soak_seconds:
        raise ContractError('sampling window shorter than requested soak; increase interval')
    # Reserve the output directory, but never touch installation or live state.
    output.mkdir(parents=True,exist_ok=False,mode=0o700)
    desktop=output/'desktop';path=desktop/'summary.json'
    samples=[];labels=[];errors=[];halt=threading.Event();row_count=0;gpu_count=0
    def take():
        nonlocal row_count,gpu_count
        if _controller(work)!=controller:raise ContractError('managed controller identity changed')
        _owns_listener(controller,port)
        stage_before=_stage(path)
        row=sample_tree(controller['pid'],controller['created'],path=work,gpu=gpu,process_gpu=process_gpu)
        if _controller(work)!=controller:raise ContractError('managed controller identity changed during sample')
        _owns_listener(controller,port)
        stage_after=_stage(path)
        if samples and row['monotonic_s']<=samples[-1]['monotonic_s']:raise ContractError('sample chronology invalid')
        processes=len(row['processes']);counters=sum(len(x['rows']) for x in row.get('process_gpu_counters',[]))
        if row_count+processes>12000 or gpu_count+counters>12000:raise ContractError('sample row limit')
        row_count+=processes;gpu_count+=counters;samples.append(row)
        labels.append(stage_before if stage_before==stage_after else 'stage_transition')
    def monitor():
        try:
            while not halt.wait(interval):
                # Reserve one sample for the final observation.
                if len(samples)>=max_samples-1:
                    errors.append('sample_limit_reached');return
                take()
        except Exception as e:errors.append(type(e).__name__)
    result=None;thread=None;failure=None
    try:
        take()
        thread=threading.Thread(target=monitor,name='alie-qualification-sampler',daemon=True);thread.start()
        result=desktop_collect(port,key,desktop,dual,soak_seconds,fixtures,smoke,release_id)
    except BaseException as e:
        failure=type(e).__name__
        if not isinstance(e,Exception):raise
    finally:
        halt.set()
        if thread:thread.join(timeout=20)
        if thread and thread.is_alive():
            # Do not publish a supposedly stable report while a sampler may still mutate it.
            raise ContractError('sampler exit unconfirmed; evidence incomplete')
        if samples:
            try:take()
            except Exception as e:errors.append(type(e).__name__)
    desktop_id=None;desktop_verified=False
    if result and result.get('completed') is True:
        try:
            manifest=read_json_bounded(desktop/'evidence.manifest.json',1024**2);desktop_id=digest(manifest)
            checked=verify_desktop(desktop,desktop_id)
            desktop_verified=checked['release_id']==release_id
        except Exception as e:errors.append(type(e).__name__)
    counts={}
    for label in labels:counts[label]=counts.get(label,0)+1
    report={'schema':1,'mode':'LAB_ONLY','release_id':release_id,'controller':controller,'port':port,
            'desktop_manifest_id':desktop_id,'desktop_verified':desktop_verified,'sample_count':len(samples),
            'sample_labels':labels,'stage_sample_counts':counts,'samples':samples,
            'unobserved_stages':[r['stage'] for r in (result or {}).get('stages',[]) if not counts.get(r['stage'])],
            'summary':summary(samples) if samples else None,'requested_interval_s':interval,
            'max_samples':max_samples,'gpu_requested':gpu,'process_gpu_requested':process_gpu,
            'collection_complete':desktop_verified and len(samples)>=2 and not errors and failure is None,
            'resource_errors':errors,'error_type':failure,'production_approved':False,'review_eligible':False,
            'limitations':['Stage labels are sampled observations, not exact operation attribution.','Sampled peaks are not allocation maxima; missing WDDM and model allocation attribution remain unknown.','A completed collection is not independent hardware, security or production qualification.']}
    write_report(output/'performance.json',report)
    manifest={'schema':1,'kind':'profiled_desktop_evidence','release_id':release_id,
              'desktop_manifest_id':desktop_id,'performance_sha256':sha256_file(output/'performance.json'),
              'collection_complete':report['collection_complete'],'production_approved':False}
    write_report(output/'performance.manifest.json',manifest)
    return {'manifest_id':digest(manifest),'collection_complete':report['collection_complete'],
            'desktop_verified':desktop_verified,'sample_count':len(samples),'production_approved':False}


def verify(root, expected):
    require_sha(expected);root=Path(root).absolute()
    for p in (root,*root.parents):reject_link(p)
    if not root.is_dir() or {p.name for p in root.iterdir()}!={'desktop','performance.json','performance.manifest.json'}:
        raise ContractError('invalid profiled evidence inventory')
    manifest=read_json_bounded(root/'performance.manifest.json',1024**2)
    if digest(manifest)!=expected or manifest.get('kind')!='profiled_desktop_evidence' or manifest.get('schema')!=1 or manifest.get('production_approved') is not False:
        raise ContractError('profiled evidence manifest mismatch')
    if manifest.get('collection_complete') is not True:raise ContractError('profiled qualification incomplete')
    report=read_json_bounded(root/'performance.json',64*1024**2)
    if sha256_file(root/'performance.json')!=manifest['performance_sha256'] or report.get('collection_complete') is not True or report.get('production_approved') is not False or report.get('review_eligible') is not False:
        raise ContractError('profiled resource evidence mismatch')
    if report['release_id']!=manifest['release_id'] or report['desktop_manifest_id']!=manifest['desktop_manifest_id']:
        raise ContractError('profiled evidence identity mismatch')
    samples=report['samples'];labels=report['sample_labels']
    if not 2<=len(samples)<=report['max_samples']<=600 or len(samples)!=report['sample_count'] or len(samples)!=len(labels) or report['summary']!=summary(samples) or report['resource_errors'] or report['error_type'] is not None:
        raise ContractError('profiled sample inventory mismatch')
    controller=report['controller'];require_sha(controller['run_id'],32)
    if any((s['pid'],s['created'])!=(controller['pid'],controller['created']) for s in samples):raise ContractError('profiled controller mismatch')
    counts={}
    for label in labels:counts[label]=counts.get(label,0)+1
    if counts!=report['stage_sample_counts']:raise ContractError('profiled stage count mismatch')
    checked=verify_desktop(root/'desktop',manifest['desktop_manifest_id'])
    if checked['release_id']!=manifest['release_id']:raise ContractError('desktop release identity mismatch')
    desktop_summary=read_json_bounded(root/'desktop'/'summary.json')
    stages=[r['stage'] for r in desktop_summary['stages']]
    allowed=set(stages)|{'before_collection','after_collection','between_stages','stage_transition'}
    if not set(labels)<=allowed or report['unobserved_stages']!=[s for s in stages if not counts.get(s)]:
        raise ContractError('profiled stage labels mismatch')
    return {'manifest_id':expected,'sample_count':len(samples),'desktop_scope':checked['scope'],'collection_complete':True,'production_approved':False,'review_eligible':False}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='mode',required=True)
    c=sub.add_parser('collect');c.add_argument('--work',type=Path,required=True);c.add_argument('--out',type=Path,required=True);c.add_argument('--release-id',required=True);c.add_argument('--port',type=int,default=8090);c.add_argument('--smoke',action='store_true');c.add_argument('--dual',action='store_true');c.add_argument('--soak-seconds',type=int,default=0);c.add_argument('--context-fixture',type=Path,action='append',default=[]);c.add_argument('--interval',type=float,default=10);c.add_argument('--max-samples',type=int,default=600);c.add_argument('--no-gpu',action='store_true');c.add_argument('--process-gpu',action='store_true');c.add_argument('--isolated-lab',action='store_true',required=True)
    v=sub.add_parser('verify');v.add_argument('--root',type=Path,required=True);v.add_argument('--expected',required=True);a=p.parse_args(argv)
    try:
        if a.mode=='verify':result=verify(a.root,a.expected)
        else:
            key=os.environ.get('ALIE_LAB_KEY') or getpass.getpass('Private lab key: ')
            result=collect(a.work,a.port,key,a.out,release_id=a.release_id,smoke=a.smoke,dual=a.dual,soak_seconds=a.soak_seconds,fixtures=a.context_fixture,interval=a.interval,max_samples=a.max_samples,gpu=not a.no_gpu,process_gpu=a.process_gpu)
        print(json.dumps(result,indent=2));return 0 if result['collection_complete'] else 1
    except (OSError,ValueError,KeyError,TypeError) as e:print(type(e).__name__+': '+str(e)[:200]);return 1

if __name__=='__main__':raise SystemExit(main())
