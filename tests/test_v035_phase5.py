"""Phase 5 evidence and comparison contracts; no physical GPU qualification."""
import json
import os
from pathlib import Path
import pytest
import psutil
from alie import phase5_compare as compare, phase5_qualify as qualify
from alie.common import ContractError, canonical, digest
from alie.lifecycle import ForegroundRun
from alie.m5_release import inventory
from test_v020_qualification import setup_desktop


def case(output='a', times=(1.,2.,3.)):
    import statistics
    return {'output':output,'wall_s':list(times),'median_wall_s':statistics.median(times),'python_peak_traced_bytes':10,'sql_statements':2}


def test_comparison_only_reports_equivalent_measured_work():
    r=compare.compare_cases({'match':case(),'changed':case(),'missing':case(),'invalid':case()},
                            {'match':case(times=(.5,1.,1.5)),'changed':case('b'),'invalid':dict(case(),median_wall_s=999),'new':case()})
    assert r['match']['speedup']==2 and r['match']['sql_statements']=={'before':2,'after':2}
    assert r['changed']['status']=='output_mismatch' and 'speedup' not in r['changed']
    assert r['missing']['status']==r['new']['status']=='unsupported_or_missing'
    assert r['invalid']['status']=='not_comparable_invalid_timing'


@pytest.mark.parametrize('value',[0,-1,True,float('nan'),float('inf')])
def test_invalid_timing(value):
    r=compare.compare_cases({'x':case()},{'x':dict(case(),median_wall_s=value)})
    assert r['x']['status']=='not_comparable_invalid_timing'


def test_boolean_numeric_output_not_equivalent():
    assert compare.compare_cases({'x':case(True)},{'x':case(1)})['x']['status']=='output_mismatch'


def test_missing_output_never_speedup():
    assert compare.compare_cases({'x':case(None)},{'x':case(None)})['x']['status']=='not_comparable_missing_output'


def test_release_identity_audit_does_not_change_execution_fingerprint(tmp_path):
    root=tmp_path/'r';root.mkdir();(root/'alie').mkdir();(root/'alie'/'cli.py').write_text('x=1');(root/'README.md').write_text('r');(root/'pyproject.toml').write_text('p');(root/'audit').mkdir()
    def record():
        m=inventory(root);(root/'release.manifest.json').write_bytes(canonical(m));return compare.source_identity(root,digest(m))
    before=record();(root/'audit'/'evidence.json').write_text('{}');after=record()
    assert before['manifest_id']!=after['manifest_id'] and before['execution_inventory_id']==after['execution_inventory_id']
    (root/'alie'/'cli.py').write_text('x=2');last=record();assert last['execution_inventory_id']!=after['execution_inventory_id']
    (root/'extra.pyc').write_bytes(b'evil')
    with pytest.raises(ContractError):compare.source_identity(root,last['manifest_id'])


def test_comparison_rejects_nested_roots_before_execution(tmp_path):
    with pytest.raises(ContractError,match='distinct'):compare.run(tmp_path,'a'*64,tmp_path/'nested','b'*64,tmp_path/'vec','c'*64)


def running(tmp_path):
    work=tmp_path/'work';work.mkdir();run=ForegroundRun(work);run.publish('running');return work,run


def test_profiled_collection_real_process_and_sealed_fixture(tmp_path,monkeypatch):
    setup_desktop(monkeypatch);monkeypatch.setattr(qualify,'_owns_listener',lambda *a:None);work,run=running(tmp_path);root=tmp_path/'evidence'
    r=qualify.collect(work,8090,'key-private-not-persisted',root,release_id='d'*64,smoke=True,gpu=False,interval=1)
    assert r['collection_complete'] and r['sample_count']>=2 and not r['production_approved']
    assert qualify.verify(root,r['manifest_id'])['desktop_scope']=='smoke'
    resource=json.loads((root/'performance.json').read_text())
    assert resource['controller']['pid']==os.getpid() and resource['controller']['run_id']==run.record['run_id']
    assert resource['summary']['tree_rss_sum_bytes']['peak_observed']>0 and resource['summary']['global_gpu_by_uuid']==[]
    assert 'key-private-not-persisted' not in ''.join(p.read_text() for p in root.rglob('*.json'))
    (root/'performance.json').write_text('{}')
    with pytest.raises(ContractError):qualify.verify(root,r['manifest_id'])


def test_profiled_collection_rejects_alias_and_unreviewed_scope(tmp_path,monkeypatch):
    monkeypatch.setattr(qualify,'_owns_listener',lambda *a:None);work,_=running(tmp_path)
    with pytest.raises(ContractError,match='separate'):qualify.collect(work,8090,'k',work/'evidence',release_id='d'*64)
    with pytest.raises(ContractError,match='separate'):qualify.collect(work,8090,'k',tmp_path/'out',release_id='d'*64,smoke=True,soak_seconds=1800)
    assert not (tmp_path/'out').exists()
    with pytest.raises(ContractError,match='sampling window'):qualify.collect(work,8090,'k',tmp_path/'out',release_id='d'*64,soak_seconds=86400,max_samples=2)
    assert not (tmp_path/'out').exists()


def test_profiled_controller_exit_fails_closed(tmp_path,monkeypatch):
    setup_desktop(monkeypatch);monkeypatch.setattr(qualify,'_owns_listener',lambda *a:None);work,run=running(tmp_path);root=tmp_path/'evidence'
    actual=qualify.desktop_collect
    def finish(*args,**kw):
        r=actual(*args,**kw);run.publish('stopped');return r
    monkeypatch.setattr(qualify,'desktop_collect',finish)
    r=qualify.collect(work,8090,'k',root,release_id='d'*64,smoke=True,gpu=False)
    assert r['desktop_verified'] and not r['collection_complete']
    with pytest.raises(ContractError,match='incomplete'):qualify.verify(root,r['manifest_id'])


def test_profiled_failed_protocol_preserves_incomplete_resource_evidence(tmp_path,monkeypatch):
    setup_desktop(monkeypatch);monkeypatch.setattr(qualify,'_owns_listener',lambda *a:None);work,_=running(tmp_path);root=tmp_path/'evidence'
    from alie import desktop_acceptance as desktop
    monkeypatch.setattr(desktop,'run_security',lambda *a:{'completed':False})
    r=qualify.collect(work,8090,'k',root,release_id='d'*64,smoke=True,gpu=False)
    assert not r['collection_complete'] and (root/'performance.json').is_file()
    with pytest.raises(ContractError):qualify.verify(root,r['manifest_id'])


def test_profiled_sampler_limit_not_a_full_pass(tmp_path,monkeypatch):
    setup_desktop(monkeypatch);monkeypatch.setattr(qualify,'_owns_listener',lambda *a:None);work,_=running(tmp_path);root=tmp_path/'evidence'
    actual=qualify.desktop_collect
    def slow(*args,**kw):
        import time
        r=actual(*args,**kw);time.sleep(1.2);return r
    monkeypatch.setattr(qualify,'desktop_collect',slow)
    r=qualify.collect(work,8090,'k',root,release_id='d'*64,smoke=True,gpu=False,interval=1,max_samples=2)
    assert not r['collection_complete'] and 'sample_limit_reached' in json.loads((root/'performance.json').read_text())['resource_errors']


def test_listener_mismatch_rejected_before_output(tmp_path):
    work,run=running(tmp_path)
    import socket
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1] # bound, not listening
        with pytest.raises(ContractError,match='listener'):qualify.collect(work,port,'key',tmp_path/'out',release_id='d'*64,gpu=False)
    assert not (tmp_path/'out').exists()


from test_lab import upstream, KEY

def test_profiled_actual_tcp_gateway_and_resource_sampling(tmp_path,upstream):
    import asyncio,socket,uvicorn
    from test_lab import scenario
    from alie.lab_service import create_app
    work,_=running(tmp_path);root=tmp_path/'evidence'
    async def check(c,l,svc,s):
        sock=socket.socket();sock.bind(('127.0.0.1',0));sock.listen(16);port=sock.getsockname()[1]
        server=uvicorn.Server(uvicorn.Config(create_app(svc,KEY),log_level='critical',access_log=False,lifespan='off',ws='none'))
        task=asyncio.create_task(server.serve(sockets=[sock]))
        try:
            for _ in range(100):
                if server.started:break
                await asyncio.sleep(.02)
            assert server.started
            result=await asyncio.to_thread(qualify.collect,work,port,KEY,root,release_id='d'*64,smoke=True,gpu=False,interval=1)
            assert result['collection_complete'],result
            assert qualify.verify(root,result['manifest_id'])['desktop_scope']=='smoke'
            assert json.loads((root/'desktop'/'summary.json').read_text())['identity']['instance_id']==svc.instance_id
        finally:
            server.should_exit=True;await asyncio.wait_for(task,5);sock.close()
    scenario(tmp_path,upstream,check)


@pytest.mark.parametrize('payload',[
    'ordinary history retained evidence '*20,
    'target_SYMBOL and Straße with café, repeated target',
    'a'*1024, 'a'*1025, 'target_symbol '*1000,
    ' '.join('word'+str(i) for i in range(10000)),
], ids=['ordinary','unicode_symbol','1024_a','1025_a','repeated_1000','10000_words'])
def test_short_and_streaming_recall_ranking_equivalent(payload):
    from alie.memory_recall import _rank_payload,tokens
    for query in ('target_symbol','STRASSE café','a'*1024,'word0 word9999','nonexistent'):
        terms=tokens(query)
        assert _rank_payload(payload,terms)==len(terms & tokens(payload))


def test_large_payload_does_not_materialize_all_words(monkeypatch):
    from alie import memory_recall as mr
    monkeypatch.setattr(mr,'tokens',lambda s:(_ for _ in ()).throw(AssertionError('large word set materialized')))
    assert mr._rank_payload('ordinary '*10000+' target',{'target'})==1
