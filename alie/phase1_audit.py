"""Reproducible software-only profiling; no models, user databases or network.

Profiles deterministic synthetic archive, citation and normalization paths via
stdlib cProfile. Timing and allocation runs are separate from call profiling.
"""
import ast
import cProfile
import hashlib
import os
import platform
import pstats
import sqlite3
import statistics
import sys
import time
from pathlib import Path

from .common import ContractError, digest, canonical
from .profiles import integer


def inventory(repo):
    root=Path(repo).absolute()
    modules=[]
    for p in sorted((root/'alie').glob('*.py')):
        from .common import reject_link
        for part in (p,*p.parents):reject_link(part)
        if not p.is_file() or p.stat().st_size>2*1024**2:raise ContractError('invalid source inventory input')
        raw=p.read_bytes();tree=ast.parse(raw,filename=p.name);imports=set();functions=0
        for node in ast.walk(tree):
            if isinstance(node,ast.Import):imports.update(a.name for a in node.names)
            elif isinstance(node,ast.ImportFrom):imports.add('.'*node.level+(node.module or ''))
            elif isinstance(node,(ast.FunctionDef,ast.AsyncFunctionDef)):functions+=1
        modules.append({'module':p.stem,'bytes':len(raw),'lines':len(raw.splitlines()),'functions':functions,'imports':sorted(imports)})
    if not modules:raise ContractError('source inventory missing')
    return {'modules':modules,'module_count':len(modules),'lines':sum(m['lines'] for m in modules),'scope':'static AST; dynamic imports and runtime ownership not inferred'}


def run(count=1000,repeats=5):
    integer(count,100,10000);integer(repeats,3,20)
    from .agent_store import AgentStore
    from .knowledge_store import KnowledgeStore
    from .performance_eval import measured
    from .resource_profile import sample_tree
    from .requests import normalize_body
    from .profiles import Profile
    import psutil
    db=sqlite3.connect(':memory:')
    try:
        db.executescript('CREATE TABLE agent_archive(workflow,agent,revision,payload,PRIMARY KEY(workflow,agent,revision)); CREATE TABLE agent_events(workflow,agent,revision,kind,detail); CREATE INDEX event_scope ON agent_events(workflow,agent,revision);')
        a={'messages':[{'content':'historical record'}]};p=canonical(a);d=canonical({'archive_hash':digest(a)})
        db.executemany('INSERT INTO agent_archive VALUES(?,?,?,?)',(('w','a',i*2,p) for i in range(count)))
        db.executemany('INSERT INTO agent_events VALUES(?,?,?,?,?)',(('w','a',i*2+1,'compacted',d) for i in range(count)))
        def archive():return sum(r['revision'] for r in AgentStore._archives(None,db,'w','a'))
        line='needle abc\n';body=line*min(count,40000);h=hashlib.sha256(body.encode()).hexdigest();ident=['w','code','x','t',h,h,'text'];sid=digest(ident)
        rows=[]
        for i in range(12):
            start=i*len(line);end=start+len(line)-1
            rows.append(dict(zip(('workspace','kind','locator','title','sha','raw_sha','parser'),ident),source=sid,full_body=body,start=start,end=end,line_start=i+1,line_end=i+1,body=body[start:end],id=digest([sid,start,end]),created=0,active=1))
        def citation():
            cache={};return digest([KnowledgeStore._result(r,cache) for r in rows])
        profile=Profile.parse({'schema':1,'alias':'local-worker','model_hash':'a'*64,'runtime_hash':'b'*64,'host_hash':'c'*64,'config_hash':'d'*64,'context':8192,'output':512,'peaks':{x:{k:1 for k in ('ram','vram','commit','wddm')} for x in ('cold','warm','decode')}})
        request={'model':'local-worker','messages':[{'role':'user','content':'x'*200000}]}
        def normalize():return digest(normalize_body(request,profile))
        cases={}
        for name,fn in [('archive',archive),('citation',citation),('request_normalization',normalize)]:
            result=measured(fn,repeats)
            profiler=cProfile.Profile();t=time.perf_counter();value=profiler.runcall(fn);elapsed=time.perf_counter()-t
            if value!=result['output']:raise ContractError('profile changed workload output')
            stats=pstats.Stats(profiler);top=sorted(stats.stats.items(),key=lambda v:(-v[1][3],v[0]))[:20]
            result['cprofile']={'total_calls':stats.total_calls,'primitive_calls':stats.prim_calls,'wall_s':elapsed,'overhead_ratio_vs_unprofiled_median':elapsed/max(result['median_wall_s'],1e-12),
                'top_cumulative':[{'file':Path(k[0]).name,'line':k[1],'function':k[2],'calls':v[1],'self_s':v[2],'cumulative_s':v[3]} for k,v in top]}
            cases[name]=result
        traced=[];db.set_trace_callback(traced.append);archive();db.set_trace_callback(None)
        cases['archive']['sql_statements']=len(traced)
        cases['archive']['query_plans']=[db.execute('EXPLAIN QUERY PLAN '+q).fetchall() for q in traced if q.lstrip().upper().startswith('SELECT')]
    finally:db.close()
    # Direct RSS is not equivalent to full tree sampling; measure overhead separately.
    proc=psutil.Process();bare=[];samples=[]
    for _ in range(repeats):
        t=time.perf_counter();proc.memory_info();bare.append(time.perf_counter()-t)
        t=time.perf_counter();sample_tree(os.getpid());samples.append(time.perf_counter()-t)
    return {'schema':1,'scope':'synthetic software-only; no inference','python':sys.version.split()[0],'sqlite':sqlite3.sqlite_version,'platform':platform.platform(),'records':count,'repeats':repeats,'cases':cases,
            'profiler_overhead':{'rss_read_wall_s':bare,'tree_sample_wall_s':samples,'rss_read_median_s':statistics.median(bare),'tree_sample_median_s':statistics.median(samples)},'production_approved':False,'runtime_start_authorized':False}
