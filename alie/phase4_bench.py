"""Reproducible Phase 4 software benchmarks. No external search or real models.
Use the identical external copy against each reviewed release on PYTHONPATH.
The embedding fixture exercises actual SQLite/vec retrieval but is not model quality.
"""
import argparse
from contextlib import contextmanager, closing
import inspect
import json
import os
from pathlib import Path
import platform
import sqlite3
import statistics
import tempfile
import time


def run(extension, repeats=5):
    if not 3<=repeats<=10:raise ValueError('3–10 repeats required')
    from alie import __version__
    from alie.common import canonical, digest, sha256_file
    from alie.performance_eval import measured
    from alie.agent_store import AgentStore
    from alie.agent_client import advance
    from alie import memory_recall as mr, research_plan as rp, knowledge_cli as kc
    from alie.knowledge_store import KnowledgeStore
    from alie.knowledge_embed import embedding_identity
    from alie.knowledge_adaptive import retrieve
    ext=Path(extension).absolute();extension=(ext,sha256_file(ext))
    report={'schema':1,'version':__version__,'python':platform.python_version(),'sqlite':sqlite3.sqlite_version,'platform':platform.platform(),'logical_cpus':os.cpu_count(),'repeats':repeats,'scope':'synthetic local software workloads; actual SQLite and sqlite-vec; no model weights, network or native model tokens','cases':{}}
    cases=report['cases']
    for n in (100,1000,10000):
        # Real archive verification with minimal disposable SQLite archive/event
        # schema; the checkpoint is a fixed fixture, not a live agent database.
        with closing(sqlite3.connect(':memory:')) as db:
            db.executescript('CREATE TABLE agent_archive(workflow,agent,revision,payload,PRIMARY KEY(workflow,agent,revision)); CREATE TABLE agent_events(workflow,agent,revision,kind,detail); CREATE INDEX event_scope ON agent_events(workflow,agent,revision);')
            for start in range(0,n,100):
                messages=[{'role':'user','content':('target_symbol ' if i%20==0 else 'ordinary history ')+('retained original evidence abc def ghi '*10)+str(i)} for i in range(start,min(start+100,n))]
                archive={'messages':messages};rev=start*2
                db.execute('INSERT INTO agent_archive VALUES(?,?,?,?)',('w','a',rev,canonical(archive)))
                db.execute('INSERT INTO agent_events VALUES(?,?,?,?,?)',('w','a',rev+1,'compacted',canonical({'archive_hash':digest(archive)})))
            db.commit()
            class Fixture:
                @contextmanager
                def read(self):yield db
                def _load(self,*args):return {'revision':n*2}
                _archives=AgentStore._archives
            f=Fixture()
            def recall():return digest(mr.recall(f,'w','a','target_symbol',8))
            case=measured(recall,repeats);count=[0];original=mr.digest
            def observed(value):count[0]+=1;return original(value)
            mr.digest=observed
            try:recall()
            finally:mr.digest=original
            case.update(messages=n,individual_message_hashes=count[0]);cases[f'recall_{n}']=case
            first={'role':'user','content':'target_symbol '+('retained original evidence abc def ghi '*10)+'0'}
            mid=digest(['w','a',0,0,first]);state={'workflow':'w','agent':'a'}
            def resolve():return digest(mr.resolve(f,db,state,[mid]))
            case=measured(resolve,repeats);count[0]=0;mr.digest=observed
            try:resolve()
            finally:mr.digest=original
            case.update(messages=n,individual_message_hashes=count[0]);cases[f'resolve_{n}']=case
    class Research:
        web=True
        class Store:
            def cached_web(self,*args):return None
        store=Store()
        def call(self,name,args):
            if name=='knowledge_search':return {'results':[{'content':'Local evidence é '*200,'chunk_id':str(i)} for i in range(3)]}
            if name=='web_search':return {'results':[{'url':f'https://example.org/{i}','title':f'Fixture {i}','snippet':'A controlled result'} for i in range(4)]}
            if name=='web_fetch':return {'url':args['url'],'source_id':digest(args['url']),'evidence':[{'content':'External evidence '+str(i)+' x'*1600} for i in range(2)]}
            raise ValueError(name)
    def research():
        result=rp.research(Research(),'cache policy',True,2,0);result.pop('research_id');return digest(result)
    case=measured(research,repeats);original=rp.canonical;counts={'calls':0,'full_reports':0,'encoded_bytes':0}
    def observed(value):
        data=original(value);counts['calls']+=1;counts['encoded_bytes']+=len(data)
        if isinstance(value,dict) and 'research_id' in value:counts['full_reports']+=1
        return data
    rp.canonical=observed
    try:research()
    finally:rp.canonical=original
    case.update(counts);cases['research_report']=case
    with tempfile.TemporaryDirectory(prefix='alie-p4-bench-') as temp:
        root=Path(temp)
        def cfg():return {'model':'local-worker','system':'governed constraints','context_limit':8192,'max_tokens':256,'tools':[],'depends_on':[]}
        for n in (16,64):
            store=AgentStore(root/f'agent-{n}.db')
            for i in range(n):
                a=f'a{i:02}';store.create('w',a,cfg())
                if i:store.append_user('w',a,0,'large unrelated transcript '*180)
            def advice():return digest(advance(store,'w','a00',0,8090,'k'*40,lambda *a:(_ for _ in ()).throw(RuntimeError('unexpected model call'))))
            case=measured(advice,repeats);calls=[0];original=store._load
            def load(*args):calls[0]+=1;return original(*args)
            store._load=load
            try:advice()
            finally:store._load=original
            case.update(agents=n,checkpoint_validations=calls[0],model_calls=0);cases[f'advance_{n}']=case
        from alie import compression_review as compression
        if hasattr(compression,'extractive_proposal'):
            store=AgentStore(root/'extractive.db');store.create('w','a',cfg())
            store.govern_constraints('w','a',0,['Never modify schema without explicit approval'])
            for text,answer in [('Keep path src/config.py. '+'x'*4000,'Reviewed outcome '+'y'*4000),('Current work','Current answer')]:
                state=store.get('w','a');state=store.append_user('w','a',state['revision'],text);intent=store.begin('w','a',state['revision']);checkpoint=intent['checkpoint']
                response={'id':'fixture','model':'local-worker','choices':[{'index':0,'message':{'role':'assistant','content':answer},'finish_reason':'stop'}],'usage':{'prompt_tokens':100,'completion_tokens':10,'total_tokens':110}}
                state=store.commit('w','a',checkpoint['revision'],checkpoint['operation']['id'],response)
            plan=store.compact_plan('w','a',state['revision'],1);ref=next(k for k,v in plan['source'].items() if 'src/config.py' in str(v))
            proposal=compression.extractive_proposal(plan,[{'source':ref,'literal':'src/config.py'}]);unchanged=store.get('w','a')==state
            updated=store.compact_apply('w','a',state['revision'],1,proposal['source_hash'],proposal['summary'])
            report['extractive']={'archived_bytes':proposal['archived_bytes'],'replacement_bytes':proposal['replacement_bytes'],'model_calls':proposal['model_calls'],'proposal_read_only':unchanged,'constraints_preserved':updated['constraints']==state['constraints'],'archive_original_preserved':'src/config.py' in str(store.export('w','a')['archives']),'native_tokens_measured':False,'semantic_fidelity_verified':False,'scope':'operator-selected literal; controlled store only'}
        spec={'root':'fixture','files':{'model.onnx':'a'*64},'package_version':'fixture','model':'BAAI/bge-small-en-v1.5'}
        model=embedding_identity(spec);inputs=[]
        topics=[('cache invalidation','expire stored entries'),('database transactions','commit rollback atomically'),('request authorization','verify caller permissions'),('memory archive','historic conversation recall')]
        def embedding(text):
            i=next((i for i,pair in enumerate(topics) if any(phrase in text for phrase in pair)),4)
            return [float(j==i) for j in range(5)]
        def worker(cmd,timeout):
            inputs.append(len(cmd['items']));return {'model':model,'dim':5,'vectors':[embedding(x) for x in cmd['items']]}
        original=kc.worker;kc.worker=worker
        try:
            observed=[];payload_hashes=[]
            for i in range(repeats):
                s=KnowledgeStore(root/f'repeated-{i}.db','w',extension);tools=kc.Tools(s,embedding=spec)
                sid=s.ingest('document','repeat','Repeat','a'*140000,'test')['source_id'];inputs.clear()
                start=time.perf_counter();r=tools.index(sid);elapsed=time.perf_counter()-start
                with s.connect() as db:payload_hashes.append(digest([(x['chunk'],x['dim'],x['data'].hex()) for x in db.execute('SELECT chunk,dim,data FROM embeddings ORDER BY chunk')]))
                observed.append({'seconds':elapsed,'chunks':r['embedded_chunks'],'computed':r['computed_chunks'],'reused':r['reused_chunks'],'worker_inputs':sum(inputs)})
            if len(set(payload_hashes))!=1:raise RuntimeError('embedding fixture output changed')
            cases['duplicate_embedding']={'observations':observed,'median_wall_s':statistics.median(x['seconds'] for x in observed),'output':payload_hashes[0],'chunks':observed[0]['chunks'],'worker_inputs':observed[0]['worker_inputs'],'scope':'mock embedding computation; real SQLite vector publication'}
            s=KnowledgeStore(root/'retrieval.db','w',extension);tools=kc.Tools(s,embedding=spec)
            labels=[]
            for i,(term,paraphrase) in enumerate(topics):
                locators=[]
                for j in range(3):
                    locator=f'topic-{i}-{j}';locators.append(locator)
                    sid=s.ingest('document',locator,f'Fixture {i} {j}',f'{term} policy variant {j}.','test')['source_id'];tools.index(sid)
                labels += [{'id':f'exact-{i}','query':term,'relevant_locators':locators},{'id':f'paraphrase-{i}','query':paraphrase,'relevant_locators':locators}]
            labels += [{'id':f'absent-{i}','query':f'unrelated nonexistent concept {i}','relevant_locators':[]} for i in range(4)]
            def evaluation(auto):
                import math
                rows=[];inputs.clear()
                for c in labels:
                    options={'query':c['query'],'k':3,'budget':24000,'semantic':True}
                    if auto:options['lexical_first']=True
                    start=time.perf_counter();r=tools.call('adaptive_search',options);elapsed=time.perf_counter()-start
                    targets=set(c['relevant_locators']);seen=set();gains=[];locators=[]
                    for row in r['results']:
                        loc=row['locator'];gains.append(int(loc in targets and loc not in seen));seen.add(loc);locators.append(loc)
                    rows.append({'id':c['id'],'locators':locators,'seconds':elapsed,'semantic_executed':r['semantic_executed'],'recall':sum(gains)/len(targets) if targets else None,'precision':sum(gains)/3 if targets else None,'mrr':next((1/(i+1) for i,v in enumerate(gains) if v),0) if targets else None,'ndcg':sum(v/math.log2(i+2) for i,v in enumerate(gains))/sum(1/math.log2(i+2) for i in range(min(3,len(targets)))) if targets else None,'abstained':not locators if not targets else None})
                positive=[r for r in rows if r['recall'] is not None];negative=[r for r in rows if r['abstained'] is not None]
                return {'queries':len(rows),'query_embedding_inputs':sum(inputs),'median_wall_s':statistics.median(x['seconds'] for x in rows),'recall':statistics.mean(x['recall'] for x in positive),'precision':statistics.mean(x['precision'] for x in positive),'mrr':statistics.mean(x['mrr'] for x in positive),'ndcg':statistics.mean(x['ndcg'] for x in positive),'negative_abstention':statistics.mean(x['abstained'] for x in negative),'rows':rows}
            report['retrieval']={'labels':labels,'labels_sha256':digest(labels),'scope':'deterministic vector fixture, not a semantic model evaluation','semantic_requested':evaluation(False)}
            if 'lexical_first' in inspect.signature(retrieve).parameters:report['retrieval']['lexical_first']=evaluation(True)
        finally:kc.worker=original
    return report


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--extension',type=Path,required=True);parser.add_argument('--out',type=Path,required=True);parser.add_argument('--repeats',type=int,default=5);a=parser.parse_args()
    from alie.common import reject_link
    out=a.out.absolute()
    for p in (out,*out.parents):reject_link(p)
    if out.exists():raise ValueError('new evidence output required')
    result=run(a.extension,a.repeats)
    with out.open('x',encoding='utf-8') as f:json.dump(result,f,indent=2,ensure_ascii=False)

if __name__=='__main__':main()
