"""Phase 2: hardware adaptation, reviewed context selection and safe eviction."""
import asyncio
import struct
from pathlib import Path
from types import SimpleNamespace
import pytest
from alie.common import ContractError,canonical,digest
from alie.hardware_profiles import LIGHT_RECORD,light_settings,select_gpu,capability_report
from alie.hardware import parse_gpu_inventory
from alie.lab_monitor import fingerprint,GlobalSampler,Watchdog,ResourcePressure
from alie.lab_deploy import trial_profile,PIN,SWAP_PIN
from alie.profiles import Profile
from alie.worker_tuning import candidates,make_plan
from alie.calibration import installed_profiles
from alie.context_selection import choose
from alie.model_memory import metadata,estimate
from alie.lab_service import LabService

MIB=1024**2

def host():
    return {'os':'Windows','release':'fixture','cpu':'fixture','logical_cpus':8,'ram_total':16*1024*MIB,'ram_available':10*1024*MIB,'commit_available':10*1024*MIB,'measured_monotonic':100.,'probe_errors':[],'gpus':parse_gpu_inventory('GPU-X, GTX 1650, driver, 4096, 3500, 40, 7.5')}

def manifest():
    return dict(zip(('model_source','model_revision','quantization','model_files'),(LIGHT_RECORD[k] for k in ('source','revision','quantization','files'))),schema=1,runtime_commit=PIN,swap_commit=SWAP_PIN,runtime_files=[],swap_files=[])

def peaks(vram=512*MIB):
    return {p:{'ram':512*MIB,'vram':vram,'commit':512*MIB,'wddm':0} for p in ('cold','warm','decode')}

def profile(ctx=2048,settings=None,budget=None,output=512):
    h=host();return trial_profile(manifest(),ctx,settings or light_settings(8),None,fingerprint(h,'GPU-X'),budget or peaks(),output)


def test_case_insensitive_gpu_alias():
    with pytest.raises(ContractError):parse_gpu_inventory('GPU-A,g,d,4096,3000,40,7.5\ngpu-a,g,d,4096,3000,40,7.5')
    h=host();h['gpus'].append(dict(h['gpus'][0],uuid='gpu-x',compute_capability='8.6'))
    with pytest.raises(ContractError):select_gpu(h,True)


def test_capability_report_no_auto_admission():
    r=capability_report(host());assert r['modes'][0]['status']=='experimental_candidate';assert r['modes'][1]['status']=='unavailable';assert r['modes'][2]['status']=='not_implemented';assert r['runtime_start_authorized'] is False


def installation(tmp_path,monkeypatch,gpu='GPU-X'):
    import alie.install as install
    monkeypatch.setattr(install,'installed_manifest',lambda *a:manifest())
    monkeypatch.setattr(install,'target_gpu',lambda *a,**k:(host(),'GPU-X'))
    (tmp_path/'install.json').write_bytes(canonical({'status':'installed_unqualified','production_approved':False,'runtime_start_authorized':False,'gpu_uuid':gpu}))


def test_light_defaults(tmp_path,monkeypatch):
    installation(tmp_path,monkeypatch)
    result=installed_profiles(tmp_path,{str(c):peaks() for c in (1024,2048,4096)})
    assert [p['context'] for p in result['profiles']]==[1024,2048,4096]
    assert all(p['output']==512 for p in result['profiles'])


def test_light_explicit_output_rejected(tmp_path,monkeypatch):
    installation(tmp_path,monkeypatch)
    with pytest.raises(ContractError):installed_profiles(tmp_path,{'2048':peaks()},[2048],1024)


def test_light_changed_gpu(tmp_path,monkeypatch):
    installation(tmp_path,monkeypatch,'GPU-Y')
    with pytest.raises(ContractError,match='identity changed'):installed_profiles(tmp_path,{'2048':peaks()},[2048],512)


def test_tuning_round_uses_anchor():
    a=dict(light_settings(8),gpu_layers=24,batch=256,ubatch=128)
    rows=candidates(8,'threads',light=True,anchor_settings=a)
    assert rows[0]==a and all(r['gpu_layers']==24 and r['batch']==256 for r in rows)
    p=make_plan(manifest(),'a'*64,8,'threads',{digest(r):peaks() for r in rows},context=4096,output=256,anchor_settings=a)
    assert all(r['context']==4096 and r['output']==256 for r in p['profiles'])
    assert p['worker_settings'][p['baseline']]==a


def test_tuning_prunes_invalid_batch():
    a=dict(light_settings(8),batch=512,ubatch=256)
    assert all(r['batch']>=r['ubatch'] for r in candidates(8,'batch',light=True,anchor_settings=a))
    with pytest.raises(ContractError):candidates(8,'threads',light=True,anchor_settings=dict(a,threads=16))


def test_tuning_does_not_silently_clamp():
    rows=candidates(8,'gpu_layers',light=True)
    with pytest.raises(ContractError):make_plan(manifest(),'a'*64,8,'gpu_layers',{digest(r):peaks() for r in rows},output=1024)


def test_select_smallest_fitting():
    h=host();p=[profile(c) for c in (4096,2048,1024)]
    r=choose(manifest(),h,'GPU-X',p,700,256,overhead=32,now=100.)
    assert r['recommended_profile']==digest(p[2]) and not r['runtime_start_authorized']
    r=choose(manifest(),h,'GPU-X',p,900,256,now=100.)
    assert r['recommended_profile']==digest(p[1])


def test_select_rejects_headroom_and_capacity():
    h=host();p=[profile(1024,budget=peaks(3000*MIB)),profile(2048)]
    r=choose(manifest(),h,'GPU-X',p,100,128,now=100.)
    assert r['recommended_profile']==digest(p[1]);assert 'headroom' in r['candidates'][0]['reasons'][0]
    assert choose(manifest(),h,'GPU-X',p,4096,128,now=100.)['recommended_profile'] is None
    assert choose(manifest(),h,'GPU-X',p,100,128,now=103.)['recommended_profile'] is None


def test_select_requires_exact_settings():
    h=host();s=dict(light_settings(8),gpu_layers=4);p=profile(settings=s)
    with pytest.raises(ContractError):choose(manifest(),h,'GPU-X',[p],100,128,now=100.)
    assert choose(manifest(),h,'GPU-X',[p],100,128,settings={digest(p):s},now=100.)['recommended_profile']==digest(p)


def test_select_rejects_duplicates_and_zero_budget():
    h=host();p=profile()
    with pytest.raises(ContractError):choose(manifest(),h,'GPU-X',[p,p],100,128,now=100.)
    with pytest.raises(ContractError):choose(manifest(),h,'GPU-X',[profile(budget=peaks(0))],100,128,now=100.)


def gguf(path, *, overlap=False, unknown=False, truncated=False, badrow=False):
    def st(x):b=x.encode();return struct.pack('<Q',len(b))+b
    d={'general.architecture':'qwen2','qwen2.block_count':2,'qwen2.context_length':4096,'qwen2.embedding_length':128,'qwen2.attention.head_count':2,'qwen2.attention.head_count_kv':1}
    entries=[('blk.0.w',256,12,0),('blk.1.w',255 if badrow else 256,999 if unknown else 14,0 if overlap else 160),('output.weight',16,0,384)]
    b=b'GGUF'+struct.pack('<IQQ',3,len(entries),len(d))+b''.join(st(k)+(struct.pack('<I',8)+st(v) if isinstance(v,str) else struct.pack('<II',4,v)) for k,v in d.items())
    b+=b''.join(st(n)+struct.pack('<IQIQ',1,dim,t,o) for n,dim,t,o in entries)
    b+=b'\0'*((-len(b))%32)+b'\0'*(400 if truncated else 448);path.write_bytes(b)


def test_tensor_estimate_actual_descriptor_sizes(tmp_path):
    p=tmp_path/'m.gguf';gguf(p)
    m=metadata(p,include_tensors=True);r=estimate(m,1024,gpu_layers=1)
    assert r['tensor_inventory']['layer_tensor_bytes']==[144,210]
    assert r['tensor_inventory']['tensor_payload_bytes']==418
    assert r['offload_scenario']['gpu_repeating_tensor_payload_bytes']==210
    assert r['offload_scenario']['unassigned_non_layer_tensor_bytes']==64
    assert estimate(m,1024,gpu_layers=0)['offload_scenario']['gpu_repeating_tensor_payload_bytes']==0
    assert r['gpu_weight_bytes'] is None and r['admission_budget'] is None


@pytest.mark.parametrize('issue',['overlap','unknown','truncated','badrow'])
def test_tensor_inventory_rejects_invalid(tmp_path,issue):
    p=tmp_path/'m.gguf';gguf(p,**{issue:True})
    with pytest.raises(ContractError):metadata(p,include_tensors=True)


def test_nvml_impossible_capacity():
    s=GlobalSampler.__new__(GlobalSampler);s.total=4096*MIB;s.host_hash='a'*64;s.handle=None
    s.nv=SimpleNamespace(nvmlDeviceGetMemoryInfo=lambda _:SimpleNamespace(total=s.total,free=s.total+1),nvmlDeviceGetTemperature=lambda *_:40,NVML_TEMPERATURE_GPU=0)
    s.ps=SimpleNamespace(virtual_memory=lambda:SimpleNamespace(total=16*1024*MIB,available=10*1024*MIB));s.commit=lambda:10*1024*MIB
    with pytest.raises(ContractError):s()


@pytest.mark.parametrize('failure',[None,'invalid','reserve','cold'])
def test_pressure_eviction_is_bounded_and_verified(failure):
    async def go():
        events=[];p=Profile.parse(profile());w=SimpleNamespace(on_fault=None)
        async def check(peak):
            events.append(('check',peak['vram']))
            if len(events)==3: # warm check after idle and ownership proof
                raise ContractError('stale') if failure=='invalid' else ResourcePressure('warm pressure')
            if failure=='reserve' and peak['vram']==0:raise ResourcePressure('reserve')
            if failure=='cold' and events[-2][0]=='empty':raise ResourcePressure('cold pressure')
        w.check=check
        async def idle(a):events.append(('idle',a))
        async def unload(a):events.append(('unload',a))
        def resident():events.append(('resident',True));return True
        def empty():events.append(('empty',True));return True
        svc=LabService(p,None,SimpleNamespace(idle=idle,unload=unload),w,lambda:None,prove_resident=resident,prove_empty=empty)
        svc.warm=True;svc.resident=p.alias
        if failure:
            with pytest.raises(ContractError):await svc.prepare_residency(p)
        else:
            await svc.prepare_residency(p);assert not svc.warm and svc.resident is None and svc.pressure_evictions==1
        assert sum(x[0]=='unload' for x in events)==(0 if failure in ('invalid','reserve') else 1)
    asyncio.run(go())


def test_short_context_probe_requires_matching_active_profile(monkeypatch):
    import alie.context_probe as cp
    from contextlib import nullcontext
    f={'schema':1,'alias':'local-worker','context':1024,'max_tokens':128,'target_input_tokens':896,'messages':[{'role':'user','content':'fixture'}],'expected_text':'OK'}
    ident={'instance_id':'a'*32,'epoch':1}
    health={**ident,'plan_id':'b'*64,'host_hash':'c'*64,'busy':False,'profile_contexts':{'local-worker':{'context':1024,'output':512}}}
    monkeypatch.setattr(cp,'health_identity',lambda *a:ident)
    monkeypatch.setattr(cp,'bounded_json',lambda r:health)
    client=SimpleNamespace(stream=lambda *_:nullcontext(None))
    monkeypatch.setattr(cp,'chat',lambda *a,**k:{'usage':{'prompt_tokens':896,'completion_tokens':2}})
    assert cp.run_context(client,f,'b'*64,'c'*64)['passed']
    health['profile_contexts']['local-worker']['context']=2048
    with pytest.raises(ContractError,match='active reviewed profile'):cp.run_context(client,f,'b'*64,'c'*64)


def test_low_worker_default_start(tmp_path,monkeypatch):
    import alie.install as install
    installation(tmp_path,monkeypatch)
    monkeypatch.setattr(install,'setup_lock',lambda _:__import__('contextlib').nullcontext())
    import alie.hardware
    monkeypatch.setattr(alie.hardware,'preflight',lambda *a,**k:None)
    path=tmp_path/'peaks.json';path.write_bytes(canonical(peaks()))
    import alie.lab_deploy
    seen=[]
    monkeypatch.setattr(alie.lab_deploy,'run_windows',lambda *a,**k:seen.append(a[6]))
    install.launch_worker(tmp_path,path)
    assert seen==[2048]


def test_device_precheck_requires_real_enumeration():
    from alie.install import cuda_device_list_valid as valid
    assert valid('ggml_cuda_init: found 1 CUDA devices\nAvailable devices:\n  CUDA0: NVIDIA GeForce GTX 1650 (4096 MiB, 3500 MiB free)\n',light=True)
    assert valid('Available devices:\n  CUDA0: NVIDIA GeForce RTX 3060 (12288 MiB, 10000 MiB free)\n')
    assert not valid('ggml_cuda_init: failed CUDA initialization\nAvailable devices:\n  (none)\n',light=True)
    assert not valid('Available devices:\n  CUDA0: GTX 1650 (4096 MiB, 5000 MiB free)\n',light=True)
    assert not valid('Available devices:\n  CUDA0: GTX 1650 (4096 MiB, 3000 MiB free)\n  CUDA1: GTX 1650 (4096 MiB, 3000 MiB free)\n',light=True)


def test_light_preflight_requires_thermal_evidence():
    from alie.hardware import preflight
    h=host();h['gpus'][0]['temperature_c']=None
    with pytest.raises(ContractError,match='thermal'):preflight(h,'GPU-X',1,1,1,now=100.,light=True)


def test_legacy_explicit_compute_capability_mismatch():
    h=host();h['gpus'][0].update(name='NVIDIA RTX 3060',vram_total=12*1024*MIB,compute_capability='7.5')
    with pytest.raises(ContractError):select_gpu(h)


def test_parse_gpu_inventory_accepts_decimal_temperature():
    rows=parse_gpu_inventory('GPU-X, NVIDIA GeForce GTX 1650, 621.47, 4096, 3935, 74.30, 7.5')
    assert rows[0]['temperature_c']==74


def test_winjob_conhost_exclusion_requires_verified_job_parent(monkeypatch):
    import os
    import psutil
    from alie.winjob import WindowsJob

    conhost=os.path.normcase(os.path.realpath(os.path.join(os.environ.get('SystemRoot',r'C:\Windows'),'System32','conhost.exe')))
    swap_exe=r'C:\ALIE\swap\llama-swap.exe'

    class FakeProc:
        def __init__(self,pid,ppid,created,exe):
            self._pid=pid;self._ppid=ppid;self._created=created;self._exe=exe
        def ppid(self):return self._ppid
        def create_time(self):return self._created
        def exe(self):return self._exe

    job=object.__new__(WindowsJob)
    job.job=object()
    job.jobapi=SimpleNamespace(
        JobObjectBasicProcessIdList=1,
        QueryInformationJobObject=lambda j,k:[10,20,30,40,50],
    )
    procs={
        10:FakeProc(10,1,100.0,swap_exe),
        20:FakeProc(20,10,101.0,conhost),          # genuine conhost child of 10
        30:FakeProc(30,999,101.0,conhost),         # conhost whose parent is NOT in job
        40:FakeProc(40,10,99.0,conhost),           # conhost older than parent (PID reuse)
        50:FakeProc(50,10,101.0,r'C:\Temp\conhost.exe'),  # non-System32 conhost
    }
    monkeypatch.setattr(psutil,'Process',lambda pid:procs[pid])
    assert job._worker_pids()==[10,30,40,50]


@pytest.mark.parametrize('vram_gb,expected_tier',[
    (4,'UltraLight'),
    (6,'Lightweight'),
    (8,'Balanced'),
    (12,'Performance'),
    (16,'Advanced'),
    (24,'Extended'),
    (48,'Extended'),
])
def test_phase21_capability_hardware_tiers(vram_gb,expected_tier):
    from alie.hardware_profiles import classify_vram_tier,classify_hardware
    tier=classify_vram_tier(vram_gb*1024*MIB)
    assert tier is not None and tier['name']==expected_tier
    h={'os':'Windows','release':'11','cpu':'x86_64','cpu_arch':'AMD64','physical_cpus':8,'logical_cpus':16,
       'ram_total':32*1024*MIB,'ram_available':24*1024*MIB,'commit_available':28*1024*MIB,
       'disk_total':500*1024*MIB,'disk_free':200*1024*MIB,'measured_monotonic':100.,'probe_errors':[],
       'gpus':parse_gpu_inventory(f'GPU-GEN, Generic {vram_gb}GB GPU, 551.61, {vram_gb*1024}, {vram_gb*1024-512}, 45, 8.6')}
    cls=classify_hardware(h)
    assert cls['primary_tier']==expected_tier
    assert cls['backend']=='cuda'
    assert cls['gpus'][0]['driver_compatibility']['compatible'] is True
    assert cls['gpus'][0]['shared_gpu_memory']['state']=='estimated'
    assert cls['production_approved'] is False and cls['runtime_start_authorized'] is False


def test_phase21_preserves_gtx1650_rtx3060_and_cpu_only():
    from alie.hardware_profiles import classify_hardware
    h1650=host()
    c1650=classify_hardware(h1650)
    assert c1650['primary_tier']=='UltraLight' and c1650['gpus'][0]['gtx1650_compatible'] is True

    h3060=host();h3060['gpus']=parse_gpu_inventory('GPU-3060, NVIDIA GeForce RTX 3060, 551.61, 12288, 11000, 42, 8.6')
    c3060=classify_hardware(h3060)
    assert c3060['primary_tier']=='Performance' and c3060['gpus'][0]['rtx3060_compatible'] is True

    hcpu={'os':'Windows','release':'11','cpu':'x86_64','cpu_arch':'AMD64','physical_cpus':6,'logical_cpus':12,
          'ram_total':16*1024*MIB,'ram_available':12*1024*MIB,'commit_available':14*1024*MIB,
          'measured_monotonic':100.,'probe_errors':['nvidia-smi unavailable or invalid'],'gpus':[]}
    ccpu=classify_hardware(hcpu)
    assert ccpu['primary_tier']=='CPUOnly' and ccpu['backend']=='cpu' and ccpu['cpu_only_eligible'] is True


def test_phase22_cpu_only_runtime_and_governor(tmp_path):
    from alie.hardware import cpu_preflight
    from alie.hardware_profiles import cpu_worker_profile,optimal_cpu_threads
    from alie.governor import evaluate
    h={'os':'Windows','release':'11','cpu':'x86_64','physical_cpus':6,'logical_cpus':12,
       'ram_total':16*1024*MIB,'ram_available':10*1024*MIB,'commit_available':10*1024*MIB,
       'measured_monotonic':100.,'probe_errors':['nvidia-smi unavailable or invalid'],'gpus':[]}
    assert optimal_cpu_threads(h)==5
    prof=cpu_worker_profile(h,context=2048)
    assert prof['backend']=='cpu' and prof['gpu_layers']==0 and prof['gpu_telemetry'] is None
    assert prof['peaks']['vram']==0 and prof['peaks']['wddm']==0
    pre=cpu_preflight(h,prof['peaks']['ram'],prof['peaks']['commit'],now=100.5)
    assert pre['global_headroom_pass'] is True and pre['backend']=='cpu' and pre['gpu_telemetry']=='not_applicable_cpu_only'

    # Governor evaluates CPU-only profile without requiring VRAM/WDDM headroom
    p=Profile.parse(profile(budget=peaks(0)))
    snap={'monotonic_s':100.,'host_hash':p.host_hash,'complete':True,'cpu_only':True,
          'headroom_bytes':{'ram':8*1024*MIB,'vram':0,'commit':8*1024*MIB,'wddm':0}}
    res=evaluate(p,'cold',snap,100.5)
    assert res['action']=='admit_policy_only' and res['mode']=='cpu_only'
    # GPU profile must be rejected in cpu_only mode
    gpu_p=Profile.parse(profile(budget=peaks(512*MIB)))
    assert evaluate(gpu_p,'cold',{'monotonic_s':100.,'host_hash':gpu_p.host_hash,'complete':True,'cpu_only':True,
                                  'headroom_bytes':{'ram':8*1024*MIB,'vram':0,'commit':8*1024*MIB,'wddm':0}},100.5)['action']=='reject'


def test_phase22_render_cpu_worker(tmp_path):
    import hashlib
    from alie.configure import render_cpu_worker,ALIAS
    rt=tmp_path/'llama-server.exe';rt.write_bytes(b'MZ-fake-server')
    mdl=tmp_path/'model.gguf';mdl.write_bytes(b'GGUF'+b'\0'*64)
    m={'schema':1,'alias':ALIAS,'status':'lab_candidate',
       'runtime_commit':'1579b02545274244eb159d204218d8dfab37baf0',
       'runtime_files':[{'path':'llama-server.exe','bytes':rt.stat().st_size,'sha256':hashlib.sha256(rt.read_bytes()).hexdigest()}],
       'model_files':[{'path':'model.gguf','bytes':mdl.stat().st_size,'sha256':hashlib.sha256(mdl.read_bytes()).hexdigest()}]}
    res=render_cpu_worker(tmp_path,m,tmp_path/'state',context=2048,threads=4)
    assert res['backend']=='cpu' and res['status']=='LAB_ONLY'
    lab=(tmp_path/'state'/'lab.json').read_text(encoding='utf-8')
    assert '"--n-gpu-layers","0"' in lab and '"backend":"cpu"' in lab


def test_phase23_automatic_model_selection(tmp_path):
    from alie.hardware_profiles import select_model,LIGHT_MODEL,LIGHT_RECORD
    h=host()
    # Not installed -> requires download approval for substantial download
    sel=select_model(h,task='coding',context=2048,download_approved=False)
    assert sel['status']=='download_approval_required'
    assert sel['requires_approval'] is True
    assert sel['selected']['name']==LIGHT_MODEL
    assert sel['selected']['files'][0]['sha256']==LIGHT_RECORD['files'][0]['sha256']

    # Approved -> selected
    sel_ok=select_model(h,task='coding',context=2048,download_approved=True)
    assert sel_ok['status']=='selected' and sel_ok['requires_approval'] is False

    # Installed verified artifact -> reused without requiring download approval
    small_file=tmp_path/'small.gguf'
    small_bytes=b'GGUF'+b'\0'*32
    small_file.write_bytes(small_bytes)
    import hashlib
    reg=[{
        'name':'local-verified','source':'https://huggingface.co/example/model','revision':'a'*40,
        'quantization':'Q4_K_M','architecture':'qwen2','license':'Apache-2.0',
        'files':[{'path':'small.gguf','bytes':len(small_bytes),'sha256':hashlib.sha256(small_bytes).hexdigest()}],
        'total_bytes':len(small_bytes),'max_context':4096,'tasks':['coding'],'min_ram_bytes':1024*MIB,'min_vram_bytes':512*MIB,
    }]
    reused=select_model(h,task='coding',context=2048,registry=reg,installed_root=tmp_path,download_approved=False)
    assert reused['status']=='selected' and reused['selected']['verified_installed'] is True and reused['download_bytes']==0

    # License filter & measured evidence filter
    no_ev=select_model(h,task='coding',context=2048,registry=reg,require_evidence=True)
    assert no_ev['status']=='no_compatible_model'
    with_ev=select_model(h,task='coding',context=2048,registry=reg,require_evidence=True,evidence={'local-verified':{'gate_pass':True}})
    assert with_ev['status']=='selected'


def test_phase26_native_memory_accounting(tmp_path):
    from alie.native_memory_report import native_memory_accounting
    h=host()
    rep=native_memory_accounting(tmp_path,gpu_snapshot=h,process_gpu=False)
    assert rep['global_dedicated_gpu']['state']=='measured'
    assert rep['global_dedicated_gpu']['adapters'][0]['used_bytes']['value']==(4096-3500)*MIB
    assert rep['process_working_set_bytes']['state']=='measured'
    assert rep['available_physical_ram']['available_bytes']['state']=='measured'
    assert rep['driver_reported_budgets']['wddm_process_budget_bytes']['state']=='unsupported'
    assert rep['driver_reported_budgets']['wddm_process_budget_bytes']['value'] is None
    assert rep['shared_gpu']['global_shared_limit_bytes']['state'] in ('estimated','unsupported')
    assert rep['runtime_start_authorized'] is False and rep['production_approved'] is False
