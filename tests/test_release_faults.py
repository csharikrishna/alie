"""Regression witnesses for safety properties, not generic happy-path counts.
Faults injected at externally meaningful boundaries; no real GPU claims.
"""
import asyncio
import copy
import json
import sqlite3
import time

import httpx
import pytest

from alie.common import ContractError, digest
from alie.m5_release import ReleaseStore, inventory, verify
from alie.probe import TOOL
from alie.protocol import Completion, validate_json_completion
from alie.requests import normalize_body
from test_lab import BODY, KEY, scenario, upstream
from test_m2 import profile
from test_m5 import make_source
from test_protocol import event, response


def test_release_staging_retains_source_pack_and_rejects_corruption(tmp_path):
    source=tmp_path/'src';make_source(source,1)
    (source/'config').mkdir();(source/'config/core-pack.json').write_text('{}')
    pack=source/'upstream-core.zip';pack.write_bytes(b'fixture upstream bytes')
    manifest=inventory(source);rid=digest(manifest)
    store=ReleaseStore(tmp_path/'releases')
    store.stage(source,manifest,rid);store.select(rid,None)
    staged=store.releases/rid/'upstream-core.zip'
    assert staged.read_bytes()==pack.read_bytes()
    staged.write_bytes(b'corrupt')
    with pytest.raises(ContractError):store.verify_staged(rid)
    pack.unlink()
    with pytest.raises(ContractError):inventory(source)


def test_schema_complexity_rejected_before_runtime(tmp_path,upstream):
    async def run(c,l,svc,s):
        t=copy.deepcopy(TOOL)
        # Nested applicators or expensive instance validators must not reach
        # the model, even if the schema is valid JSON Schema.
        for child in ({'oneOf':[{'type':'string'},{'type':'number'}]},
                      {'type':'array','uniqueItems':True},
                      {'type':'object','additionalProperties':{'$ref':'https://example.invalid/schema'}}):
            t['function']['parameters']['properties']['key']=child
            r=await c.post('/v1/chat/completions',json=dict(BODY,tools=[t]))
            assert r.status_code==400 and not s.calls and not l.status()['owner']
        assert (await c.post('/v1/chat/completions',json=BODY)).status_code==200
    scenario(tmp_path,upstream,run)


def test_ordinary_property_names_not_mistaken_for_schema_keywords():
    t=copy.deepcopy(TOOL);t['function']['parameters']={'type':'object','properties':{'pattern':{'type':'string'},'items':{'type':'array','items':{'type':'integer'}}},'required':['pattern']}
    assert normalize_body(dict(BODY,tools=[t]),profile())['tools']==[t]


@pytest.mark.parametrize('delta',[{'function_call':{'name':'unapproved','arguments':'{}'}},{'role':'tool','content':'bad'}])
def test_unapproved_wire_tool_or_role_never_forwarded(delta):
    c=Completion('local-worker')
    with pytest.raises(ContractError):c.event(event(delta))


def test_malformed_token_total_not_accepted():
    v=response();v['usage']['total_tokens']=11
    with pytest.raises(ContractError):validate_json_completion(v,'local-worker')


def test_commit_failure_after_inference_retains_safety_even_if_quarantine_write_fails(tmp_path,upstream):
    async def run(c,l,svc,s):
        original=l.finish
        def failed(*a,**k):raise sqlite3.OperationalError('simulated disk full at commit')
        l.finish=failed
        r=await c.post('/v1/chat/completions',json=dict(BODY,stream=True,tools=[TOOL]))
        assert 'lookup_demo' not in r.text and '[DONE]' not in r.text
        assert s.abort==1 and l.status()['owner']
        # The actual DB says READY, so only an independent fault latch can
        # prevent a misleading health report and subsequent requests.
        assert l.status()['state']=='READY'
        l.finish=original
        assert (await c.get('/health')).status_code==503
        assert svc.faulted
        assert (await c.get('/v1/models')).status_code==503
        assert (await c.post('/v1/chat/completions',json=BODY)).status_code==503
        assert s.calls.count((False,'/v1/chat/completions'))==1
    scenario(tmp_path,upstream,run)


def test_storage_read_failure_trips_once_and_blocks_health(tmp_path,upstream):
    async def run(c,l,svc,s):
        def failed():raise sqlite3.DatabaseError('simulated corruption')
        l.status=failed
        results=await asyncio.gather(*(c.get('/health') for _ in range(4)))
        assert all(r.status_code==503 for r in results)
        await svc.await_abort()
        assert s.abort==1 and not s.calls
        assert (await c.post('/v1/chat/completions',json=BODY)).status_code==503
    scenario(tmp_path,upstream,run)


def test_reserve_breach_after_last_upstream_event_withholds_tool_and_done(tmp_path,upstream):
    async def run(c,l,svc,s):
        # Simulate the exact window after periodic monitoring stops, but
        # before the durable success transition. The runtime really emitted
        # a valid tool call; the gateway must not deliver it.
        guard=svc.watchdog.guard
        async def late(operation,timeout):
            result=await guard(operation,timeout)
            svc.watchdog.sample=lambda:dict(t=time.monotonic(),ram=0,vram=10**12,commit=10**12)
            return result
        svc.watchdog.guard=late
        r=await c.post('/v1/chat/completions',json=dict(BODY,stream=True,tools=[TOOL]))
        assert 'lookup_demo' not in r.text and '[DONE]' not in r.text
        assert s.abort==1 and l.status()['state']=='QUARANTINED'
        assert (await c.get('/health')).status_code==503
    scenario(tmp_path,upstream,run)


def test_slow_body_readers_are_bounded_before_admission(tmp_path,upstream):
    async def run(c,l,svc,s):
        release=asyncio.Event();entered=0;all_entered=asyncio.Event()
        async def body():
            nonlocal entered
            entered+=1
            if entered==8:all_entered.set()
            yield b'{'  # partial request, deliberately not yet valid JSON
            await release.wait()
            yield b'}'
        tasks=[asyncio.create_task(c.post('/v1/chat/completions',content=body(),headers={'Content-Type':'application/json'})) for _ in range(8)]
        try:
            await asyncio.wait_for(all_entered.wait(),2)
            r=await c.post('/v1/chat/completions',json=BODY)
            assert r.status_code==429 and not s.calls
        finally:
            release.set();await asyncio.gather(*tasks,return_exceptions=True)
        assert svc.readers==0
        assert (await c.post('/v1/chat/completions',json=BODY)).status_code==200
    scenario(tmp_path,upstream,run)


def test_sqlite_lock_contention_fails_closed_without_five_second_stall(tmp_path,upstream):
    async def run(c,l,svc,s):
        blocker=sqlite3.connect(l.path,isolation_level=None)
        blocker.execute('BEGIN IMMEDIATE')
        try:
            before=time.monotonic()
            r=await c.post('/v1/chat/completions',json=BODY)
            assert r.status_code==503 and time.monotonic()-before<1.5
            assert s.abort==1 and not s.calls
            assert (await c.get('/health')).status_code==503
        finally:blocker.close()
    scenario(tmp_path,upstream,run)


def test_duplicate_content_headers_cannot_dispatch(tmp_path,upstream):
    async def run(c,l,svc,s):
        r=await c.post('/v1/chat/completions',content=json.dumps(BODY),headers=[('Content-Type','application/json'),('Content-Type','text/plain')])
        assert r.status_code==415 and not s.calls
    scenario(tmp_path,upstream,run)


def test_choice_cannot_smuggle_legacy_message():
    v=json.loads(event({'content':'hi'}));v['choices'][0]['message']={'function_call':{'name':'unapproved','arguments':'{}'}}
    with pytest.raises(ContractError):Completion('local-worker').event(json.dumps(v))


def test_interrupted_install_receipt_not_success(tmp_path,monkeypatch):
    from alie import install as mod
    from alie.common import read_json
    monkeypatch.setattr(mod.platform,'system',lambda:'Windows');monkeypatch.setattr(mod.platform,'machine',lambda:'AMD64')
    def interrupt(_):raise KeyboardInterrupt()
    monkeypatch.setattr(mod,'target_gpu',interrupt)
    with pytest.raises(KeyboardInterrupt):mod.install(tmp_path,tmp_path/'work')
    r=read_json(tmp_path/'work'/'install.json')
    assert r['status']=='interrupted' and not r['runtime_start_authorized']


def test_install_test_runner_stops_on_timeout_or_failure(tmp_path,monkeypatch):
    import subprocess
    from alie import test_runner as runner
    t=tmp_path/'tests';t.mkdir();(t/'test_core.py').touch();(t/'test_new.py').touch()
    assert sorted(p for g in runner.groups(tmp_path) for p in g)==['tests/test_core.py','tests/test_new.py']
    seen=[]
    def fail(*a,**k):
        seen.append(a);raise subprocess.TimeoutExpired(a[0],1)
    monkeypatch.setattr(runner.subprocess,'run',fail)
    assert runner.run(tmp_path,1)==124 and len(seen)==1
    def nonzero(*a,**k):return subprocess.CompletedProcess(a[0],2)
    monkeypatch.setattr(runner.subprocess,'run',nonzero)
    assert runner.run(tmp_path,1)==2
    calls=[]
    def ok(*a,**k):
        calls.append(a)
        return subprocess.CompletedProcess(a[0],0,stdout='1 passed\n')
    monkeypatch.setattr(runner.subprocess,'run',ok)
    assert runner.run(tmp_path,1,jobs=2)==0 and len(calls)==2


def test_release_inventory_uses_canonical_posix_order_and_preserves_windows_manifest(tmp_path):
    source=tmp_path/'src';make_source(source,1)
    (source/'audit').mkdir()
    (source/'audit/M1_M2_REVIEW.md').write_text('m1')
    (source/'audit/acquisition-result.json').write_text('{}')
    inv=inventory(source)
    paths=[f['path'] for f in inv['files']]
    assert paths==sorted(paths)
    assert paths.index('audit/M1_M2_REVIEW.md')<paths.index('audit/acquisition-result.json')
    # Legacy WindowsPath case-insensitive order places acquisition-result.json before M1_M2_REVIEW.md.
    win_files=sorted(inv['files'],key=lambda f:f['path'].casefold())
    win_manifest={'schema':1,'files':win_files}
    assert verify(source,win_manifest,digest(win_manifest))==digest(win_manifest)


def test_release_verify_rejects_duplicate_alias_and_hardlink(tmp_path):
    import os
    source=tmp_path/'src';make_source(source,1)
    manifest=inventory(source);rid=digest(manifest)
    dup_manifest={'schema':1,'files':manifest['files']+[manifest['files'][0]]}
    with pytest.raises(ContractError):verify(source,dup_manifest,digest(dup_manifest))
    alias_files=copy.deepcopy(manifest['files'])
    alias_files[0]['path']=alias_files[0]['path'].swapcase()
    alias_manifest={'schema':1,'files':alias_files}
    with pytest.raises(ContractError):verify(source,alias_manifest,digest(alias_manifest))
    target=source/'alie/hardlinked.py';os.link(source/'alie/cli.py',target)
    with pytest.raises(ContractError):inventory(source)
