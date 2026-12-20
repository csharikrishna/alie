"""Bounded sequential switch probe. No real tools or commands executed."""
from .common import ContractError, digest
from .probe import bounded_json, chat, local_client, TOOL


def probe(client):
    rows=[]
    def check(name,fn):
        try: rows.append({'case':name,'passed':True,'result':fn()});return True
        except Exception as e:rows.append({'case':name,'passed':False,'error_type':type(e).__name__});return False
    def catalog():
        with client.stream('GET','/v1/models') as r:v=bounded_json(r)
        ids=[m['id'] for m in v['data']]
        if sorted(ids)!=['local-architect','local-worker']:raise ContractError('dual catalog mismatch')
        return {'aliases':ids}
    def private():
        with client.stream('GET','/running') as r:
            if r.status_code not in (401,403,404):raise ContractError('management boundary exposed')
            return {'status':r.status_code}
    def generation(alias,tool):
        p={'model':alias,'messages':[{'role':'user','content':'Call lookup_demo with key alpha.' if tool else 'Reply with OK.'}],'max_tokens':512 if tool else 64,'stream':True,'temperature':0}
        if tool:p.update(tools=[TOOL],tool_choice={'type':'function','function':{'name':'lookup_demo'}})
        result=chat(client,p)
        if tool and result['tool_calls']!=1:raise ContractError('required synthetic tool missing')
        if not tool and (result['finish_reason']!='stop' or not result['content_chars']):raise ContractError('text completion failed')
        return dict(result,request_hash=digest(p),alias=alias)
    complete=check('catalog',catalog) and check('admin_denied',private)
    if complete:
        for alias,tool in [('local-worker',False),('local-worker',True),('local-architect',False),('local-architect',True),('local-worker',False)]:
            if not check(alias+('-tool' if tool else '-text'),lambda a=alias,t=tool:generation(a,t)):
                complete=False;break
    return {'schema':1,'mode':'DUAL_LAB_ONLY','completed':complete,'checks':rows,'production_approved':False,'limitations':['Actual protocol calls only; no repository task success or physical GPU provenance inferred','Elapsed times include queueing, switching, prefill, decode and reconciliation']}


def run(port,key):
    with local_client(port,key) as client:return probe(client)
