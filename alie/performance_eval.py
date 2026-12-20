"""Reproducible, software-only microbenchmarks. Run separately in each reviewed release.
No inference, model downloads or production state. Timings are not CI thresholds.
"""
import argparse, hashlib, inspect, json, os, platform, sqlite3, statistics, subprocess, sys, time, tracemalloc
from pathlib import Path


def measured(fn, repeats=7):
    expected=fn();wall=[];cpu=[]
    for _ in range(repeats):
        a=time.perf_counter();b=time.process_time();value=fn();cpu.append(time.process_time()-b);wall.append(time.perf_counter()-a)
        if value!=expected:raise RuntimeError('benchmark output changed')
    tracemalloc.start()
    try:
        if fn()!=expected:raise RuntimeError('benchmark output changed')
        peak=tracemalloc.get_traced_memory()[1]
    finally:tracemalloc.stop()
    return {'output':expected,'wall_s':wall,'cpu_s':cpu,'median_wall_s':statistics.median(wall),'median_cpu_s':statistics.median(cpu),'python_peak_traced_bytes':peak}


def run(repo):
    sys.path.insert(0,str(repo))
    from alie.common import canonical,digest
    from alie.agent_store import AgentStore
    from alie.knowledge_store import KnowledgeStore
    from alie.requests import normalize_body
    from alie.profiles import Profile
    from alie import __version__
    import psutil
    result={'version':__version__,'platform':platform.platform(),'python':platform.python_version(),'sqlite':sqlite3.sqlite_version,'logical_cpus':os.cpu_count(),'scope':'software-only synthetic microbenchmarks','cases':{}}
    cases=result['cases']
    for n in (100,1000,10000):
        db=sqlite3.connect(':memory:')
        try:
            db.executescript('CREATE TABLE agent_archive(workflow,agent,revision,payload,PRIMARY KEY(workflow,agent,revision)); CREATE TABLE agent_events(workflow,agent,revision,kind,detail); CREATE INDEX event_scope ON agent_events(workflow,agent,revision);')
            a={'messages':[{'content':'historical record'}]};p=canonical(a);d=canonical({'archive_hash':digest(a)})
            db.executemany('INSERT INTO agent_archive VALUES(?,?,?,?)',(('w','a',i*2,p) for i in range(n)))
            db.executemany('INSERT INTO agent_events VALUES(?,?,?,?,?)',(('w','a',i*2+1,'compacted',d) for i in range(n)))
            def archive():return sum(r['revision'] for r in AgentStore._archives(None,db,'w','a'))
            cases[f'archive_{n}']=measured(archive,5);q=[0]
            def trace(_):q[0]+=1
            db.set_trace_callback(trace);archive();db.set_trace_callback(None);cases[f'archive_{n}']['sql_statements']=q[0]
        finally:db.close()
    supports_cache='cache' in inspect.signature(KnowledgeStore._result).parameters
    for n in (1000,10000,40000):
        line='needle abc\n';body=line*n;h=hashlib.sha256(body.encode()).hexdigest();ident=['w','code','x','t',h,h,'text'];sid=digest(ident)
        rows=[]
        for i in range(12):
            start=i*len(line);end=start+len(line)-1
            rows.append(dict(zip(('workspace','kind','locator','title','sha','raw_sha','parser'),ident),source=sid,full_body=body,start=start,end=end,line_start=i+1,line_end=i+1,body=body[start:end],id=digest([sid,start,end]),created=0,active=1))
        def citation():
            cache={};return digest([KnowledgeStore._result(r,cache) if supports_cache else KnowledgeStore._result(r) for r in rows])
        cases[f'citation_{n}_lines']=measured(citation,5)
    p=Profile.parse({'schema':1,'alias':'local-worker','model_hash':'a'*64,'runtime_hash':'b'*64,'host_hash':'c'*64,'config_hash':'d'*64,'context':8192,'output':512,'peaks':{x:{k:1 for k in ('ram','vram','commit','wddm')} for x in ('cold','warm','decode')}})
    for n in (1000,200000):
        req={'model':'local-worker','messages':[{'role':'user','content':'x'*n}]}
        cases[f'normalize_{n}_bytes']=measured(lambda:digest(normalize_body(req,p)))
    # Measure fresh CLI subprocesses, with the same instrumentation in both releases.
    snippet="import time,psutil,resource,json; a=time.perf_counter(); import alie.cli; b=time.perf_counter(); alie.cli.main(['version']); c=time.perf_counter(); p=psutil.Process(); print(json.dumps(dict(import_s=b-a,command_s=c-a,rss_bytes=p.memory_info().rss,peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024)))"
    if platform.system()=='Windows':
        snippet=snippet.replace('psutil,resource,json','psutil,json').replace('resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*1024',"getattr(p.memory_info(),'peak_wset',None)")
    env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',PYTHONPATH=str(repo))
    observations=[]
    for i in range(8):
        a=time.perf_counter();r=subprocess.run([sys.executable,'-B','-c',snippet],cwd=repo,env=env,capture_output=True,text=True,check=True,timeout=30);v=json.loads(r.stdout.splitlines()[-1]);v['wall_s']=time.perf_counter()-a
        if i:observations.append(v)
    cases['cli_version']={'observations':observations,**{f'median_{k}':statistics.median(x[k] for x in observations) for k in observations[0] if all(x[k] is not None for x in observations)}}
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--repo',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args();r=run(a.repo.resolve());
    with a.out.open('x',encoding='utf-8') as f:json.dump(r,f,indent=2,sort_keys=True)
