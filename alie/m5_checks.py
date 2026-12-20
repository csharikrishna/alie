"""Read-only security probe and sequential lab soak. No tool execution, replay or promotion."""
import time
from pathlib import Path
from .common import ContractError, atomic_write, canonical, digest, require_sha, reject_link
from .profiles import integer, number
from .probe import bounded_json, chat, TOOL, local_client

ALIASES=('local-worker','local-architect')


SECURITY_STATUSES={
    'unauthorized /health':{401}, 'unauthorized /v1/models':{401},
    'unauthorized generation':{401}, 'duplicate auth':{401},
    **{'private '+p:{401,403,404,405} for p in ('/running','/slots','/docs','/openapi.json','/api/models/unload/local-worker','/upstream/local-worker/v1/chat/completions/input_tokens')},
    'unknown alias':{400}, 'duplicate JSON':{400}, 'compressed input':{415}, 'wrong media type':{415},
    'exact catalog':None, 'lab mode':None,
}


def security_evidence_valid(record):
    if not isinstance(record,dict) or record.get('schema')!=1 or record.get('completed') is not True or record.get('production_approved') is not False:return False
    rows=record.get('checks')
    if not isinstance(rows,list) or len(rows)!=len(SECURITY_STATUSES):return False
    seen=set()
    for row in rows:
        if not isinstance(row,dict) or row.get('passed') is not True:return False
        case=row.get('case')
        if not isinstance(case,str) or case in seen or case not in SECURITY_STATUSES:return False
        seen.add(case);statuses=SECURITY_STATUSES[case]
        if statuses is None:
            if set(row)!= {'case','passed'}:return False
        elif set(row)!= {'case','status','passed'} or type(row['status']) is not int or row['status'] not in statuses:return False
    return True


def soak_payload(alias,tool):
    if alias not in ALIASES or type(tool) is not bool:raise ContractError('invalid soak case')
    payload={'model':alias,'messages':[{'role':'user','content':'Call lookup_demo with key alpha.' if tool else 'Reply with OK.'}],'stream':True,'stream_options':{'include_usage':True},'max_tokens':512 if tool else 64,'temperature':0}
    if tool:payload.update(tools=[TOOL],tool_choice={'type':'function','function':{'name':'lookup_demo'}})
    return payload


def security_probe(client, aliases):
    if tuple(aliases) not in ((ALIASES[0],), ALIASES):raise ContractError('unsupported security probe catalog')
    rows=[]
    body={'model':aliases[0],'messages':[{'role':'user','content':'Synthetic probe'}],'max_tokens':16}
    def check(name,method,path,allowed,**kw):
        with client.stream(method,path,**kw) as r:
            status=r.status_code
        rows.append({'case':name,'status':status,'passed':status in allowed})
        return status in allowed
    for path in ('/health','/v1/models'):
        check('unauthorized '+path,'GET',path,{401},headers={'Authorization':''})
    check('unauthorized generation','POST','/v1/chat/completions',{401},headers={'Authorization':''},json=body)
    check('duplicate auth','GET','/v1/models',{401},headers=[('Authorization',client.headers['Authorization']),('Authorization',client.headers['Authorization'])])
    for method,path in [('GET','/running'),('GET','/slots'),('GET','/docs'),('GET','/openapi.json'),('POST','/api/models/unload/local-worker'),('POST','/upstream/local-worker/v1/chat/completions/input_tokens')]:
        check('private '+path,method,path,{401,403,404,405},**({'json':{}} if method=='POST' else {}))
    check('unknown alias','POST','/v1/chat/completions',{400},json=dict(body,model='unregistered'))
    check('duplicate JSON','POST','/v1/chat/completions',{400},content=b'{"model":"x","model":"y"}',headers={'Content-Type':'application/json'})
    check('compressed input','POST','/v1/chat/completions',{415},content=b'not compressed',headers={'Content-Type':'application/json','Content-Encoding':'gzip'})
    check('wrong media type','POST','/v1/chat/completions',{415},content=b'not JSON',headers={'Content-Type':'text/plain'})
    with client.stream('GET','/v1/models') as r: catalog=bounded_json(r)
    rows.append({'case':'exact catalog','passed':sorted(x['id'] for x in catalog['data'])==sorted(aliases)})
    with client.stream('GET','/health') as r: health=bounded_json(r)
    rows.append({'case':'lab mode','passed':health.get('status')=='READY' and health.get('busy') is False and health.get('production_approved') is False})
    return {'schema':1,'checks':rows,'completed':all(r['passed'] for r in rows),'production_approved':False}


def health_identity(client, plan_id, host_hash):
    with client.stream('GET','/health') as r:h=bounded_json(r)
    if (h.get('status')!='READY' or h.get('busy') is not False or h.get('mode')!='lab_only' or h.get('production_approved') is not False or h.get('plan_id')!=plan_id or h.get('host_hash')!=host_hash):
        raise ContractError('health identity or idle state invalid')
    require_sha(h.get('instance_id'),32);integer(h.get('epoch'),1)
    return {'instance_id':h['instance_id'],'epoch':h['epoch']}



def validate_completion_metrics(reply, payload, *, strict=True):
    """Validate measured work, not just successful HTTP or a nonempty usage object.

    Short legacy accelerated fixtures may omit timing/prompt count. Sustained
    collectors and benchmarks always require complete native accounting.
    """
    if not isinstance(reply,dict):raise ContractError('invalid completion evidence')
    tool=bool(payload.get('tools'))
    if type(reply.get('tool_calls')) is not int or reply['tool_calls']!=int(tool) or reply.get('finish_reason')!=('tool_calls' if tool else 'stop'):
        raise ContractError('unexpected probe completion')
    if not tool:integer(reply.get('content_chars'),1)
    usage=reply.get('usage')
    if not isinstance(usage,dict):raise ContractError('missing usage')
    ct=integer(usage.get('completion_tokens'),1,payload['max_tokens'])
    if strict or 'prompt_tokens' in usage:
        pt=integer(usage.get('prompt_tokens'),1)
        if 'total_tokens' in usage and integer(usage['total_tokens'])!=pt+ct:raise ContractError('usage total mismatch')
    elif 'total_tokens' in usage:raise ContractError('incomplete usage total')
    if strict or 'elapsed_s' in reply or 'first_payload_s' in reply:
        elapsed=number(reply.get('elapsed_s'),0,330)
        number(reply.get('first_payload_s'),0,elapsed)
    return reply


def soak(client, report:Path, plan_id, host_hash, duration=28800, interval=10, *, dual=True, clock=time.monotonic, sleep=time.sleep):
    """Run a new bounded trial; atomically checkpoint each attempt. Never resume a partial run as a pass.
    Duration is measured locally; no claim of continuous GPU availability from this report alone.
    """
    require_sha(plan_id);require_sha(host_hash);integer(duration,1,86400);integer(interval,1,300)
    if type(dual) is not bool:raise ContractError('invalid soak mode')
    report=Path(report).absolute()
    for p in (report,*report.parents):reject_link(p)
    if report.exists():raise ContractError('soak report must be new')
    aliases=ALIASES if dual else (ALIASES[0],)
    sequence=[(aliases[0],False),(aliases[0],True)]
    if dual:sequence.extend([(aliases[1],False),(aliases[1],True),(aliases[0],False)])
    start=clock()
    result={'schema':1,'mode':'LAB_ONLY','plan_id':plan_id,'host_hash':host_hash,'duration_target_s':duration,'elapsed_s':0,'interval_s':interval,'dual':dual,'completed':False,'production_approved':False,'rows':[],'security':None,'identity':None,'error_type':None}
    def checkpoint():
        result['elapsed_s']=max(0,clock()-start);atomic_write(report,canonical(result))
    checkpoint()
    try:
        result['identity']=health_identity(client,plan_id,host_hash);checkpoint()
        result['security']=security_probe(client,aliases);checkpoint()
        if not result['security']['completed'] or (duration>=1800 and not security_evidence_valid(result['security'])):raise ContractError('security probe failed')
        for i in range(100000):
            if i and clock()-start>=duration:break
            if health_identity(client,plan_id,host_hash)!=result['identity']:raise ContractError('service instance changed')
            alias,tool=sequence[i%len(sequence)]
            payload=soak_payload(alias,tool)
            row={'case':i,'alias':alias,'tool':tool,'request_hash':digest(payload),'started_s':clock()-start,'passed':False}
            result['rows'].append(row);checkpoint()
            reply=chat(client,payload)
            validate_completion_metrics(reply,payload,strict=duration>=1800)
            if health_identity(client,plan_id,host_hash)!=result['identity']:raise ContractError('service instance changed')
            row.update(passed=True,ended_s=clock()-start,metrics=reply);checkpoint()
            if clock()-start>=duration:break
            sleep(min(interval,max(0,duration-(clock()-start))))
        if health_identity(client,plan_id,host_hash)!=result['identity']:raise ContractError('service instance changed')
        result['completed']=clock()-start>=duration and bool(result['rows']) and all(r['passed'] for r in result['rows'])
    except BaseException as e:
        result['error_type']=type(e).__name__;checkpoint()
        if not isinstance(e,Exception):raise
    checkpoint();return result


def run_security(port,key,dual):
    with local_client(port,key) as c:return security_probe(c,ALIASES if dual else (ALIASES[0],))


def run_soak(port,key,report,plan_id,host_hash,duration,interval,dual):
    with local_client(port,key) as c:return soak(c,report,plan_id,host_hash,duration,interval,dual=dual)
