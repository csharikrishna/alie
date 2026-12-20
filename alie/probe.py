"""Sequential lab probes. No runtime startup, no retry, no tool execution."""
import httpx, time
from .common import ContractError, strict_json
from .protocol import SSE, Completion, validate_json_completion

class TextMismatch(ContractError):
    """A completed response did not satisfy the frozen answer oracle."""
    def __init__(self, message, metrics=None):
        super().__init__(message);self.metrics=metrics

MODEL='local-worker'
TOOL={'type':'function','function':{'name':'lookup_demo','description':'Look up a synthetic fixture','parameters':{'type':'object','properties':{'key':{'type':'string','enum':['alpha']}},'required':['key'],'additionalProperties':False}}}

def bounded_json(r, limit=2*1024*1024, deadline=None):
    r.raise_for_status()
    if r.headers.get('content-type','').split(';')[0]!='application/json': raise ContractError('expected JSON response')
    body=bytearray()
    for chunk in r.iter_bytes():
        if deadline is not None and time.monotonic()>deadline: raise ContractError('probe deadline')
        if len(body)+len(chunk)>limit: raise ContractError('response limit')
        body.extend(chunk)
        if len(body)>limit: raise ContractError('response limit')
    return strict_json(bytes(body))

def chat(client, payload, expected_text=None):
    start=time.monotonic(); first=None
    with client.stream('POST','/v1/chat/completions',json=payload) as r:
        r.raise_for_status()
        if not payload.get('stream'):
            v=bounded_json(r,deadline=start+300)
            result=validate_json_completion(v,payload['model'],payload.get('tools',[]))
            if expected_text is not None:
                text=v['choices'][0]['message'].get('content')
                if result['finish_reason']!='stop' or not isinstance(text,str) or text.strip()!=expected_text:raise TextMismatch('text fixture mismatch',dict(result,elapsed_s=time.monotonic()-start))
            return dict(result,elapsed_s=time.monotonic()-start)
        if r.headers.get('content-type','').split(';')[0]!='text/event-stream': raise ContractError('expected SSE')
        parser=SSE(); validator=Completion(payload['model'],payload.get('tools',[]))
        for chunk in r.iter_bytes():
            if time.monotonic()-start>300: raise ContractError('probe deadline; stop lab and reconcile')
            for event in parser.feed(chunk):
                validator.event(event)
                if first is None and (validator.content or validator.reasoning or validator.calls): first=time.monotonic()-start
        parser.finish(); result=validator.result()
        if expected_text is not None and (result['finish_reason']!='stop' or validator.content.strip()!=expected_text):raise TextMismatch('text fixture mismatch',dict(result,elapsed_s=time.monotonic()-start,first_payload_s=first))
    return dict(result,elapsed_s=time.monotonic()-start,first_payload_s=first)

def run(client, allow_generation=False):
    checks=[]
    def check(name, fn):
        try: checks.append({'name':name,'passed':True,'evidence':fn()})
        except Exception as e:
            # No exception strings from upstream; they may contain prompt content or secrets.
            checks.append({'name':name,'passed':False,'error_type':type(e).__name__}); return False
        return True
    def catalog():
        with client.stream('GET','/v1/models') as r: v=bounded_json(r)
        ids=[m['id'] for m in v['data']]
        if ids!=[MODEL]: raise ContractError('catalog mismatch')
        return {'aliases':ids}
    def deny():
        with client.stream('GET','/running') as r:
            if r.status_code not in (401,403,404): raise ContractError('client has admin access')
            return {'status':r.status_code}
    if not check('catalog',catalog) or not check('admin_route_denied',deny) or not allow_generation:
        return {'status':'LAB_ONLY','checks':checks,'production_qualified':False}
    base={'model':MODEL,'messages':[{'role':'user','content':'Reply with the word OK.'}],'max_tokens':64,'temperature':0}
    if check('nonstream_chat',lambda:chat(client,base)) and check('stream_chat',lambda:chat(client,dict(base,stream=True))):
        def tool():
            p=dict(base,messages=[{'role':'user','content':'Call lookup_demo with key alpha.'}],tools=[TOOL],tool_choice={'type':'function','function':{'name':'lookup_demo'}},stream=True,max_tokens=512)
            v=chat(client,p)
            if v['tool_calls']!=1: raise ContractError('tool not produced')
            return v
        check('stream_tool',tool)
    return {'status':'LAB_ONLY','checks':checks,'production_qualified':False,'warning':'Protocol checks do not prove GPU idle, memory safety, token parity or ZCode compatibility.'}

def local_client(port, key):
    if type(port) is not int or not 1024<=port<=65535 or not key: raise ContractError('invalid local connection')
    return httpx.Client(base_url=f'http://127.0.0.1:{port}',headers={'Authorization':'Bearer '+key},trust_env=False,follow_redirects=False,timeout=httpx.Timeout(180,connect=5))
