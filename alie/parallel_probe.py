"""Isolated native two-slot experiment. Never alters ALIE's single-lease service.
The operator owns the native process and its resource/containment monitoring.
"""
from concurrent.futures import ThreadPoolExecutor
import time, threading, httpx
from .common import ContractError, strict_json
from .profiles import integer
from .protocol import validate_json_completion
from .lab_runtime import require_identity_encoding, LIMIT


def probe(port,key,alias,prompts,max_tokens=32):
    integer(port,1024,65535);integer(max_tokens,1,256)
    if port==8090 or port==8091:raise ContractError('use a separately supervised isolated native port')
    if alias not in ('local-worker','local-architect') or not isinstance(key,str) or len(key)<32:raise ContractError('invalid native identity')
    if not isinstance(prompts,list) or len(prompts)!=2 or prompts[0]==prompts[1] or any(not isinstance(x,str) or not 1<=len(x.encode())<=65536 for x in prompts):raise ContractError('two distinct bounded prompts required')
    def client():return httpx.Client(base_url=f'http://127.0.0.1:{port}',headers={'Authorization':'Bearer '+key,'Accept-Encoding':'identity'},trust_env=False,follow_redirects=False,timeout=httpx.Timeout(120,connect=3))
    def request(c,method,path,body=None):
        with c.stream(method,path,**({'json':body} if body is not None else {})) as r:
            r.raise_for_status();require_identity_encoding(r)
            if r.headers.get('content-type','').split(';')[0]!='application/json':raise ContractError('unexpected native content type')
            data=bytearray();started=time.monotonic()
            for chunk in r.iter_raw(chunk_size=16384):
                if len(data)+len(chunk)>LIMIT or time.monotonic()-started>120:raise ContractError('native response limit')
                data.extend(chunk)
            return strict_json(bytes(data))
    def slots(c,idle=False):
        s=request(c,'GET','/slots')
        if not isinstance(s,list) or len(s)!=2 or any(type(x.get('is_processing')) is not bool for x in s):raise ContractError('two visible slots required')
        if idle and any(x['is_processing'] for x in s):raise ContractError('runtime not idle')
        return s
    with client() as c:
        if request(c,'GET','/health').get('status')!='ok' or [x['id'] for x in request(c,'GET','/v1/models')['data']]!=[alias]:raise ContractError('native model mismatch')
        if c.get('/v1/models',headers={'Authorization':''}).status_code not in (401,403):raise ContractError('native authentication not enforced')
        ctx=min(integer(x['n_ctx'],1) for x in slots(c,True));bodies=[{'model':alias,'messages':[{'role':'user','content':x}],'max_tokens':max_tokens,'stream':False,'temperature':0} for x in prompts]
        counts=[integer(request(c,'POST','/v1/chat/completions/input_tokens',b)['input_tokens'],1) for b in bodies]
        if any(n+max_tokens>ctx for n in counts):raise ContractError('per-slot context budget exceeded')
        barrier=threading.Barrier(2,timeout=10)
        def generate(i):
            with client() as conn:
                barrier.wait();start=time.monotonic();v=request(conn,'POST','/v1/chat/completions',bodies[i]);elapsed=time.monotonic()-start
                u=validate_json_completion(v,alias)['usage']
                if not u or u['prompt_tokens']!=counts[i] or u['completion_tokens']>max_tokens:raise ContractError('parallel usage mismatch')
                return {'id':v['id'],'usage':u,'elapsed_s':elapsed}
        overlap=False;start=time.monotonic()
        with ThreadPoolExecutor(2) as pool:
            fs=[pool.submit(generate,i) for i in range(2)]
            while not all(f.done() for f in fs):
                overlap|=sum(x['is_processing'] for x in slots(c))==2
                time.sleep(.01)
            rows=[f.result() for f in fs]
        if rows[0]['id']==rows[1]['id']:raise ContractError('mixed completion identity')
        slots(c,True)
        return {'schema':1,'native_slots':2,'slot_context':ctx,'observed_overlap':overlap,'wall_s':time.monotonic()-start,'requests':rows,'idle_verified':True,'production_approved':False,'gateway_parallel_enabled':False,'note':'Requires independent resource and correctness qualification; overlap not guaranteed.'}
