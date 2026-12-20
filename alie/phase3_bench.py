"""Reproducible Phase 3 comparisons on synthetic, disposable local databases.

Run identical script in each reviewed source tree with that tree on PYTHONPATH.
No model weights, network, production data, or permanent caches are involved.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path
import platform
import sqlite3
import statistics
import subprocess
import sys
import tempfile
import time
from contextlib import closing


def vector_workload(root,repeats):
    from alie.knowledge_store import KnowledgeStore
    from alie.common import digest
    from alie.performance_eval import measured
    from contextlib import contextmanager
    import psutil
    knowledge=KnowledgeStore(root/'vectors.db','w')
    r=knowledge.ingest('document','vectors','Vectors','synthetic vector evidence 0123456789\n'*4000,'text')
    ids=knowledge.active_chunks(r['source_id']);items={cid:[1.0]*384 for cid,_ in ids}
    def vectors():
        knowledge.add_vectors(r['source_id'],'a'*64,384,items)
        with knowledge.connect() as db:
            return digest([(row['chunk'],row['dim'],hashlib.sha256(row['data']).hexdigest()) for row in db.execute('SELECT chunk,dim,data FROM embeddings ORDER BY chunk')])
    case=measured(vectors,repeats)
    changes=[];original=knowledge.connect
    @contextmanager
    def tracked(*args,**kw):
        with original(*args,**kw) as db:
            initial=db.total_changes;yield db;changes.append(db.total_changes-initial)
    knowledge.connect=tracked
    proc=psutil.Process()
    with closing(sqlite3.connect(knowledge.path.as_uri()+'?mode=ro',uri=True)) as reader:
        version=reader.execute('PRAGMA data_version').fetchone()[0]
        try:io_before=proc.io_counters().write_bytes
        except (psutil.Error,AttributeError,NotImplementedError):io_before=None
        knowledge.add_vectors(r['source_id'],'a'*64,384,items)
        try:io_after=proc.io_counters().write_bytes
        except (psutil.Error,AttributeError,NotImplementedError):io_after=None
        unchanged_version=reader.execute('PRAGMA data_version').fetchone()[0]
    case.update(vectors=len(ids),dim=384,payload_bytes=len(ids)*384*4,identical_vector_rows_changed=changes[-1],observer_data_version_delta=unchanged_version-version,process_write_bytes_delta=io_after-io_before if io_before is not None and io_after is not None else None)
    return case


def run(repeats=3):
    if not 3<=repeats<=10:raise ValueError('3–10 repetitions required')
    from alie import __version__
    from alie.agent_store import AgentStore
    from alie.common import digest
    from alie.knowledge_store import KnowledgeStore
    from alie.knowledge_repository import sync_repository
    from alie.performance_eval import measured
    import psutil
    result={'schema':1,'version':__version__,'python':platform.python_version(),'sqlite':sqlite3.sqlite_version,'platform':platform.platform(),'logical_cpus':os.cpu_count(),'repeats':repeats,'scope':'software-only synthetic workloads; no model inference','cases':{}}
    cases=result['cases'];proc=psutil.Process()
    def config(deps=()):return {'model':'local-worker','system':'test governed instructions','context_limit':8192,'max_tokens':256,'tools':[],'depends_on':list(deps)}
    def trace(fn):
        # Separate diagnostic run; do not retain expanded SQL or private data.
        count=0
        def callback(_):
            nonlocal count;count+=1
        return callback,lambda:count
    with tempfile.TemporaryDirectory(prefix='alie-phase3-bench-') as tmp:
        root=Path(tmp)
        for n in (16,32,64):
            store=AgentStore(root/f'agents-{n}.db');parents=[f'a{i:02d}' for i in range(n//4)]
            for name in parents:
                store.create('w',name,config());store.append_user('w',name,0,'x'*12000)
            for i in range(len(parents),n):store.create('w',f'a{i:02d}',config(parents))
            def overview():return digest(store.overview('w'))
            case=measured(overview,repeats)
            original=store._load;calls=[0]
            def count_load(*args):calls[0]+=1;return original(*args)
            store._load=count_load
            try:overview()
            finally:store._load=original
            case.update(checkpoint_loads=calls[0],agents=n,edges=len(parents)*(n-len(parents)));cases[f'overview_{n}']=case
        for n in (100,1000,10000):
            with closing(sqlite3.connect(':memory:')) as db:
                db.executescript('CREATE TABLE agent_states(workflow,agent,payload,PRIMARY KEY(workflow,agent));CREATE TABLE agent_archive(workflow,agent,revision,payload,PRIMARY KEY(workflow,agent,revision));CREATE TABLE agent_events(workflow,agent,seq,detail);CREATE INDEX event_scope ON agent_events(workflow,agent,seq);')
                for table,sql in [('agent_states','INSERT INTO agent_states VALUES(?,?,?)'),('agent_archive','INSERT INTO agent_archive VALUES(?,?,?,?)'),('agent_events','INSERT INTO agent_events VALUES(?,?,?,?)')]:
                    rows=[(f'w{i%16}',f'a{i}',b'x'*128) if table=='agent_states' else (f'w{i%16}','a',i,b'x'*128) for i in range(n)]
                    db.executemany(sql,rows)
                def quota():store._limits(db,'w0');return True
                case=measured(quota,repeats);cb,total=trace(quota);db.set_trace_callback(cb);quota();db.set_trace_callback(None);case['sql_statements']=total();cases[f'quota_{n}_per_table']=case
        for n in (16,64):
            repo=root/f'repo-{n}';repo.mkdir();subprocess.run(['git','init','-q',str(repo)],check=True,timeout=20)
            for i in range(n):(repo/f'f{i:03d}.txt').write_text((f'file {i:03d} synthetic evidence 0123456789\n')*400,encoding='utf-8')
            subprocess.run(['git','-C',str(repo),'add','.'],check=True,timeout=20)
            knowledge=KnowledgeStore(root/f'knowledge-{n}.db','w');first=sync_repository(knowledge,repo,'bench')
            def synchronize():
                r=sync_repository(knowledge,repo,'bench')
                if r['unchanged']!=n or r['changed_source_ids'] or r['deactivated_source_ids']:raise RuntimeError('unexpected sync mutation')
                return r['snapshot_hash']
            case=measured(synchronize,repeats);case.update(files=n,tracked_bytes=sum(p.stat().st_size for p in repo.glob('*.txt')),sqlite_bytes=knowledge.path.stat().st_size);cases[f'unchanged_repo_{n}']=case
        cases['vector_write']=vector_workload(root,repeats)
        # Real database and actual migration, not an invented query plan.
        from alie.migrations import migrate_copy
        old=AgentStore(root/'query-plan.db');old.create('w','a',config())
        old.append_user('w','a',0,'test')
        migrated=root/'query-plan-v1.db';migrate_copy(old.path,migrated,'agent',offline_reviewed=True)
        query="SELECT revision,detail FROM agent_events WHERE workflow=? AND agent=? AND kind='compacted' ORDER BY revision"
        result['actual_query_plans']={}
        for name,path in [('legacy',old.path),('migrated',migrated)]:
            with closing(sqlite3.connect(path.as_uri()+'?mode=ro',uri=True)) as db:
                result['actual_query_plans'][name]={'version':db.execute('PRAGMA user_version').fetchone()[0],'plan':db.execute('EXPLAIN QUERY PLAN '+query,('w','a')).fetchall()}
        handles=proc.num_handles if sys.platform=='win32' else proc.num_fds
        start=handles();rss=[proc.memory_info().rss]
        for _ in range(5):
            for _ in range(50):old.get('w','a')
            rss.append(proc.memory_info().rss)
        result['cleanup']={'operations':250,'handles_before':start,'handles_after':handles(),'rss_bytes':rss,'note':'allocator retention is not proof of a leak'}
    # Same fresh interpreter and workload, first tool validation measured separately.
    snippet="""import json,time,sys,psutil
p=psutil.Process();t=time.perf_counter();import alie.lab_service;import alie.agent_store;from alie.requests import tools_check
base={'import_s':time.perf_counter()-t,'rss_import':p.memory_info().rss,'schema_loaded_at_import':'jsonschema' in sys.modules};t=time.perf_counter();tools_check([]);base.update(text_only_s=time.perf_counter()-t,rss_text_only=p.memory_info().rss);t=time.perf_counter();tools_check([{'type':'function','function':{'name':'x','parameters':{'type':'object'}}}]);base.update(first_tool_s=time.perf_counter()-t,rss_tool=p.memory_info().rss);print(json.dumps(base))"""
    obs=[]
    for i in range(repeats+1):
        p=subprocess.run([sys.executable,'-B','-c',snippet],capture_output=True,text=True,check=True,timeout=30,env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1'))
        if i:obs.append(json.loads(p.stdout))
    cases['fresh_gateway_import']={'observations':obs,**{f'median_{k}':statistics.median(x[k] for x in obs) for k in obs[0] if k!='schema_loaded_at_import'}}
    return result


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--out',type=Path,required=True);parser.add_argument('--repeats',type=int,default=3);parser.add_argument('--vector-only',action='store_true');args=parser.parse_args()
    if not 3<=args.repeats<=10:parser.error('3–10 repetitions required')
    if args.vector_only:
        from alie import __version__
        with tempfile.TemporaryDirectory(prefix='alie-vector-bench-') as tmp:
            result={'version':__version__,'python':platform.python_version(),'sqlite':sqlite3.sqlite_version,'platform':platform.platform(),'scope':'synthetic SQLite vector publication; no embedding inference','case':vector_workload(Path(tmp),args.repeats)}
    else:result=run(args.repeats)
    with args.out.open('x',encoding='utf-8') as f:json.dump(result,f,indent=2,sort_keys=True)
