"""Explicit local JSON command interface. All context mutations use a revision CAS."""
import argparse, getpass, json, os, sqlite3, sys
from pathlib import Path
import httpx
from .common import ContractError, strict_json, canonical, reject_link
from .agent_store import AgentStore
from .agent_client import run, propose, advance
from .profiles import exact


def read_record(path):
    path=Path(path).absolute()
    for part in (path,*path.parents):reject_link(part)
    if not path.is_file():raise ContractError('command must be a regular file')
    with path.open('rb') as f:data=f.read(4*1024**2+1)
    if len(data)>4*1024**2:raise ContractError('command JSON size limit')
    return strict_json(data)


def dispatch(store,cmd,port,key=None):
    if not isinstance(cmd,dict):raise ContractError('command object required')
    action=cmd.get('action');w=cmd.get('workflow');a=cmd.get('agent');rev=cmd.get('revision')
    fields={'create':('config',),'get':(),'append':('revision','content'),'run':('revision',),'advance':('revision',),'tool-start':('revision',),'tool-deny':('revision','reason'),'tool-result':('revision','operation','content'),'uncertain':('revision','operation'),'reconcile':('revision','operation','note'),'complete':('revision','completion'),'compact-plan':('revision','keep'),'compact-extractive':('revision','keep','selections'),'context-preview':('revision','ids'),'compact-propose':('revision','keep'),'compact-review':('revision','keep','source_hash','summary','requirements'),'compact-apply':('revision','keep','source_hash','summary','reviewed'),'export':(),'events':('after','limit'),'overview':(),'recall':('query','k'),'select-memory':('revision','ids'),'govern-constraints':('revision','constraints','reviewed'),'retire-memory':('revision','id','reason','reviewed'),'memory-inventory':(),'reduce-output-budget':('revision','max_tokens','reviewed'),'promote-memory':('revision','category','content','sources','importance','supersedes','reviewed')}
    if action not in fields:raise ContractError('unknown agent action')
    exact(cmd,('action','workflow',*(() if action=='overview' else ('agent',)),*fields[action]))
    if action=='create':return store.create(w,a,cmd['config'])
    if action=='get':return store.get(w,a)
    if action=='recall':
        from .memory_recall import recall
        return recall(store,w,a,cmd['query'],cmd['k'])
    if action=='memory-inventory':return store.memory_inventory(w,a)
    if action=='reduce-output-budget':
        if cmd['reviewed'] is not True:raise ContractError('explicit budget reduction review required')
        return store.reduce_output_budget(w,a,rev,cmd['max_tokens'])
    if action=='retire-memory':
        if cmd['reviewed'] is not True:raise ContractError('explicit retirement review required')
        return store.retire_memory(w,a,rev,cmd['id'],cmd['reason'])
    if action=='promote-memory':
        if cmd['reviewed'] is not True:raise ContractError('explicit memory review required')
        return store.promote_memory(w,a,rev,cmd['category'],cmd['content'],cmd['sources'],cmd['importance'],cmd['supersedes'])
    if action=='select-memory':return store.select_memory(w,a,rev,cmd['ids'])
    if action=='govern-constraints':
        if cmd['reviewed'] is not True:raise ContractError('explicit constraint review required')
        return store.govern_constraints(w,a,rev,cmd['constraints'])
    if action=='append':return store.append_user(w,a,rev,cmd['content'])
    if action=='run':return run(store,w,a,rev,port,key)
    if action=='advance':return advance(store,w,a,rev,port,key)
    if action=='tool-start':return store.tool_start(w,a,rev)
    if action=='tool-deny':return store.deny_tool(w,a,rev,cmd['reason'])
    if action=='tool-result':return store.tool_result(w,a,rev,cmd['operation'],cmd['content'] if isinstance(cmd['content'],str) else canonical(cmd['content']).decode())
    if action=='uncertain':return store.uncertain(w,a,rev,cmd['operation'])
    if action=='reconcile':return store.reconcile_inference(w,a,rev,cmd['operation'],cmd['note'])
    if action=='complete':return store.complete(w,a,rev,cmd['completion'])
    if action=='compact-plan':return store.compact_plan(w,a,rev,cmd['keep'])
    if action=='context-preview':return store.context_preview(w,a,rev,cmd['ids'])
    if action=='compact-extractive':
        from .compression_review import extractive_proposal
        return extractive_proposal(store.compact_plan(w,a,rev,cmd['keep']),cmd['selections'])
    if action=='compact-propose':return propose(store,w,a,rev,cmd['keep'],port,key)
    if action=='compact-review':
        from .compression_review import review
        return review(store.compact_plan(w,a,rev,cmd['keep']),cmd['source_hash'],cmd['summary'],cmd['requirements'])
    if action=='compact-apply':
        if cmd['reviewed'] is not True:raise ContractError('explicit human summary review required')
        return store.compact_apply(w,a,rev,cmd['keep'],cmd['source_hash'],cmd['summary'])
    if action=='export':return store.export(w,a)
    if action=='events':return store.events(w,a,cmd['after'],cmd['limit'])
    return store.overview(w)


def main(argv=None):
    parser=argparse.ArgumentParser(description='ALIE local managed-agent JSON client (not an autonomous tool executor)')
    parser.add_argument('--db',type=Path,required=True);parser.add_argument('--command',type=Path,required=True);parser.add_argument('--port',type=int,default=8090)
    args=parser.parse_args(argv)
    try:
        cmd=read_record(args.command);key=None
        if isinstance(cmd,dict) and cmd.get('action') in ('run','advance','compact-propose'):key=os.environ.get('ALIE_LAB_KEY') or getpass.getpass('Lab client key: ')
        readonly=isinstance(cmd,dict) and cmd.get('action') in ('get','recall','overview','export','events','compact-plan','compact-review','memory-inventory','compact-extractive','context-preview')
        store=AgentStore.open_existing(args.db) if readonly else AgentStore(args.db)
        result=dispatch(store,cmd,args.port,key)
        print(json.dumps(result,ensure_ascii=True,indent=2));return 0
    except (ValueError,TypeError,KeyError,OSError,sqlite3.Error,httpx.HTTPError) as e:
        print(json.dumps({'error':str(e) if isinstance(e,ContractError) else type(e).__name__,'action':'inspect checkpoint before retry'}),file=sys.stderr);return 1

if __name__=='__main__':raise SystemExit(main())
