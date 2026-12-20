"""Phase 3/4 regression witnesses, actual restricted worker and subprocess fixtures."""
import base64
import hashlib
import io
import os
from pathlib import Path
import stat
import subprocess
import sys
import time
from types import SimpleNamespace
import zipfile
import pytest
from alie.common import ContractError,canonical,digest,read_json,strict_json
from alie import knowledge_cli, lifecycle, install, lab_deploy, supply_chain
from alie.knowledge_store import KnowledgeStore
from alie.knowledge_repository import approved_path, sync_repository
from alie.knowledge_documents import office_check
from alie.knowledge_embed import verified_assets
from alie.m5_release import verify_clean
from alie.vulnerability_scan import summarize
from alie.worker_tuning import candidates
from alie.lab_monitor import fingerprint
from test_m2 import profile
from test_m5 import make_source
from test_v0163_phase12 import setup_fixture

@pytest.mark.parametrize('bad',[b'{invalid',None])
def test_invalid_json_is_contract_error(bad):
    with pytest.raises(ContractError):strict_json(bad)


def test_invalid_json_file_encoding(tmp_path):
    p=tmp_path/'invalid.json';p.write_bytes(b'\xff')
    with pytest.raises(ContractError):knowledge_cli.read_json_bounded(p)


def linked(src,dst):
    try:os.link(src,dst)
    except OSError:pytest.skip('hard links unavailable')


def test_linked_json_refused(tmp_path):
    src=tmp_path/'real.json';src.write_text('{}');alias=tmp_path/'alias.json';linked(src,alias)
    with pytest.raises(ContractError):knowledge_cli.read_json_bounded(alias)


def test_linked_local_source_refused(tmp_path):
    src=tmp_path/'private.txt';src.write_text('private content');root=tmp_path/'repo';root.mkdir();linked(src,root/'public.txt')
    with pytest.raises(ContractError):approved_path(root,'public.txt')


def test_linked_tracked_source_refused(tmp_path):
    import shutil
    if not shutil.which('git'):pytest.skip('Git unavailable')
    root=tmp_path/'repo';root.mkdir();subprocess.run(['git','init','-q',str(root)],check=True)
    src=tmp_path/'private.py';src.write_text('def private(): pass');linked(src,root/'tracked.py')
    subprocess.run(['git','-C',str(root),'add','tracked.py'],check=True)
    s=KnowledgeStore(tmp_path/'index.db','w')
    with pytest.raises(ContractError):sync_repository(s,root,'repo')
    assert not s.search('private')['results']


@pytest.mark.parametrize('extra',['alie/__pycache__/hidden.pyc','sitecustomize.py','alie/rogue.pyd'])
def test_clean_release_refuses_unlisted_executable(tmp_path,extra):
    src=tmp_path/'release';m=make_source(src,'v');p=src/extra;p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(b'not reviewed')
    with pytest.raises(ContractError):verify_clean(src,m,digest(m))


def test_clean_release_embedded_manifest(tmp_path):
    src=tmp_path/'release';m=make_source(src,'v');mp=src/'release.manifest.json';mp.write_bytes(canonical(m))
    assert verify_clean(src,m,digest(m))==digest(m)
    mp.write_bytes(b'{}')
    with pytest.raises(ContractError):verify_clean(src,m,digest(m))


def test_signature_verifier_refuses_unlisted_importable_code(tmp_path):
    pytest.importorskip('cryptography')
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding,PublicFormat
    src=tmp_path/'source';m=make_source(src,'v');mp=tmp_path/'manifest.json';mp.write_bytes(canonical(m))
    key=Ed25519PrivateKey.generate();pub=key.public_key().public_bytes(Encoding.Raw,PublicFormat.Raw)
    kp=tmp_path/'key';kp.write_bytes(pub);sg=tmp_path/'sig';sg.write_bytes(key.sign(canonical(m)))
    (src/'sitecustomize.py').write_text('raise RuntimeError()')
    with pytest.raises(ContractError):supply_chain.verify_signed_release(src,mp,sg,kp,hashlib.sha256(pub).hexdigest())


def test_worker_private_import_and_environment(tmp_path,monkeypatch):
    monkeypatch.setenv('OPENAI_API_KEY','sentinel-secret');monkeypatch.setenv('PYTHONPATH',str(tmp_path))
    def run(argv,*,stdout,env,cwd,close_fds,**kwargs):
        assert '-I' in argv and '-B' in argv and close_fds
        assert 'OPENAI_API_KEY' not in env and 'PYTHONPATH' not in env
        assert env['HOME']==cwd and env['APPDATA']==cwd and env['HF_HOME']==cwd
        assert int(env['ALIE_WORKER_PARENT_PID'])==os.getpid()
        assert Path(cwd).is_dir() and Path(cwd)!=Path.cwd()
        stdout.write(canonical({'ok':True,'result':{'passed':True}}));return SimpleNamespace(returncode=0)
    monkeypatch.setattr(knowledge_cli.subprocess,'run',run)
    assert knowledge_cli.worker({'op':'search'},1)=={'passed':True}


def test_worker_does_not_import_cwd_shadow(tmp_path,monkeypatch):
    # Actual child should report invalid command, not import untrusted psutil/alie
    # modules in the caller's working directory.
    marker=tmp_path/'executed';(tmp_path/'psutil.py').write_text(f'open({str(marker)!r},"w").write("bad")')
    monkeypatch.chdir(tmp_path)
    with pytest.raises(ContractError,match='unsupported worker operation'):
        knowledge_cli.worker({'op':'unrecognized'},5)
    assert not marker.exists()


@pytest.mark.skipif(not sys.platform.startswith('linux'),reason='Linux seccomp integration')
def test_native_seccomp_blocks_socket_and_child():
    code='''import errno,os,socket,subprocess,sys
from alie.parser_isolation import restrict_linux_parser
restrict_linux_parser()
for f in (lambda:socket.socket(),lambda:subprocess.run([sys.executable,'-c','pass']),os.fork):
 try:f()
 except OSError as e:assert e.errno==errno.EPERM,e
 else:raise AssertionError('operation unexpectedly permitted')
print('kernel restrictions verified')
'''
    p=subprocess.run([sys.executable,'-B','-c',code],capture_output=True,text=True,timeout=10)
    assert p.returncode==0,p.stderr
    assert 'kernel restrictions verified' in p.stdout


def test_office_special_member_rejected():
    pytest.importorskip('defusedxml')
    b=io.BytesIO();member=zipfile.ZipInfo('word/alias');member.create_system=3;member.external_attr=(stat.S_IFLNK|0o777)<<16
    with zipfile.ZipFile(b,'w') as z:z.writestr(member,'private')
    with pytest.raises(ContractError,match='member type'):office_check(b.getvalue())


def test_scan_duplicate_inventory_refused():
    rows=[{'name':'example-pkg','version':'1','vulns':[]},{'name':'Example_Pkg','version':'1','vulns':[]}]
    with pytest.raises(ContractError):summarize(canonical({'dependencies':rows}),0)


def test_scan_invalid_skipped_row_refused():
    with pytest.raises(ContractError):summarize(canonical({'dependencies':[{'name':'x','skip_reason':None}]}),0)


def test_stop_exact_run_id(tmp_path):
    control=lifecycle.ForegroundRun(tmp_path);control.publish('running')
    with pytest.raises(ContractError,match='target changed'):lifecycle.request_stop(tmp_path,wait_seconds=0,expected_run='0'*32)
    assert not control.stop_path.exists()


def test_restart_rejects_invalid_budgets_before_stop(tmp_path,monkeypatch):
    from alie import lifecycle_supervisor as sup
    p=tmp_path/'peaks.json';p.write_text('{}')
    monkeypatch.setattr(sup,'request_stop',lambda *a,**k:pytest.fail('invalid budget must not stop runtime'))
    with pytest.raises(ContractError):sup.restart(tmp_path,'a'*32,p,wait_seconds=1)


def test_restart_never_replays_uncertain_shutdown(tmp_path,monkeypatch):
    from alie import lifecycle_supervisor as sup
    p=tmp_path/'peaks.json';p.write_bytes(canonical(profile().record['peaks']))
    r=lifecycle.ForegroundRun(tmp_path);r.publish('running')
    monkeypatch.setattr(sup,'request_stop',lambda *a,**k:{'state':'pending_or_recovery_required'})
    monkeypatch.setattr(sup,'start_detached',lambda *a,**k:pytest.fail('uncertain shutdown cannot restart'))
    with pytest.raises(ContractError,match='shutdown not confirmed'):sup.restart(tmp_path,r.record['run_id'],p,wait_seconds=1)


def test_detached_real_subprocess_controller_protocol(setup_fixture,monkeypatch):
    from alie import lifecycle_supervisor as sup
    f=setup_fixture;install.install(f.repo,f.work)
    p=f.work/'peaks.json';p.write_bytes(canonical(profile().record['peaks']))
    # Real child process and SQLite-free lifecycle protocol; native Windows
    # launch is a fixture here, not claimed to have occurred.
    code='''import sys,time
from pathlib import Path
from alie.lifecycle import ForegroundRun
from alie.install import setup_lock
work=Path(sys.argv[1]);key=sys.stdin.buffer.readline().strip();assert key.startswith(b'sk-alie-lab-')
with setup_lock(work):
 r=ForegroundRun(work);r.publish('running')
 for _ in range(100):
  if r.stop_requested():r.publish('stopped');break
  time.sleep(.05)
 else:r.publish('failed')
'''
    children=[]
    def spawn(work,peaks,profile,settings,context,key,expected):
        child=subprocess.Popen([sys.executable,'-B','-c',code,str(work)],stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        children.append(child);child.stdin.write((key+'\n').encode());child.stdin.close();return child
    monkeypatch.setattr(sup,'_spawn',spawn)
    try:
        result=sup.start_detached(f.work,p,wait_seconds=5)
        assert result['state']=='controller_present' and result['client_key'].startswith('sk-alie-lab-')
        assert result['client_key'].encode() not in (f.work/'lifecycle.json').read_bytes()
        # Explicit restart verifies the old controller actually exited first.
        result2=sup.restart(f.work,result['run_id'],p,wait_seconds=5)
        assert result2['run_id']!=result['run_id'] and result2['client_key']!=result['client_key']
        assert lifecycle.request_stop(f.work,wait_seconds=5,expected_run=result2['run_id'])['state']=='stopped'
        for child in children:assert child.wait(timeout=5)==0
    finally:
        for child in children:
            if child.poll() is None:child.kill();child.wait(timeout=5)


def test_installation_backup_preserves_reviewed_profile(setup_fixture,tmp_path):
    from alie.installation_backup import backup_installation,restore_installation,PROFILE_FILE,SETTINGS_FILE
    from alie.agent_store import AgentStore
    f=setup_fixture;install.install(f.repo,f.work)
    settings=candidates(4,'gpu_layers')[1];manifest=read_json(f.work/'worker.manifest.json')
    p=lab_deploy.trial_profile(manifest,8192,settings,None,fingerprint(f.host,'GPU-test'),profile().record['peaks'])
    pp=tmp_path/'profile.json';pp.write_bytes(canonical(p));sp=tmp_path/'settings.json';sp.write_bytes(canonical(settings))
    db=f.work/'agents.db';AgentStore(db);entries=[{'name':'agent','domain':'agent','source':str(db)}]
    root=tmp_path/'backup';r=backup_installation(f.work,root,entries,offline_reviewed=True,profile=pp,worker_settings=sp)
    target=tmp_path/'restored';restore_installation(root,target,r['manifest_sha256'],offline_reviewed=True)
    assert read_json(target/'metadata'/PROFILE_FILE)==p and read_json(target/'metadata'/SETTINGS_FILE)==settings
    sp.write_bytes(canonical(candidates(4,'gpu_layers')[2]))
    with pytest.raises(ContractError):backup_installation(f.work,tmp_path/'bad',entries,offline_reviewed=True,profile=pp,worker_settings=sp)
    assert not (tmp_path/'bad').exists()


def test_retire_restore_native_groups_preserves_models(setup_fixture,tmp_path):
    from alie.runtime_retirement import retirement_plan,change_retirement,MARKER
    f=setup_fixture;install.install(f.repo,f.work);model=f.model.read_bytes();receipt=(f.work/'install.json').read_bytes()
    plan=retirement_plan(f.work);expected=plan['plan_sha256']
    assert plan['state']=='active' and not (f.work/MARKER).exists()
    with pytest.raises(ContractError):change_retirement(f.work,expected)
    assert change_retirement(f.work,expected,offline_reviewed=True)['state']=='retired'
    assert not (f.work/'artifacts/runtime').exists() and not (f.work/'artifacts/swap').exists()
    assert f.model.read_bytes()==model and (f.work/'install.json').read_bytes()==receipt
    with pytest.raises(ContractError,match='retired'):install.install(f.repo,f.work)
    assert change_retirement(f.work,expected,offline_reviewed=True,restore=True)['state']=='restored'
    assert retirement_plan(f.work)['state']=='active' and not (f.work/MARKER).exists()
    install.install(f.repo,f.work,offline=True)
    assert f.calls==list(install.CORE)


def test_retirement_interruption_resumes_without_delete(setup_fixture,monkeypatch):
    from alie import runtime_retirement as retire
    f=setup_fixture;install.install(f.repo,f.work);plan=retire.retirement_plan(f.work);expected=plan['plan_sha256']
    orig=os.rename
    def interrupted(src,dst,*a,**kw):
        if Path(src).name=='swap':raise OSError('injected interrupted move')
        return orig(src,dst,*a,**kw)
    monkeypatch.setattr(retire.os,'rename',interrupted)
    with pytest.raises(OSError):retire.change_retirement(f.work,expected,offline_reviewed=True)
    assert retire.retirement_plan(f.work)['groups']=={'runtime':'retired','swap':'active'}
    monkeypatch.setattr(retire.os,'rename',orig)
    assert retire.change_retirement(f.work,expected,offline_reviewed=True)['state']=='retired'
    assert retire.change_retirement(f.work,expected,offline_reviewed=True,restore=True)['state']=='restored'


def test_retirement_refuses_modified_runtime(setup_fixture):
    from alie.runtime_retirement import retirement_plan,change_retirement,MARKER
    f=setup_fixture;install.install(f.repo,f.work);expected=retirement_plan(f.work)['plan_sha256']
    (f.work/'artifacts/runtime/llama-server.exe').write_bytes(b'bad')
    with pytest.raises(ContractError):change_retirement(f.work,expected,offline_reviewed=True)
    assert not (f.work/MARKER).exists()


def test_supervisor_owns_pid_verifies_venv_launcher_and_rejects_spoofing(monkeypatch):
    import psutil
    from alie import lifecycle_supervisor as sup

    class FakeProc:
        def __init__(self,pid,ppid,created,exe,running=True,status=psutil.STATUS_RUNNING):
            self._pid=pid;self._ppid=ppid;self._created=created;self._exe=exe;self._running=running;self._status=status
        def ppid(self):return self._ppid
        def create_time(self):return self._created
        def exe(self):return self._exe
        def is_running(self):return self._running
        def status(self):return self._status

    venv_py=r'C:\ALIE\venv\Scripts\python.exe'
    base_py=r'C:\Python312\python.exe'
    monkeypatch.setattr(sup.os,'name','nt')
    monkeypatch.setattr(sup.sys,'executable',venv_py)
    monkeypatch.setattr(sup.sys,'_base_executable',base_py,raising=False)

    procs={
        100:FakeProc(100,10,1000.0,venv_py),
        200:FakeProc(200,100,1001.0,base_py),
    }
    monkeypatch.setattr(psutil,'Process',lambda pid:procs[pid])
    assert sup._owns_pid(200,100,row_created=1001.0,child_created=1000.0) is True
    # Reject PID reuse / mismatched creation time.
    assert sup._owns_pid(200,100,row_created=999.0,child_created=1000.0) is False
    assert sup._owns_pid(100,100,row_created=999.0,child_created=1000.0) is False
    # Reject unexpected intermediate process.
    procs[100]=FakeProc(100,10,1000.0,r'C:\Windows\System32\cmd.exe')
    assert sup._owns_pid(200,100,row_created=1001.0,child_created=1000.0) is False
    # Reject inaccessible process.
    monkeypatch.setattr(psutil,'Process',lambda pid:(_ for _ in ()).throw(psutil.AccessDenied(pid)))
    assert sup._owns_pid(200,100,row_created=1001.0,child_created=1000.0) is False
