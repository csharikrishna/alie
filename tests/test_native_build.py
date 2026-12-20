from pathlib import Path
import pytest
import yaml
from alie.common import ContractError
from alie.native_build import RUNTIMES, cmake_commands, go_version, go_required, build_native
from alie.source_bundle import tree_inventory
from alie import lab_deploy as deploy
from alie.architect import BASE
from test_core import artifact
from test_m2 import profile
from test_m3 import fixture_suite, run, ProfileFrom
from test_lab import upstream


def test_configure_is_headless_and_preserves_candidate_output(tmp_path):
    for name in ('llama.cpp-pinned','llama.cpp-current','Betelgeuse','tandem.cpp'):
        cmd,build=cmake_commands(name,tmp_path/'src',tmp_path/'build','cpu',2)
        assert '-DLLAMA_BUILD_UI=OFF' in cmd and '-DFETCHCONTENT_FULLY_DISCONNECTED=ON' in cmd
        assert build[-3:]==['llama-server','-j','2']
    assert RUNTIMES['Betelgeuse'][1]=='bel-server'
    with pytest.raises(ContractError):cmake_commands('unknown',tmp_path,tmp_path,'cpu',2)
    with pytest.raises(ContractError):cmake_commands('llama.cpp-pinned',tmp_path,tmp_path,'cpu',0)


def test_go_toolchain_requirement(tmp_path):
    (tmp_path/'go.mod').write_text('module test\n\ngo 1.27.3\n')
    assert go_required(tmp_path)==(1,27,3)
    assert go_version('go version go1.23.2 linux/amd64')<go_required(tmp_path)
    with pytest.raises(ContractError):go_version('bad version')


def test_build_refuses_tampered_sources_and_wrong_pins(tmp_path):
    root=tmp_path/'source';name='llama.cpp-pinned';source=root/name;source.mkdir(parents=True);(source/'CMakeLists.txt').write_text('x')
    row=dict(tree_inventory(source),name=name,commit=RUNTIMES[name][0]);cat={'schema':1,'snapshots':{name:row}}
    with pytest.raises(ContractError,match='required source missing'):build_native(root,cat,name,tmp_path/'work',configure_only=True)
    with pytest.raises(ContractError,match='outside reviewed source'):build_native(root,cat,name,source/'build',configure_only=True)
    (source/'CMakeLists.txt').write_text('modified')
    with pytest.raises(ContractError,match='differs'):build_native(root,cat,name,tmp_path/'work',configure_only=True)


def test_32k_is_explicit_lab_tier():
    p=profile(context=32768)
    from alie.governor import context_check, ContextOverflow
    assert context_check(p,30720,2048,32768)==32768
    with pytest.raises(ContextOverflow):context_check(p,30720,2048,16384)


@pytest.mark.parametrize('pin,exe,lazy',[(deploy.PIN,'llama-server.exe','auto'),(deploy.CURRENT_PIN,'llama-server.exe','auto'),(deploy.BETELGEUSE_PIN,'bel-server.exe','on'),(deploy.TANDEM_PIN,'llama-server.exe','auto')])
def test_explicit_qwen_shards_and_challenger_contract(tmp_path,monkeypatch,pin,exe,lazy):
    root=tmp_path/'artifacts';root.mkdir()
    n=artifact(root,'native/'+exe,b'fake');sw=artifact(root,'swap/llama-swap.exe',b'fake')
    a=artifact(root,'qwen-00001-of-00002.gguf',b'GGUFone');b=artifact(root,'qwen-00002-of-00002.gguf',b'GGUFtwo')
    manifest={'schema':1,'runtime_commit':pin,'swap_commit':deploy.SWAP_PIN,'runtime_files':[n],'swap_files':[sw],'model_files':[a,b],'model_source':'synthetic','model_revision':'a'*40,'quantization':'UD-IQ4_XS'}
    monkeypatch.setattr(deploy,'candidate',lambda _: {'files':[a,b],'source':'synthetic','revision':'a'*40,'quantization':'UD-IQ4_XS'})
    settings=dict(BASE,context=32768,cache_mib=1024,lazy=lazy)
    result=deploy.render_trial(root,manifest,tmp_path/'trial',32768,settings,'qwen4-iq4xs')['record'];argv=result['argv']
    assert argv[0].endswith(exe) and argv[argv.index('--ple')+1].endswith('qwen-00002-of-00002.gguf')
    assert argv[argv.index('--ctx-size')+1]=='32768'
    if pin==deploy.BETELGEUSE_PIN:
        assert '--cpu-moe' not in argv and argv[argv.index('--n-cpu-moe')+1]=='25'
        assert '--override-tensor' in argv and '--lazy-mode' in argv
        with pytest.raises(ContractError):deploy.render_trial(root,manifest,tmp_path/'bad',32768,dict(settings,lazy='auto'),'qwen4-iq4xs')


def test_runtime_bundle_is_distinct_from_single_axis_comparison():
    from alie.m3_evidence import rank_trials
    suite=fixture_suite();a=profile(context=16384,alias='local-architect');b=ProfileFrom(a,runtime_hash='9'*64,config_hash='8'*64)
    ar=run(a,suite,10);br=run(b,suite,12);br['settings']['lazy']='on'
    with pytest.raises(ContractError):rank_trials([(a,ar),(b,br)],suite,'runtime')
    out=rank_trials([(a,ar),(b,br)],suite,'runtime_bundle')
    assert out['recommended_profile']==b.id and not out['runtime_start_authorized']
    assert 'not isolated' in out['interpretation']


def test_context_probe_measures_actual_usage_and_identity(monkeypatch):
    import alie.context_probe as cp
    f={'schema':1,'alias':'local-worker','context':32768,'max_tokens':1024,'target_input_tokens':31744,'messages':[{'role':'user','content':'fixture'}],'expected_text':'OK'}
    ident={'instance_id':'a'*32,'epoch':1}
    monkeypatch.setattr(cp,'health_identity',lambda *a:ident)
    def reply(c,p,expected_text):
        assert expected_text=='OK' and p['stream_options']['include_usage']
        return {'usage':{'prompt_tokens':31744,'completion_tokens':2}}
    monkeypatch.setattr(cp,'chat',reply)
    r=cp.run_context(None,f,'a'*64,'b'*64)
    assert r['passed'] and not r['production_approved']
    monkeypatch.setattr(cp,'chat',lambda *a,**kw:{'usage':{'prompt_tokens':10,'completion_tokens':2}})
    assert not cp.run_context(None,f,'a'*64,'b'*64)['passed']
    with pytest.raises(ContractError):cp.run_context(None,dict(f,target_input_tokens=32768),'a'*64,'b'*64)


def test_text_probe_checks_semantic_fixture(tmp_path,upstream):
    from alie.probe import chat,local_client
    state,ports=upstream
    from test_lab import PRIVATE,BODY
    with local_client(ports[0],PRIVATE) as c:
        assert chat(c,dict(BODY,stream=True),expected_text='OK')['content_chars']>0
        with pytest.raises(ContractError):chat(c,dict(BODY,stream=True),expected_text='NOT OK')


def test_mixed_runtime_binding_precedes_each_cold_load(tmp_path,upstream):
    from test_m4 import dual_scenario
    from test_lab import BODY
    async def run_test(c,l,svc,s):
        binds=[]
        def bind(alias):
            assert s.resident is None
            binds.append(alias)
            return True
        svc.bind_runtime=bind
        for alias in ['local-worker','local-worker','local-architect','local-architect','local-worker']:
            assert (await c.post('/v1/chat/completions',json=dict(BODY,model=alias))).status_code==200
        assert binds==['local-worker','local-architect','local-worker']
        svc.bind_runtime=lambda alias:False
        assert (await c.post('/v1/chat/completions',json=dict(BODY,model='local-architect'))).status_code==503
        assert l.status()['state']=='QUARANTINED' and s.abort==1
        assert s.calls.count((False,'/upstream/local-architect/v1/chat/completions/input_tokens'))==2
    dual_scenario(tmp_path,upstream,run_test)


def test_mixed_runtime_dual_recipe_uses_one_swap_and_distinct_executables(tmp_path,monkeypatch):
    from alie.m4_deploy import render_dual
    from alie.m4_service import DualLabService
    root=tmp_path/'artifacts';root.mkdir()
    wexe=artifact(root,'workerbin/llama-server.exe',b'fake worker');aexe=artifact(root,'architectbin/bel-server.exe',b'fake architect');swap=artifact(root,'swap/llama-swap.exe',b'fake swap')
    w=artifact(root,'worker.gguf',b'GGUFworker');a=artifact(root,'qwen-00001-of-00002.gguf',b'GGUFone');b=artifact(root,'qwen-00002-of-00002.gguf',b'GGUFtwo')
    common={'schema':1,'swap_commit':deploy.SWAP_PIN,'swap_files':[swap]}
    wm=dict(common,runtime_commit=deploy.PIN,runtime_files=[wexe],model_files=[w],model_source='worker',model_revision='a'*40,quantization='Q6_K')
    am=dict(common,runtime_commit=deploy.BETELGEUSE_PIN,runtime_files=[aexe],model_files=[a,b],model_source='architect',model_revision='b'*40,quantization='UD-IQ4_XS')
    monkeypatch.setattr(deploy,'verify_worker_identity',lambda _:None)
    monkeypatch.setattr(deploy,'candidate',lambda _: {'files':[a,b],'source':'architect','revision':'b'*40,'quantization':'UD-IQ4_XS'})
    h='c'*64;peaks=profile().record['peaks'];settings=dict(BASE,lazy='on',cache_mib=1024)
    def rec(m,c,s):return {'manifest':m,'profile':deploy.trial_profile(m,8192,s,c,h,peaks),'candidate':c,'settings':s}
    pp,r=render_dual(root,{'schema':1,'worker':rec(wm,None,None),'architect':rec(am,'qwen4-iq4xs',settings)},tmp_path/'dual')
    assert pp['local-worker'].record['runtime_hash']!=pp['local-architect'].record['runtime_hash']
    assert r['records']['worker']['argv'][0].endswith('llama-server.exe')
    assert r['records']['architect']['argv'][0].endswith('bel-server.exe')
    with pytest.raises(ContractError,match='binding proof'):DualLabService(pp,None,None,None,None,None)
