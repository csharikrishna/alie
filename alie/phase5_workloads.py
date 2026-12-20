"""Private external workload harness for reviewed v0.2+ ALIE trees.
Runs via phase5_compare in an isolated interpreter. No model execution.
"""
import argparse
from contextlib import closing, contextmanager
import hashlib
import inspect
import json
import os
from pathlib import Path
import platform
import sqlite3
import statistics
import subprocess
import runpy
import sys
import tempfile
import time
import tracemalloc


def measured(fn, repeats=5):
    expected=fn(); wall=[]; cpu=[]
    for _ in range(repeats):
        t=time.perf_counter(); c=time.process_time(); result=fn()
        wall.append(time.perf_counter()-t);cpu.append(time.process_time()-c)
        if result!=expected:raise RuntimeError('unstable benchmark output')
    tracemalloc.start()
    try:
        if fn()!=expected:raise RuntimeError('unstable benchmark output')
        peak=tracemalloc.get_traced_memory()[1]
    finally:tracemalloc.stop()
    return {'output':expected,'wall_s':wall,'cpu_s':cpu,'median_wall_s':statistics.median(wall),
            'median_cpu_s':statistics.median(cpu),'python_peak_traced_bytes':peak}


def run(extension):
    from alie import __version__
    from alie.common import canonical,digest,sha256_file
    from alie.agent_store import AgentStore
    from alie.knowledge_store import KnowledgeStore
    from alie.profiles import Profile
    from alie.requests import normalize_body
    from alie.state_backup import snapshot_state
    from alie import memory_recall as mr
    import psutil
    ext=(Path(extension).absolute(),sha256_file(Path(extension)))
    cases={}; report={'schema':1,'version':__version__,'platform':platform.platform(),'python':platform.python_version(),
        'sqlite':sqlite3.sqlite_version,'harness_sha256':sha256_file(Path(__file__)),
        'extension_sha256':ext[1],'gateway_harness_sha256':sha256_file(Path(__file__).with_name('phase3_gateway_bench.py')),'cases':cases,'scope':'synthetic software workloads; actual SQLite and native sqlite-vec'}
    for n in (100,1000,10000):
        with closing(sqlite3.connect(':memory:')) as db:
            db.executescript('CREATE TABLE agent_archive(workflow,agent,revision,payload,PRIMARY KEY(workflow,agent,revision)); CREATE TABLE agent_events(workflow,agent,revision,kind,detail); CREATE INDEX event_scope ON agent_events(workflow,agent,revision);')
            a={'messages':[{'content':'historical record'}]};p=canonical(a);d=canonical({'archive_hash':digest(a)})
            db.executemany('INSERT INTO agent_archive VALUES(?,?,?,?)',(('w','a',i*2,p) for i in range(n)))
            db.executemany('INSERT INTO agent_events VALUES(?,?,?,?,?)',(('w','a',i*2+1,'compacted',d) for i in range(n)))
            def archive():return sum(r['revision'] for r in AgentStore._archives(None,db,'w','a'))
            case=measured(archive);count=[0]
            def trace(_):count[0]+=1
            db.set_trace_callback(trace);archive();db.set_trace_callback(None);case['sql_statements']=count[0];cases[f'archive_{n}']=case
        with closing(sqlite3.connect(':memory:')) as db:
            db.executescript('CREATE TABLE agent_archive(workflow,agent,revision,payload,PRIMARY KEY(workflow,agent,revision)); CREATE TABLE agent_events(workflow,agent,revision,kind,detail); CREATE INDEX event_scope ON agent_events(workflow,agent,revision);')
            for start in range(0,n,100):
                a={'messages':[{'role':'user','content':('target_symbol ' if i%20==0 else 'ordinary history ')+'retained evidence '*20+str(i)} for i in range(start,min(start+100,n))]}
                rev=start*2;db.execute('INSERT INTO agent_archive VALUES(?,?,?,?)',('w','a',rev,canonical(a)));db.execute('INSERT INTO agent_events VALUES(?,?,?,?,?)',('w','a',rev+1,'compacted',canonical({'archive_hash':digest(a)})))
            db.commit()
            class Fixture:
                @contextmanager
                def read(self):yield db
                tx=read  # legacy recall used a transaction adapter named tx
                def _load(self,*args):return {'revision':n*2}
                _archives=AgentStore._archives
            f=Fixture()
            def recall():return digest(mr.recall(f,'w','a','target_symbol',8))
            case=measured(recall);count=[0];original=mr.digest
            def observed(value):count[0]+=1;return original(value)
            mr.digest=observed
            try:recall()
            finally:mr.digest=original
            case['individual_message_hashes']=count[0];cases[f'recall_{n}']=case
    supports_cache='cache' in inspect.signature(KnowledgeStore._result).parameters
    for n in (1000,10000,40000):
        line='needle abc\n';body=line*n;h=hashlib.sha256(body.encode()).hexdigest();ident=['w','code','x','t',h,h,'text'];sid=digest(ident)
        rows=[]
        for i in range(12):
            start=i*len(line);end=start+len(line)-1
            rows.append(dict(zip(('workspace','kind','locator','title','sha','raw_sha','parser'),ident),source=sid,full_body=body,start=start,end=end,line_start=i+1,line_end=i+1,body=body[start:end],id=digest([sid,start,end]),created=0,active=1))
        def citation():
            cache={};return digest([KnowledgeStore._result(r,cache) if supports_cache else KnowledgeStore._result(r) for r in rows])
        cases[f'citation_{n}']=measured(citation)
    profile=Profile.parse({'schema':1,'alias':'local-worker','model_hash':'a'*64,'runtime_hash':'b'*64,'host_hash':'c'*64,'config_hash':'d'*64,'context':8192,'output':512,'peaks':{x:{k:1 for k in ('ram','vram','commit','wddm')} for x in ('cold','warm','decode')}})
    for n in (1000,200000):
        req={'model':'local-worker','messages':[{'role':'user','content':'x'*n}]};cases[f'normalize_{n}']=measured(lambda:digest(normalize_body(req,profile)))
    with tempfile.TemporaryDirectory(prefix='alie-comparison-') as temp:
        root=Path(temp)
        def cfg(deps=()):return {'model':'local-worker','system':'governed constraints','context_limit':8192,'max_tokens':256,'tools':[],'depends_on':list(deps)}
        for n in (16,64):
            store=AgentStore(root/f'agents-{n}.db');parents=[f'a{i:02}' for i in range(n//4)]
            for name in parents:store.create('w',name,cfg());store.append_user('w',name,0,'x'*12000)
            for i in range(len(parents),n):store.create('w',f'a{i:02}',cfg(parents))
            def overview():return digest(store.overview('w'))
            case=measured(overview);count=[0];original=store._load
            def observed(*args):count[0]+=1;return original(*args)
            store._load=observed
            try:overview()
            finally:store._load=original
            case['checkpoint_validations']=count[0];cases[f'overview_{n}']=case
        # Actual storage, lexical and native vector retrieval, with identical
        # frozen labels and canonical citation locators independent of timestamps.
        for n in (100,1000):
            store=KnowledgeStore(root/f'knowledge-{n}.db','w',ext)
            for i in range(n):
                topic=f'topic{i:04d}';sid=store.ingest('document',topic,topic,f'{topic} unique documented evidence.','text')['source_id']
                ids=store.active_chunks(sid);store.add_vectors(sid,'a'*64,2,{cid:[1.,0.] if i==0 else [0.,1.] for cid,_ in ids})
            def lexical():return digest([(r['locator'],r['chunk_id'],r['content']) for r in store.search('topic0000',3)['results']])
            def hybrid():return digest([(r['locator'],r['chunk_id'],r['content']) for r in store.search('topic0000',3,('a'*64,2,[1.,0.]))['results']])
            assert store.search('topic0000',3)['results'][0]['locator']=='topic0000'
            assert not store.search('absentnevertopic',3)['results']
            cases[f'lexical_{n}']=measured(lexical);cases[f'hybrid_{n}']=measured(hybrid)
            cases[f'lexical_{n}']['database_bytes']=store.path.stat().st_size
        store=AgentStore(root/'backup-source.db');store.create('w','a',cfg());store.append_user('w','a',0,'preserved backup evidence')
        expected=digest(store.get('w','a'));index=[0]
        def backup():
            index[0]+=1;p=root/f'backup-{index[0]}.db';snapshot_state(store.path,p,'agent')
            restored=AgentStore(p);actual=digest(restored.get('w','a'))
            if actual!=expected:raise RuntimeError('backup output mismatch')
            return actual
        cases['backup_restore']=measured(backup,3)
        p=psutil.Process();handles=p.num_handles if sys.platform=='win32' else p.num_fds
        before=handles();rss=[p.memory_info().rss]
        for _ in range(5):
            for _ in range(50):store.get('w','a')
            rss.append(p.memory_info().rss)
        report['cleanup']={'operations':250,'handles_before':before,'handles_after':handles(),'rss_bytes':rss,'note':'allocator retention is not proof of a leak'}
    # Identical trusted fixture driver from the controlling release. It runs
    # each version's actual gateway with the same reviewed local TCP fixture.
    gateway=runpy.run_path(str(Path(__file__).with_name('phase3_gateway_bench.py')))['run'](30)
    report['gateway']=gateway
    cases['gateway_text']={'output':{'text_successful':gateway['successful'],'tool_validated':True},
        'wall_s':gateway['latency_s'],'median_wall_s':gateway['median_text_latency_s'],
        'rss_bytes':gateway['stages']['initialized']['rss_bytes']}
    # Measure actual fresh CLI launches, not import-only microbenchmarks. The
    # version string differs intentionally; the output contract is identical.
    root=Path.cwd();snippet="import sys,json,time,psutil;sys.path.insert(0,sys.argv[1]);from alie.cli import main; main(['version']);print(json.dumps({'rss_bytes':psutil.Process().memory_info().rss}))"
    times=[];rss=[]
    for i in range(6):
        start=time.perf_counter();r=subprocess.run([sys.executable,'-I','-B','-c',snippet,str(root)],cwd=root,check=True,capture_output=True,text=True,timeout=30);elapsed=time.perf_counter()-start
        lines=r.stdout.strip().splitlines();version=json.loads('\n'.join(lines[:-1]));mem=json.loads(lines[-1])
        if version!={'version':__version__,'production_approved':False}:raise RuntimeError('unexpected version command output')
        if i:times.append(elapsed);rss.append(mem['rss_bytes'])
    cases['fresh_cli_version']={'output':{'version_contract_valid':True,'production_approved':False},'wall_s':times,'median_wall_s':statistics.median(times),'rss_bytes':int(statistics.median(rss)),'rss_observations_bytes':rss}
    return report

if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--extension',type=Path,required=True);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    with a.out.open('x',encoding='utf-8') as f:json.dump(run(a.extension),f,sort_keys=True,allow_nan=False)
