"""M1 native token-count parity probe: standalone, already-loaded isolated runtime only."""
from .common import ContractError
from .probe import bounded_json, chat, MODEL, TOOL

def get_json(client,path):
    with client.stream('GET',path) as r:return bounded_json(r)

def idle_slot(client):
    slots=get_json(client,'/slots')
    if not isinstance(slots,list) or len(slots)!=1 or slots[0].get('is_processing') is not False:
        raise ContractError('runtime is not observed idle in a single slot')
    ctx=slots[0].get('n_ctx')
    if type(ctx) is not int or ctx<=0:raise ContractError('invalid slot context')
    return ctx

def parity(client):
    # No cold-start route, no startup, no swap proxy. Lab direct baseline only.
    if get_json(client,'/health').get('status')!='ok':raise ContractError('runtime not ready')
    if [m['id'] for m in get_json(client,'/v1/models')['data']]!=[MODEL]:raise ContractError('wrong runtime identity')
    cases=[{'model':MODEL,'messages':[{'role':'system','content':'Be concise.'},{'role':'user','content':'Reply OK.'}],'max_tokens':64,'temperature':0,'stream':False,'cache_prompt':False},
           {'model':MODEL,'messages':[{'role':'user','content':'Call lookup_demo with key alpha.'}],'tools':[TOOL],'tool_choice':{'type':'function','function':{'name':'lookup_demo'}},'max_tokens':512,'temperature':0,'stream':False,'cache_prompt':False}]
    rows=[]
    for i,body in enumerate(cases):
        ctx=idle_slot(client)
        with client.stream('POST','/v1/chat/completions/input_tokens',json=body) as r: count=bounded_json(r).get('input_tokens')
        if type(count) is not int or count<1 or count+body['max_tokens']>ctx:raise ContractError('invalid or excessive token budget')
        result=chat(client,body)
        idle_slot(client) # observation only, not process ownership or cancellation proof
        usage=result['usage'] or {}; observed=usage.get('prompt_tokens')
        passed=observed==count and (not body.get('tools') or result['tool_calls']==1)
        rows.append({'case':i,'counted':count,'observed':observed,'passed':passed})
        if not passed:break
    return {'status':'LAB_ONLY','checks':rows,'production_qualified':False}
