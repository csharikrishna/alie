"""Private, bounded HTTP seam for the pinned llama-swap/llama.cpp lab.
No direct generation, arbitrary URL forwarding, retry or model substitution.
"""
import asyncio
import httpx
from .common import ContractError, strict_json
from .profiles import integer
from .protocol import SSE, Completion, validate_json_completion

LIMIT=4*1024**2


def require_identity_encoding(response):
    values=response.headers.get_list('content-encoding')
    if values and (len(values)!=1 or values[0].strip().lower()!='identity'):
        raise ContractError('encoded upstream response not supported')

class SwapRuntime:
    def __init__(self, swap_port, native_port, private_key, owns_listener):
        for p in (swap_port,native_port): integer(p,1024,65535)
        if swap_port==native_port or not isinstance(private_key,str) or len(private_key)<32:
            raise ContractError('invalid private runtime configuration')
        self.owns_listener=owns_listener
        self.swap_port=swap_port; self.native_port=native_port
        self.swap=httpx.AsyncClient(base_url=f'http://127.0.0.1:{swap_port}',headers={'Authorization':'Bearer '+private_key,'Accept-Encoding':'identity'},trust_env=False,follow_redirects=False,timeout=httpx.Timeout(180,connect=3),limits=httpx.Limits(max_connections=2))
        self.native=httpx.AsyncClient(base_url=f'http://127.0.0.1:{native_port}',headers={'Authorization':'Bearer '+private_key,'Accept-Encoding':'identity'},trust_env=False,follow_redirects=False,timeout=5)
    async def close(self):
        await self.swap.aclose();await self.native.aclose()
    async def owned(self,port):
        if not await asyncio.to_thread(self.owns_listener,port):raise ContractError('unowned or missing listener')
    async def _json(self,client,method,path,body=None,port=None):
        if port is not None: await self.owned(port)
        async with client.stream(method,path,**({'json':body} if body is not None else {})) as r:
            r.raise_for_status()
            require_identity_encoding(r)
            if r.headers.get('content-type','').split(';')[0]!='application/json':raise ContractError('unexpected upstream media type')
            data=bytearray()
            async for chunk in r.aiter_raw(chunk_size=16384):
                if len(data)+len(chunk)>LIMIT:raise ContractError('upstream response limit')
                data.extend(chunk)
            return strict_json(bytes(data))
    async def idle(self,alias):
        h=await self._json(self.native,'GET','/health',port=self.native_port)
        if h.get('status')!='ok':raise ContractError('native health not ready')
        m=await self._json(self.native,'GET','/v1/models',port=self.native_port)
        if [x['id'] for x in m['data']]!=[alias]:raise ContractError('wrong native model')
        s=await self._json(self.native,'GET','/slots',port=self.native_port)
        if not isinstance(s,list) or len(s)!=1 or s[0].get('is_processing') is not False:raise ContractError('runtime not observed idle')
        return integer(s[0].get('n_ctx'),1)
    async def prepare(self,body):
        # v282 model-routed passthrough is the only cold-start seam used here.
        alias=body['model']
        if alias not in ('local-worker','local-architect'):raise ContractError('unsupported alias')
        v=await self._json(self.swap,'POST',f'/upstream/{alias}/v1/chat/completions/input_tokens',body,port=self.swap_port)
        count=integer(v.get('input_tokens'),1)
        ctx=await self.idle(alias)
        # The direct runtime must not be an unauthenticated generation bypass.
        await self.owned(self.native_port)
        async with self.native.stream('GET','/v1/models',headers={'Authorization':''}) as probe:
            if probe.status_code not in (401,403):raise ContractError('native authentication not enforced')
        return count,ctx
    async def unload(self,alias):
        if alias not in ('local-worker','local-architect'):raise ContractError('unsupported alias')
        await self.owned(self.swap_port)
        # Management route may return an empty/non-JSON response. Bound the
        # body and never interpret a successful status as eviction proof.
        async with self.swap.stream('POST',f'/api/models/unload/{alias}') as r:
            r.raise_for_status(); require_identity_encoding(r); size=0
            async for chunk in r.aiter_raw(chunk_size=16384):
                size+=len(chunk)
                if size>LIMIT:raise ContractError('unload response limit')

    async def events(self,body,expected_count=None):
        await self.owned(self.swap_port)
        async with self.swap.stream('POST','/v1/chat/completions',json=body) as r:
            r.raise_for_status()
            require_identity_encoding(r)
            if r.headers.get('content-type','').split(';')[0]!='text/event-stream':raise ContractError('expected SSE')
            parser=SSE()
            validator=Completion(body['model'],body.get('tools',[]))
            # Hold tool-call fragments and terminal events until complete validation.
            held=[]; holding=False
            async for chunk in r.aiter_raw():
                for event in parser.feed(chunk):
                    validator.event(event)
                    if event=='[DONE]' or validator.calls or validator.finish_reason is not None:holding=True
                    if holding:held.append(event)
                    else:yield event
            parser.finish();validator.result()
            if len(validator.calls)>1:raise ContractError('parallel tool calls not qualified')
            verify_usage(validator.usage,body,expected_count)
            verify_choice(body,[c['name'] for c in validator.calls.values()])
            # No terminal success before a fresh direct idle observation.
            await self.idle(body['model'])
            for event in held:yield event
    async def complete(self,body,expected_count=None):
        v=await self._json(self.swap,'POST','/v1/chat/completions',body,port=self.swap_port)
        result=validate_json_completion(v,body['model'],body.get('tools',[]))
        if result['tool_calls']>1:raise ContractError('parallel tool calls not qualified')
        verify_usage(result['usage'],body,expected_count)
        verify_choice(body,[c['function']['name'] for c in v['choices'][0]['message'].get('tool_calls') or []])
        await self.idle(body['model'])
        return v


def verify_usage(usage,body,count):
    if usage is None:
        if not body.get('stream') or body.get('stream_options',{}).get('include_usage'):raise ContractError('required usage missing')
        return
    if count is not None and usage['prompt_tokens']!=count:raise ContractError('native token count parity mismatch')
    if usage['completion_tokens']>body['max_tokens']:raise ContractError('output limit exceeded')


def verify_choice(body,names):
    choice=body.get('tool_choice','auto')
    if choice=='none' and names:raise ContractError('tool choice violation')
    if choice=='required' and not names:raise ContractError('required tool missing')
    if isinstance(choice,dict) and names!=[choice['function']['name']]:raise ContractError('named tool choice violation')
