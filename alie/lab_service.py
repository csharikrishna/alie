"""Restricted, single-profile lab API. Only generation crosses the client boundary.
The same path is exercised against socket-level test doubles. Not production approval.
"""
import asyncio, hmac, sqlite3, time, uuid, re
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.requests import ClientDisconnect
from .common import ContractError, canonical, digest, strict_json
from .requests import normalize_body, MAX_BODY
from .governor import context_check, ContextOverflow
from .db_scope import StorageDomainError
from .resource_gate import ResourceBusy

MAX_CLIENT_SCOPES = 8
CLIENT_SEND_TIMEOUT = 15


class ClientAdmission:
    """Hold a bounded slot until the entire ASGI response is delivered or abandoned.

    Generation leases and HTTP delivery are separate resources. A slow client must
    not retain an unbounded number of completed responses after leases are released.
    """
    def __init__(self, app, service):
        self.app = app
        self.service = service

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http' or scope['method'] != 'POST' or scope['path'] != '/v1/chat/completions':
            return await self.app(scope, receive, send)
        async def bounded_send(message):
            async with asyncio.timeout(CLIENT_SEND_TIMEOUT):
                await send(message)
        if self.service.readers >= MAX_CLIENT_SCOPES:
            response = JSONResponse({'error': {'message': 'queue_full', 'type': 'alie_lab_error', 'code': 'queue_full'}}, status_code=429)
            return await response(scope, receive, bounded_send)
        self.service.readers += 1
        try:
            # Body read (15s), queue (180s), generation and response delivery.
            async with asyncio.timeout(self.service.deadline + 210):
                await self.app(scope, receive, bounded_send)
        finally:
            task = scope.get('alie_generation_task')
            if task is not None and not task.done():
                task.cancel()
            self.service.readers -= 1


class RequestRejected(ContractError):
    """A proven pre-dispatch rejection; no generation was attempted."""

class LabService:
    def __init__(self, profile, ledger, runtime, watchdog, abort, deadline=300, prove_resident=None, resource_gate=None, prove_empty=None):
        self.profile=profile;self.ledger=ledger;self.runtime=runtime;self.watchdog=watchdog;self.abort=abort
        self.deadline=deadline;self.warm=False;self.tasks=set();self.instance_id=uuid.uuid4().hex
        self.prove_resident=prove_resident;self.resource_gate=resource_gate;self.prove_empty=prove_empty;self.pressure_evictions=0
        self.profiles={profile.alias:profile};self.plan_id=profile.id;self.resident=None
        self.queue_changed=asyncio.Event()
        self.faulted=False;self.abort_task=None;self.readers=0;self.completed=0;self.context_rejections=0
        self.watchdog.on_fault=self.trip
    def select(self,alias):
        if not isinstance(alias,str) or alias not in self.profiles:raise ContractError('model unavailable')
        p=self.profiles[alias];p.validate();return p
    def track(self,task):
        self.tasks.add(task)
        def finished(t):
            self.tasks.discard(t)
            if not t.cancelled():t.exception()
        task.add_done_callback(finished);return task
    def trip(self):
        # Fail closed even if persistent storage cannot be written.
        self.faulted=True;self.warm=False;self.resident=None
        self.queue_changed.set()
        if self.abort_task is None:self.abort_task=asyncio.create_task(asyncio.to_thread(self.abort))
        return self.abort_task
    async def await_abort(self):
        if self.abort_task is not None:
            await asyncio.gather(self.abort_task,return_exceptions=True)
    async def monitor_idle(self):
        try:
            while not self.faulted and self.ledger.status()['state']=='READY':
                await asyncio.sleep(1)
                if self.ledger.status()['owner'] is not None:continue
                try:await self.watchdog.check({k:0 for k in ('ram','vram','commit')})
                except Exception:
                    if self.ledger.quarantine_idle():
                        await asyncio.shield(self.trip());return
        except asyncio.CancelledError:raise
        except Exception:
            await asyncio.shield(self.trip())
    async def prepare_residency(self,profile):
        if self.warm:
            await asyncio.wait_for(self.runtime.idle(profile.alias),10)
            await self.confirm_resident(profile)
        from .lab_monitor import ResourcePressure
        try:await self.watchdog.check(profile.peak('warm' if self.warm else 'cold'))
        except ResourcePressure:
            if not self.warm or self.prove_empty is None:raise
            # Already within the durable generation lease and cooperating resource
            # lock. Do not recover from invalid/stale telemetry or reserve breaches.
            await self.watchdog.check({k:0 for k in ('ram','vram','commit')})
            await asyncio.wait_for(self.runtime.unload(profile.alias),10)
            until=asyncio.get_running_loop().time()+15
            while not await asyncio.to_thread(self.prove_empty):
                if asyncio.get_running_loop().time()>=until:raise ContractError('pressure eviction not proven')
                await asyncio.sleep(.1)
            self.warm=False;self.resident=None;self.pressure_evictions+=1
            await self.watchdog.check(profile.peak('cold'))
    async def confirm_resident(self,profile):
        if self.prove_resident is not None and not await asyncio.to_thread(self.prove_resident):
            raise ContractError('exclusive runtime residency unproven')
    async def execute(self,body,emit,context_limit=None,operation_id=None):
        try:return await self._execute(body,emit,context_limit,operation_id)
        except (sqlite3.Error,StorageDomainError):
            await asyncio.shield(self.trip());raise
    async def _execute(self,body,emit,context_limit=None,operation_id=None):
        if self.faulted:raise ContractError('lab unavailable')
        # One trial profile per process. Queue ordering is durable; prompts stay in RAM.
        status=self.ledger.status()
        profile=self.select(body['model'])
        rid=self.ledger.enqueue(self.plan_id,status['epoch'],len(canonical(body)),execution_profile=profile.id,operation=operation_id)
        granted=False;resource_owned=False
        try:
            while not self.faulted and not self.ledger.grant(rid,preferred_profile=self.profiles[self.resident].id if self.warm and self.resident in self.profiles else None):
                if self.ledger.request(rid)['state']!='QUEUED' or self.ledger.status()['state']!='READY':raise ContractError('queue cancelled or unavailable')
                try:await asyncio.wait_for(self.queue_changed.wait(),.25)
                except TimeoutError:pass
                self.queue_changed.clear()
            if self.faulted:raise ContractError('lab unavailable')
            granted=True
            if self.resource_gate is not None:
                try:
                    self.resource_gate.acquire();resource_owned=True
                except ResourceBusy:
                    # No native preparation or dispatch happened. Release only this ledger lease.
                    self.ledger.finish(rid,protocol_complete=False,quiescent=True)
                    granted=False;self.queue_changed.set()
                    raise RequestRejected('knowledge_resource_busy')
            self.ledger.begin_preparation(rid)
            async def operation():
                await self.prepare_residency(profile)
                if self.faulted:raise ContractError('lab unavailable')
                count,ctx=await self.runtime.prepare(body)
                await self.confirm_resident(profile)
                try:context_check(profile,count,body['max_tokens'],min(ctx,context_limit) if context_limit is not None else ctx)
                except ContextOverflow:
                    # Native prepare has already established model identity and idle.
                    # Re-check reserves; any uncertainty still goes to quarantine.
                    await self.watchdog.check({k:0 for k in ('ram','vram','commit')})
                    return RequestRejected('context_length_exceeded')
                warm=profile.peak('warm');decode=profile.peak('decode')
                await self.watchdog.check({k:max(warm[k],decode[k]) for k in warm})
                if self.faulted:raise ContractError('lab unavailable')
                self.ledger.dispatch(rid)
                if body.get('stream'):
                    terminal=[]
                    # runtime.events validates all events and holds tool fragments until native idle.
                    # Hold all tool/finish events again until the durable lease is reconciled.
                    from .common import strict_json
                    holding=False
                    async for e in self.runtime.events(body,count):
                        if e=='[DONE]':holding=True
                        else:
                            v=strict_json(e)
                            if any(c.get('finish_reason') is not None or c.get('delta',{}).get('tool_calls') for c in v.get('choices',[])):holding=True
                        if holding:terminal.append(e)
                        else:await emit(e)
                    if not terminal or terminal[-1]!='[DONE]':raise ContractError('missing terminal stream')
                    await self.confirm_resident(profile)
                    return terminal
                result=await self.runtime.complete(body,count)
                await self.confirm_resident(profile)
                return result
            result=await self.watchdog.guard(operation(),self.deadline)
            # The periodic monitor may lose the race against fast completion.
            await self.watchdog.check({k:0 for k in ('ram','vram','commit')})
            if self.faulted:raise ContractError('lab unavailable')
            # Protocol and native idle have both been checked by the adapter.
            self.warm=True;self.resident=profile.alias
            if isinstance(result,RequestRejected):
                self.ledger.finish(rid,protocol_complete=False,quiescent=True)
                granted=False;self.context_rejections+=1;self.queue_changed.set()
                raise result
            if not self.ledger.finish(rid,protocol_complete=True,quiescent=True):raise ContractError('completion ledger rejected')
            granted=False;self.completed+=1;self.queue_changed.set()
            return result
        except BaseException:
            if granted:
                # Abort the entire supervised lab service, not individual model children.
                # Failed preparation or unknown residency also requires reconciliation.
                abort_task=self.trip()
                try:self.ledger.cancel(rid)
                except Exception:pass
                # Do not release a lease on a failed stream, even when the job stops:
                # a new operator-reviewed trial must establish a fresh service epoch.
                try:self.ledger.finish(rid,protocol_complete=False,quiescent=False)
                except Exception:pass
                try:await asyncio.shield(abort_task)
                except BaseException:pass
            else:
                try:self.ledger.cancel(rid)
                except (sqlite3.Error,StorageDomainError):self.trip()
                except Exception:pass
            self.queue_changed.set()
            raise
        finally:
            if resource_owned and not self.faulted:self.resource_gate.release()


from .zcode_compat import (
    ContextBudgetError,
    QwenToolTagFilter,
    ZCodeCompatConfig,
    adapt_request,
    filter_completion_message,
    maybe_enrich_messages_with_web_rag,
    validate_tool_arguments,
)

def _validate_compat_terminal(events, schemas):
    """Authorize complete native tool arguments before exposing any tool delta."""
    slots={}
    for event in events:
        if event=='[DONE]':continue
        obj=strict_json(event)
        for choice in obj.get('choices',[]):
            for call in choice.get('delta',{}).get('tool_calls') or []:
                idx=call.get('index',0)
                slot=slots.setdefault(idx,{'name':'','arguments':''})
                fn=call.get('function',{})
                slot['name']+=fn.get('name','')
                slot['arguments']+=fn.get('arguments','')
    for slot in slots.values():
        validate_tool_arguments(slot['name'],slot['arguments'],schemas)


def create_app(service, key, *, client_compat=None, enable_web_rag=False):
    if not isinstance(key,str) or len(key)<32:raise ContractError('strong client key required')
    default_compat = ZCodeCompatConfig(enable_web_rag=bool(enable_web_rag)) if client_compat is True else client_compat
    if default_compat is not None and default_compat.allow_structured_tool_tags:
        raise ContractError('text-to-tool promotion is not supported by the managed gateway')
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None,redirect_slashes=False)
    app.add_middleware(ClientAdmission, service=service)
    def error(status,code):return JSONResponse({'error':{'message':code,'type':'alie_lab_error','code':code}},status_code=status)
    def auth(request):
        # No forwarding of user headers or credentials. No CORS or public admin API.
        values=request.headers.getlist('authorization')
        return len(values)==1 and hmac.compare_digest(values[0].encode(),('Bearer '+key).encode())
    def status():
        if service.faulted:return None
        try:
            s=service.ledger.status()
            if s['state']=='READY' and s['profile']!=service.plan_id:raise StorageDomainError('active ledger plan mismatch')
            return s
        except (sqlite3.Error,StorageDomainError):
            service.trip();return None
    @app.get('/health')
    async def health(request:Request):
        if not auth(request):return error(401,'unauthorized')
        s=status()
        if s is None:return error(503,'lab_unavailable')
        return JSONResponse({'status':s['state'],'busy':bool(s['owner']),'mode':'lab_only','production_approved':False,'plan_id':service.plan_id,'host_hash':service.profile.host_hash,'instance_id':service.instance_id,'epoch':s['epoch'],'resident':service.resident,'switches':getattr(service,'switches',0),'completed':service.completed,'context_rejections':service.context_rejections,'pressure_evictions':service.pressure_evictions,'profile_contexts':{alias:{'context':p.context,'output':p.output} for alias,p in service.profiles.items()}},status_code=200 if s['state']=='READY' else 503)
    @app.get('/v1/models')
    async def models(request:Request):
        if not auth(request):return error(401,'unauthorized')
        s=status()
        if s is None or s['state']!='READY':return error(503,'lab_unavailable')
        return {'object':'list','data':[{'id':alias,'object':'model','owned_by':'alie-lab'} for alias in service.profiles]}
    @app.post('/v1/chat/completions')
    async def chat(request:Request):
        if not auth(request):return error(401,'unauthorized')
        types=request.headers.getlist('content-type');encodings=request.headers.getlist('content-encoding')
        if len(types)!=1 or types[0].split(';')[0].strip().lower()!='application/json':return error(415,'expected_json')
        if encodings and (len(encodings)!=1 or encodings[0].strip().lower()!='identity'):return error(415,'unsupported_content_encoding')
        s=status()
        if s is None or s['state']!='READY':return error(503,'lab_unavailable')
        raw=bytearray()
        try:
            async with asyncio.timeout(15):
                async for b in request.stream():
                    if len(raw)+len(b)>MAX_BODY:return error(413,'body_too_large')
                    raw.extend(b)
            parsed=strict_json(bytes(raw))
            if not isinstance(parsed,dict):raise ContractError('expected object')
            selected=service.select(parsed.get('model'))
            limits=request.headers.getlist('x-alie-context-limit')
            context_limit=None
            if limits:
                if len(limits)!=1 or not limits[0].isascii() or not limits[0].isdigit() or len(limits[0])>5:raise ContractError('invalid agent context budget')
                context_limit=int(limits[0])
            operations=request.headers.getlist('x-alie-operation-id');operation_id=None
            if operations:
                if len(operations)!=1 or not re.fullmatch(r'[0-9a-f]{32}',operations[0]):raise ContractError('invalid operation identity')
                operation_id=operations[0]
            client_hdrs=request.headers.getlist('x-alie-client')
            if len(client_hdrs)>1:raise ContractError('invalid client header')
            use_compat=default_compat or (ZCodeCompatConfig(enable_web_rag=bool(enable_web_rag)) if client_hdrs and client_hdrs[0].strip().lower()=='zcode' else None)
            auth_schemas={}
            if use_compat is not None:
                if use_compat.enable_web_rag and isinstance(parsed.get('messages'), list):
                    enriched_msgs, rag_used = await asyncio.to_thread(maybe_enrich_messages_with_web_rag, parsed['messages'], enabled=True)
                    parsed['messages'] = enriched_msgs
                    if rag_used:
                        import sys; sys.stderr.write("[ALIE WebRAG] injected live web evidence\n"); sys.stderr.flush()
                parsed,compat_stats=adapt_request(parsed,selected,config=use_compat,effective_ctx=context_limit)
                auth_schemas=compat_stats.get('authoritative_schemas',{})
            body=normalize_body(parsed,selected)
            if context_limit is not None and not body['max_tokens']<context_limit<=selected.context:raise ContractError('invalid agent context budget')
        except ClientDisconnect:return error(499,'client_disconnected')
        except ContextBudgetError as e:
            import sys; sys.stderr.write(f"[ALIE 400 budget] {e}\n"); sys.stderr.flush()
            return error(400,'context_length_exceeded')
        except (ValueError,TypeError,TimeoutError,RecursionError) as e:
            import sys; sys.stderr.write(f"[ALIE 400 invalid] {type(e).__name__}: {e}\n"); sys.stderr.flush()
            return error(400,'invalid_request')
        s=status()
        if s is None or s['state']!='READY':return error(503,'lab_unavailable')
        # Bound live application tasks even before the durable queue receives them.
        if len(service.tasks)>=MAX_CLIENT_SCOPES:return error(429,'queue_full')
        if not body.get('stream'):
            async def noop(e):pass
            task=service.track(asyncio.create_task(service.execute(body,noop,context_limit,operation_id)))
            request.scope['alie_generation_task']=task
            try:
                while not task.done():
                    if await request.is_disconnected():task.cancel();return error(499,'client_disconnected')
                    await asyncio.sleep(.05)
                res=task.result()
                if use_compat is not None and isinstance(res,dict) and isinstance(res.get('choices'),list) and res['choices']:
                    ch=res['choices'][0]
                    msg=ch.get('message')
                    if isinstance(msg,dict):
                        try:
                            for tc in msg.get('tool_calls') or []:
                                fn=tc.get('function',{})
                                validate_tool_arguments(fn.get('name',''),fn.get('arguments','{}'),auth_schemas)
                        except ContractError as e:
                            return error(400,str(e))
                        # Tool-tag suppression is a model compatibility feature, not
                        # a general text transformation for ordinary chat.
                        if not auth_schemas:return JSONResponse(res)
                        new_msg,extracted=filter_completion_message(
                            msg,
                            auth_schemas,
                            allow_structured_extraction=use_compat.allow_structured_tool_tags,
                            strip_invalid=use_compat.strip_invalid_tool_tags,
                        )
                        ch['message']=new_msg
                        if extracted and ch.get('finish_reason')=='stop':
                            ch['finish_reason']='tool_calls'
                return JSONResponse(res)
            except asyncio.CancelledError:
                task.cancel();raise
            except RequestRejected as e:return error(429 if str(e)=='knowledge_resource_busy' else 400,str(e))
            except Exception:return error(503,'lab_execution_failed')
        queue=asyncio.Queue(maxsize=16)
        async def emit(e):await queue.put(e)
        task=service.track(asyncio.create_task(service.execute(body,emit,context_limit,operation_id)))
        request.scope['alie_generation_task']=task
        async def stream():
            flt=QwenToolTagFilter(
                auth_schemas,
                allow_structured_extraction=use_compat.allow_structured_tool_tags,
                strip_invalid=use_compat.strip_invalid_tool_tags,
            ) if use_compat is not None and auth_schemas else None
            def _adapt_sse(ev:str)->list[str]:
                if flt is None:
                    return [ev]
                if ev=='[DONE]':
                    # Every native finish reason flushes before the terminal event.
                    # Never invent a second completion identity or emit after finish.
                    if flt.flush():raise ContractError('unexpected pending tool filter text')
                    return [ev]
                obj=strict_json(ev)
                choices=obj.get('choices')
                if isinstance(choices,list) and choices:
                    ch=choices[0]
                    delta=ch.get('delta',{})
                    if isinstance(delta.get('content'),str):
                        filtered=flt.feed(delta['content'])
                        if not filtered and ch.get('finish_reason') is None and not delta.get('tool_calls'):
                            return []
                        delta['content']=filtered
                    if ch.get('finish_reason') is not None:
                        rem=flt.flush()
                        if rem:
                            delta['content']=(delta.get('content') or '')+rem
                        if flt.extracted_calls and not delta.get('tool_calls'):
                            delta['tool_calls']=[dict(c,index=i) for i,c in enumerate(flt.extracted_calls)]
                            flt.extracted_calls.clear()
                            ch['finish_reason']='tool_calls'
                return [canonical(obj).decode()]
            try:
                idle_ticks=0
                while not task.done() or not queue.empty():
                    try:
                        e=await asyncio.wait_for(queue.get(),.25)
                        idle_ticks=0
                    except TimeoutError:
                        idle_ticks+=1
                        if idle_ticks%16==0:
                            yield b': keepalive\n\n'
                        continue
                    for out_e in _adapt_sse(e):
                        yield ('data: '+out_e.replace('\n','\ndata: ')+'\n\n').encode()
                terminal=task.result()
                if use_compat is not None:
                    _validate_compat_terminal(terminal, auth_schemas)
                for e in terminal:
                    for out_e in _adapt_sse(e):
                        yield ('data: '+out_e.replace('\n','\ndata: ')+'\n\n').encode()
            except asyncio.CancelledError:
                if flt is not None:flt.cancel()
                task.cancel();raise
            except RequestRejected as e:
                if flt is not None:flt.cancel()
                yield b'data: '+canonical({'error':{'type':'alie_lab_error','message':str(e)}})+b'\n\n'
            except Exception:
                if flt is not None:flt.cancel()
                yield b'data: {"error":{"type":"alie_lab_error","message":"execution_failed"}}\n\n'
            finally:
                if flt is not None:flt.cancel()
                if not task.done():task.cancel()
                # Keep cleanup task tracked even if ASGI disconnect cancellation interrupts this generator.
        return StreamingResponse(stream(),media_type='text/event-stream',headers={'Cache-Control':'no-store','X-Accel-Buffering':'no'})
    return app
