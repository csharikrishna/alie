"""One-command, sequential LAB evidence collector. Never starts models or grants production authority."""
import argparse
import getpass
import json
import os
import time
from pathlib import Path
from .common import ContractError, atomic_write, canonical, require_sha, reject_link
from .probe import local_client,bounded_json
from .m5_checks import health_identity,run_security,run_soak
from .lab_bench import benchmark
from .m4_probe import run as dual_probe
from .context_probe import run as context_probe
from .knowledge_cli import read_json_bounded
from .profiles import integer


def collect(port,key,output,dual=False,soak_seconds=0,fixtures=(),smoke=False,release_id=None):
    integer(port,1,65535);integer(soak_seconds,0,86400)
    if type(dual) is not bool or type(smoke) is not bool:raise ContractError('invalid acceptance mode')
    if soak_seconds not in (0,1800,28800,86400):raise ContractError('unsupported desktop soak duration')
    if release_id is not None:require_sha(release_id)
    if not isinstance(key,str) or not key or port<1024:raise ContractError('invalid local connection')
    if not isinstance(fixtures,(tuple,list)) or len(fixtures)>32:raise ContractError('too many context fixtures')
    aliases=['local-worker','local-architect'] if dual else ['local-worker']
    fixture_data=[read_json_bounded(path) for path in fixtures]
    if any(not isinstance(f,dict) or f.get('alias') not in aliases for f in fixture_data):raise ContractError('context fixture model not in active catalog')
    output=Path(output).absolute()
    for p in (output,*output.parents):reject_link(p)
    output.mkdir(parents=True,exist_ok=False,mode=0o700)
    report={'schema':1,'mode':'LAB_ONLY','completed':False,'production_approved':False,'review_eligible':False,'smoke':smoke,'soak_seconds':soak_seconds,'context_fixtures':len(fixture_data),'release_id':release_id,'stages':[],'limitations':['No WDDM or full repository correctness evidence inferred.','A real ZCode session and independent Windows resource review remain mandatory.']}
    def save():atomic_write(output/'summary.json',canonical(report))
    save()
    try:
        with local_client(port,key) as c:
            with c.stream('GET','/health') as r:h=bounded_json(r)
            plan=require_sha(h['plan_id']);host=require_sha(h['host_hash']);ident=health_identity(c,plan,host)
            with c.stream('GET','/v1/models') as r:catalog=bounded_json(r)
        if sorted(m['id'] for m in catalog['data'])!=sorted(aliases):raise ContractError('wrong model catalog for selected acceptance mode')
        report.update(plan_id=plan,host_hash=host,identity=ident,aliases=aliases);save()
        def same_instance():
            with local_client(port,key) as c:
                if health_identity(c,plan,host)!=ident:raise ContractError('lab restarted during acceptance')
        def step(name,fn,predicate=lambda x:x.get('completed') is True,already_saved=False):
            same_instance();row={'stage':name,'status':'running','started':time.time()};report['stages'].append(row);save()
            try:
                result=fn()
                if not already_saved:atomic_write(output/(name+'.json'),canonical(result))
                same_instance()
                if not predicate(result):raise ContractError(name+' did not pass')
                row['status']='passed'
            except BaseException:
                row['status']='failed_or_interrupted';raise
            finally:row['ended']=time.time();save()
        step('security',lambda:run_security(port,key,dual))
        for alias in aliases:step(alias+'-bench',lambda a=alias:benchmark(port,key,a,2 if smoke else 30,2 if smoke else 100))
        if dual:step('switching',lambda:dual_probe(port,key))
        for i,fixture in enumerate(fixture_data):
            step(f'context-{i+1}',lambda f=fixture:context_probe(port,key,f,plan,host),lambda r:r.get('passed') is True)
        if soak_seconds:step('soak',lambda:run_soak(port,key,output/'soak.json',plan,host,soak_seconds,10,dual),already_saved=True)
        report['completed']=True
        report['evidence_manifest']='evidence.manifest.json'
    except BaseException as e:
        report['error_type']=type(e).__name__
        if isinstance(e,ContractError):report['detail']=str(e)[:200]
        if not isinstance(e,Exception):raise
    finally:save()
    if report['completed']:
        try:
            from .qualification_bundle import seal
            seal(output)
        except Exception as e:
            report['completed']=False;report.pop('evidence_manifest',None);report['error_type']=type(e).__name__;save()
    return report


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--port',type=int,default=8090);p.add_argument('--output',type=Path,required=True);p.add_argument('--dual',action='store_true');p.add_argument('--smoke',action='store_true');p.add_argument('--soak-seconds',type=int,choices=[0,1800,28800,86400],default=0);p.add_argument('--release-id');p.add_argument('--context-fixture',type=Path,action='append',default=[]);p.add_argument('--isolated-lab',action='store_true',required=True);a=p.parse_args(argv)
    try:
        key=os.environ.get('ALIE_LAB_KEY') or getpass.getpass('Private lab key: ')
        result=collect(a.port,key,a.output,a.dual,a.soak_seconds,a.context_fixture,a.smoke,*([a.release_id] if a.release_id is not None else []))
        if result['completed']:
            from .qualification_bundle import verify
            from .common import digest
            manifest=read_json_bounded(a.output/'evidence.manifest.json',1024**2)
            result=dict(result,evidence_bundle=verify(a.output,digest(manifest)))
        print(json.dumps(result,indent=2));return 0 if result['completed'] else 1
    except (ValueError,OSError) as e:print(str(e));return 1

if __name__=='__main__':raise SystemExit(main())
