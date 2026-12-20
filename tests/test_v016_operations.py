import asyncio
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
import pytest
from alie.common import ContractError, canonical, digest, read_json
from alie import calibration, install, lifecycle, supply_chain
from test_m2 import profile


def result(p, seconds=1, **kw):
    return dict({'profile_id':p.id,'measurements':[{'case':i,'elapsed_s':seconds,'prompt_tokens':40,'completion_tokens':32} for i in range(3)],'cleanup_verified':True,'environment':'controlled_fixture'},**kw)


def test_calibration_executes_baseline_first_and_exports_advice(tmp_path):
    a,b=profile(),profile(context=16384);seen=[]
    def trial(p, path, remaining):
        seen.append(p.id);assert remaining>0
        return result(p,1 if p.id==a.id else .5)
    out=tmp_path/'run';r=calibration.execute([b.record,a.record],a.id,out,trial)
    assert seen==[a.id,b.id] and r['completed'] and r['recommended_profile']==b.id
    assert not r['production_approved'] and not r['runtime_start_authorized']
    assert read_json(out/'recommended.profile.json')==b.record and read_json(out/'recommended.peaks.json')==b.record['peaks']
    assert read_json(out/'summary.json')==r


@pytest.mark.parametrize('bad',[{'cleanup_verified':False},{'profile_id':'0'*64},{'measurements':[]},{'environment':'unknown'}])
def test_calibration_rejects_unverified_trial_and_stops(tmp_path,bad):
    a,b=profile(),profile(context=16384);calls=[]
    def trial(p,*_):calls.append(p.id);return result(p,**bad)
    out=tmp_path/'run';r=calibration.execute([a.record,b.record],a.id,out,trial)
    assert not r['completed'] and calls==[a.id] and r['recommended_profile'] is None
    assert not (out/'recommended.profile.json').exists()
    assert r['trials'][0]['status']=='failed_or_interrupted'


def test_calibration_deadline_rejects_late_measurements(tmp_path):
    a=profile();stamps=iter([0,0,2]);r=calibration.execute([a.record],a.id,tmp_path/'run',lambda p,*_:result(p),deadline_seconds=1,clock=lambda:next(stamps))
    assert not r['completed'] and 'deadline' in r['detail']


def test_calibration_invalid_profiles_do_not_write(tmp_path):
    a,b=profile(),profile(context=16384,runtime_hash='9'*64)
    with pytest.raises(ContractError):calibration.execute([a.record,b.record],a.id,tmp_path/'run',None)
    assert not (tmp_path/'run').exists()


def test_calibration_uses_normalized_service_requests():
    class Service:
        profile=profile()
        async def execute(self, body, emit):
            assert body['max_tokens']==64 and body['stream'] is False
            await emit('ignored');return {'usage':{'prompt_tokens':40,'completion_tokens':32}}
    rows=asyncio.run(calibration.exercise(Service()));assert len(rows)==3
    assert calibration._trial_rows(rows,Service.profile)['median_end_to_end_tps']>0


def test_lifecycle_missing_is_read_only(tmp_path):
    work=tmp_path/'missing';assert lifecycle.status(work)['state']=='not_managed'
    with pytest.raises(ContractError):lifecycle.request_stop(work,wait_seconds=0)
    assert not work.exists()


def test_lifecycle_cooperative_real_process(tmp_path):
    code='''import sys,time\nfrom pathlib import Path\nfrom alie.lifecycle import ForegroundRun\nr=ForegroundRun(Path(sys.argv[1]));r.publish('running')\nfor _ in range(100):\n if r.stop_requested():r.publish('stopped');break\n time.sleep(.05)\nelse:raise SystemExit(2)\n'''
    with subprocess.Popen([sys.executable,'-c',code,str(tmp_path)]) as p:
        try:
            until=time.monotonic()+3
            while not (tmp_path/'lifecycle.json').exists() and time.monotonic()<until:time.sleep(.02)
            s=lifecycle.status(tmp_path);assert s['state']=='controller_present' and not s['runtime_health_verified']
            assert lifecycle.request_stop(tmp_path,wait_seconds=3)['state']=='stopped'
            assert p.wait(timeout=3)==0
        finally:
            if p.poll() is None:p.kill()


def test_lifecycle_stale_pid_never_requests_stop(tmp_path):
    control=lifecycle.ForegroundRun(tmp_path);control.record['created']-=100;control.publish('running')
    assert lifecycle.status(tmp_path)['state']=='recovery_required'
    with pytest.raises(ContractError):lifecycle.request_stop(tmp_path,wait_seconds=0)
    assert not control.stop_path.exists()
    with pytest.raises(ContractError):lifecycle.ForegroundRun(tmp_path)


def test_lifecycle_stop_is_bound_to_current_run(tmp_path):
    control=lifecycle.ForegroundRun(tmp_path);control.stop_path.write_bytes(canonical({'schema':1,'run_id':'0'*32}))
    with pytest.raises(ContractError):control.stop_requested()


def test_setup_lock_rejects_hardlink(tmp_path):
    target=tmp_path/'unrelated';target.write_bytes(b'preserve')
    try:os.link(target,tmp_path/'setup.lock')
    except OSError:pytest.skip('hard links unavailable')
    with pytest.raises(ContractError):
        with install.setup_lock(tmp_path):pytest.fail('aliased lock admitted')
    assert target.read_bytes()==b'preserve'


def test_native_build_rejects_link_before_resolve(tmp_path):
    from alie.native_build import build_native
    root=tmp_path/'root';root.mkdir();target=tmp_path/'linked'
    try:target.symlink_to(root,target_is_directory=True)
    except OSError:pytest.skip('symlinks unavailable')
    with pytest.raises(ContractError,match='link'):build_native(target,{'schema':1},'llama.cpp-pinned',tmp_path/'build',configure_only=True)


def test_config_argument_rejects_link_before_resolve(tmp_path):
    from alie.configure import safe_arg
    target=tmp_path/'real';target.mkdir();alias=tmp_path/'alias'
    try:alias.symlink_to(target,target_is_directory=True)
    except OSError:pytest.skip('symlinks unavailable')
    with pytest.raises(ContractError,match='link'):safe_arg(alias/'file')


def test_offline_build_does_not_enable_go_download(tmp_path,monkeypatch):
    monkeypatch.setattr(install,'checked_build_receipt',lambda *a:[])
    def builder(*args):assert args[-1] is False;return {'status':'built_unqualified'}
    assert install.build_or_resume(tmp_path,{},install.CORE[1],tmp_path,'cpu',1,builder,offline=True)==[]


def test_offline_missing_weight_never_builds_or_fetches(tmp_path,monkeypatch):
    from test_core import snap
    monkeypatch.setattr(install.platform,'system',lambda:'Windows');monkeypatch.setattr(install.platform,'machine',lambda:'AMD64')
    host=snap();host.update(release='fixture',cpu='fixture',logical_cpus=4,ram_total=16*install.GIB);host['gpus'][0]['driver']='fixture'
    monkeypatch.setattr(install,'target_gpu',lambda _:(host,host['gpus'][0]['uuid']))
    monkeypatch.setattr(install.shutil,'which',lambda _:'fixture')
    monkeypatch.setattr(install,'build_or_resume',lambda *a,**kw:pytest.fail('unexpected build'))
    monkeypatch.setattr(install,'fetch_model',lambda *a,**kw:pytest.fail('unexpected download'))
    with pytest.raises((ContractError,OSError)):install.install(tmp_path,tmp_path/'work',offline=True)
    assert read_json(tmp_path/'work'/'install.json')['status']=='blocked'


def test_gpu_counter_parser_distinguishes_per_adapter_usage():
    from alie.wddm import parse_rows
    row={'Name':'pid_12_luid_0x00000000_0x12345678_phys_0','DedicatedUsage':1024,'SharedUsage':'100','TotalCommitted':2048}
    assert parse_rows(canonical(row),12)[0]['shared_usage_bytes']==100
    assert parse_rows(b'null',12)==[]
    for bad in [dict(row,Name=row['Name'].replace('pid_12','pid_13')),dict(row,DedicatedUsage=True),dict(row,SharedUsage=None)]:
        with pytest.raises(ContractError):parse_rows(canonical(bad),12)
    with pytest.raises(ContractError):parse_rows(canonical([row,row]),12)


def test_dependency_inventory_reports_missing_without_network(tmp_path):
    pytest.importorskip('packaging')
    (tmp_path/'pyproject.toml').write_text('[project]\nname="fixture"\nversion="1"\ndependencies=["alie-not-installed-fixture-3bc2==1"]\n')
    data=supply_chain.inventory(tmp_path)
    assert data['bomFormat']=='CycloneDX' and data['specVersion']=='1.5'
    props={p['name']:p['value'] for p in data['metadata']['properties']}
    assert json.loads(props['alie:unresolved'])[0]['status']=='missing' and props['alie:vulnerability_scan']=='not executed'


def test_signed_release_checks_trusted_key_and_actual_files(tmp_path):
    pytest.importorskip('cryptography')
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat
    from test_m5 import make_source
    source=tmp_path/'source';manifest=make_source(source,'fixture');mp=tmp_path/'manifest.json';mp.write_bytes(canonical(manifest))
    key=Ed25519PrivateKey.generate();pub=key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)
    kp=tmp_path/'pub';kp.write_bytes(pub);sig=tmp_path/'sig';sig.write_bytes(key.sign(canonical(manifest)))
    h=hashlib.sha256(pub).hexdigest();assert supply_chain.verify_signed_release(source,mp,sig,kp,h)['signature_verified']
    with pytest.raises(ContractError):supply_chain.verify_signed_release(source,mp,sig,kp,'0'*64)
    sig.write_bytes(b'0'*64)
    with pytest.raises(ContractError):supply_chain.verify_signed_release(source,mp,sig,kp,h)
    sig.write_bytes(key.sign(canonical(manifest)));(source/'README.md').write_text('tampered')
    with pytest.raises(ContractError):supply_chain.verify_signed_release(source,mp,sig,kp,h)


def test_windows_portable_path_and_preflight_reserves():
    from alie.common import portable_parts
    from alie.hardware import MIB, preflight
    for bad in ('CON','con.txt','LPT1','a\\b','C:x','a ','a.'):
        with pytest.raises(ContractError):portable_parts(bad)
    snap={'os':'Windows','measured_monotonic':10.0,'probe_errors':[],
          'gpus':[{'uuid':'GPU-1','name':'NVIDIA GeForce GTX 1650','driver':'560','vram_total':4096*MIB,'vram_free':2048*MIB,'temperature_c':50,'compute_capability':'7.5'}],
          'ram_total':16384*MIB,'ram_available':4096*MIB,'commit_available':2048*MIB}
    with pytest.raises(ContractError,match='commit headroom'):
        preflight(snap,'GPU-1',1,1,1,now=10.5,light=True)
