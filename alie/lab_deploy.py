"""Verified, explicitly supervised Windows lab deployment. No production activation.
Operator supplies reviewed artifacts and measured incremental budgets; pins are candidates.
"""
import asyncio, hashlib, secrets, subprocess, time, os, platform
from pathlib import Path
import yaml, uvicorn, psutil
from .resource_gate import default_gate
from .common import ContractError, atomic_write, canonical, digest, read_json
from .artifacts import verify_artifacts
from .configure import verify_worker_identity,safe_arg
from .architect import candidate,validate_settings
from .profiles import Profile,exact,integer
from .ledger import Ledger
from .winjob import WindowsJob
from .lab_runtime import SwapRuntime
from .lab_monitor import GlobalSampler,Watchdog
from .lab_service import LabService,create_app

PIN='1579b02545274244eb159d204218d8dfab37baf0'
SWAP_PIN='d7950a921be6863eb08fafd93bc9b410a1cdfa0e'
CURRENT_PIN='e985837fb173deda811150be0f003d585c950504'
# The reviewed current snapshot has native Windows unbuffered MoE reads.
# Lab candidate only; binary provenance and physical parity still required.
BETELGEUSE_PIN='957ba270805487823396c59ea4e09339bb4680b5'
TANDEM_PIN='6bf15136c20b06490b2b4073669fcb0521132b56'
RUNTIME_CANDIDATES={PIN:'baseline',CURRENT_PIN:'windows-direct-io-challenger',BETELGEUSE_PIN:'betelgeuse-qwen4-lab',TANDEM_PIN:'tandem-windows-lab'}

def render_trial(root, manifest, state, context, settings=None, candidate_id=None):
    """Generate a *new* isolated trial directory, with no auto-start or trusted claims.
    Supports pinned worker and the reviewed M3 model catalog; other runtimes remain gated.
    """
    exact(manifest,('schema','runtime_commit','swap_commit','runtime_files','swap_files','model_files','model_source','model_revision','quantization'))
    if type(manifest['schema']) is not int or manifest['schema']!=1 or manifest['runtime_commit'] not in RUNTIME_CANDIDATES or manifest['swap_commit']!=SWAP_PIN:raise ContractError('unexpected candidate pins')
    from .hardware_profiles import light_manifest,validate_recipe
    light=light_manifest(manifest)
    if context not in (1024,2048,4096,8192,16384,32768):raise ContractError('unsupported context')
    if state.exists():raise ContractError('trial directory must be new')
    alias='local-worker' if candidate_id is None else 'local-architect'
    if candidate_id is None:
        if manifest['runtime_commit'] in (BETELGEUSE_PIN,TANDEM_PIN):raise ContractError('challengers are isolated architect trials only')
        if not light:verify_worker_identity(manifest)
        if settings is not None:
            from .worker_tuning import validate_worker_settings
            if manifest['runtime_commit']!=PIN:raise ContractError('worker tuning requires reviewed baseline runtime')
            settings=validate_worker_settings(settings)
    else:
        m=candidate(candidate_id)
        if (manifest['model_files']!=m['files'] or manifest['model_source']!=m['source'] or manifest['model_revision']!=m['revision'] or manifest['quantization']!=m['quantization']):raise ContractError('architect artifact identity mismatch')
        settings=validate_settings(settings)
        if settings['context']!=context or settings['speculation']:raise ContractError('unpinned optimization not supported')
        if settings['lazy']!='auto' and manifest['runtime_commit']!=BETELGEUSE_PIN:raise ContractError('lazy setting only in isolated Betelgeuse recipe')
        if manifest['runtime_commit']==BETELGEUSE_PIN and (candidate_id!='qwen4-iq4xs' or settings['lazy']!='on' or not settings['cache_mib'] or settings['io']!='auto'):raise ContractError('Betelgeuse requires explicit Qwen4 IQ4_XS lazy-cache trial')
        if manifest['runtime_commit']==TANDEM_PIN and (candidate_id not in ('qwen4-iq4xs','qwen4-iq3xxs') or settings['io']!='auto'):raise ContractError('tandem Windows trial supports reviewed Qwen4 artifacts and default IO only')
        if settings['io']!='auto' and (manifest['runtime_commit']!=CURRENT_PIN or not settings['cache_mib']):raise ContractError('explicit disk IO comparison requires reviewed current runtime and enabled expert cache')
    validate_recipe(manifest,context,settings,candidate_id)
    runtime=verify_artifacts(root,manifest['runtime_files']);swap=verify_artifacts(root,manifest['swap_files']);weights=verify_artifacts(root,manifest['model_files'],gguf=True)
    server_name='bel-server.exe' if manifest['runtime_commit']==BETELGEUSE_PIN else 'llama-server.exe'
    servers=[p for p in runtime if p.name.lower()==server_name];swaps=[p for p in swap if p.name.lower()=='llama-swap.exe']
    if len(servers)!=1 or len(swaps)!=1:raise ContractError('one server and one lifecycle manager required')
    for exe,files in ((servers[0],runtime),(swaps[0],swap)):
        covered={p.resolve() for p in files}
        if any(p.resolve() not in covered for p in exe.parent.iterdir() if p.is_file() and p.suffix.lower() in ('.exe','.dll')):raise ContractError('unlisted executable or DLL in runtime directory')
    for p in (servers[0],swaps[0],weights[0],state/'auth.yaml',state/'native.key'):safe_arg(p)
    # Fixed private ports. No arbitrary shell/URL/extra flags.
    kv=settings['kv'] if settings else 'q8_0'
    argv=[safe_arg(servers[0]),'--model',safe_arg(weights[0]),'--alias',alias,'--host','127.0.0.1','--port','8101','--ctx-size',str(context),'--parallel','1','--slots','--n-gpu-layers','99','--cache-type-k',kv,'--cache-type-v',kv,'--cache-ram','0','--no-context-shift','--jinja','--no-mmproj','--no-webui','--no-agent','--api-key-file',safe_arg(state/'native.key')]
    if candidate_id in ('qwen4-iq4xs','qwen4-iq3xxs'):
        if len(weights)!=2:raise ContractError('Qwen4 requires both explicit GGUF shards')
        argv+=['--ple',safe_arg(weights[1])]
    if settings and candidate_id is None:
        argv[argv.index('--n-gpu-layers')+1]=str(settings['gpu_layers'])
        argv+=['--threads',str(settings['threads']),'--batch-size',str(settings['batch']),'--ubatch-size',str(settings['ubatch']),'--flash-attn',settings['flash'],'--fit','off']
    if settings and candidate_id is not None:
        # Conservative all-experts-on-host baseline; actual cold peak must be measured.
        # Not a promise that 35B fits; fail closed on global memory admission.
        if manifest['runtime_commit']==BETELGEUSE_PIN:
            # Upstream legacy GPU KV profile: fixed layer placement, no draft, no host KV.
            # Cache size remains a measured trial input. 32K is experimental.
            argv+=['--load-mode','none','--lazy-mode','on','--no-warmup','--fit','off','--n-cpu-moe','25','--override-tensor',r'blk\.25\.ffn_(up|down)_exps\.weight=CPU,per_layer_token_embd\.weight=CPU','--flash-attn','on']
        else:argv+=['--cpu-moe']
        argv+=['--moe-cache-mib',str(settings['cache_mib']),'--moe-cache-cpu-share',str(settings['cpu_share'])]
    private='sk-alie-private-'+secrets.token_urlsafe(32)
    auth={'keys':[{'name':'alie-private','key':'sha256:'+hashlib.sha256(private.encode()).hexdigest(),'grants':['inference','upstream','operator',{'model':alias}]}]}
    cfg={'healthCheckTimeout':180,'logLevel':'warn','logToStdout':'none','captureBuffer':0,'metricsMaxInMemory':64,'maxRequestBodyMB':5,'globalConcurrencyLimit':1,'security':{'cors':{'allowedOrigins':['http://127.0.0.1:8090']}},'sendLoadingState':False,'auth':[{'use':'authFile','settings':{'path':safe_arg(state/'auth.yaml')}}], 'models':{alias:{'cmd':subprocess.list2cmdline(argv),'proxy':'http://127.0.0.1:8101','checkEndpoint':'/health','ttl':0}},'groups':{'exclusive':{'swap':True,'exclusive':True,'members':[alias]}}}
    # Native current implementation controls its existing SSD path via this env
    # variable, not a fabricated CLI flag. Only one experimental axis changes.
    if settings and candidate_id is not None and settings['io']!='auto':
        cfg['models'][alias]['env']=['LLAMA_MOE_CACHE_DIRECT_IO='+('1' if settings['io']=='direct' else '0')]
    state.mkdir(parents=True,exist_ok=False)
    atomic_write(state/'native.key',(private+'\n').encode());atomic_write(state/'auth.yaml',yaml.safe_dump(auth,sort_keys=False).encode());atomic_write(state/'swap.yaml',yaml.safe_dump(cfg,sort_keys=False).encode())
    record={'schema':1,'mode':'LAB_ONLY','manifest':manifest,'root':str(root.resolve()),'alias':alias,'candidate':candidate_id,'settings':settings,'context':context,'swap_exe':str(swaps[0]),'argv':argv,'config_hash':digest(cfg)}
    # Do not persist client key; operator saves it. Private key file ACL must be restricted.
    atomic_write(state/'trial.json',canonical(record))
    return {'record':record}


def run_windows(root,manifest,state,profile_data,gpu_uuid,client_key,context,settings=None,candidate_id=None,*,calibration_exercise=None,calibration_timeout=900,stop_requested=None,calibration_evidence=None,on_ready=None,client_compat=None,enable_web_rag=False):
    """One-shot trial. Never start a pre-existing editable YAML or arbitrary executable.
    CLI requires explicit confirmation of isolation and upstream provenance review.
    """
    if client_compat not in (None,'zcode',True):raise ContractError('unsupported client compat')
    if platform.system()!='Windows':raise ContractError('physical lab requires native Windows')
    p=Profile.parse(profile_data)
    from .hardware_profiles import light_manifest
    if light_manifest(manifest) and any(p.peak(phase)[key]<=0 for phase in ("cold","warm","decode") for key in ("ram","vram","commit")):
        raise ContractError("light worker requires positive reviewed ceilings")
    # Generate under the host mutex, before any upstream launch.
    job=WindowsJob();sampler=None
    try:
        for c in psutil.net_connections(kind='tcp'):
            if c.status==psutil.CONN_LISTEN and c.laddr.port in (8090,8091,8101):raise ContractError('lab port already in use')
        rendered=render_trial(root,manifest,state,context,settings,candidate_id)
        r=rendered['record']
        if p.alias!=r['alias'] or p.context!=context or p.record['config_hash']!=execution_hash(manifest,context,settings,candidate_id):raise ContractError('profile/trial identity mismatch')
        if p.record['model_hash']!=digest({'source':manifest['model_source'],'revision':manifest['model_revision'],'quantization':manifest['quantization'],'files':manifest['model_files']}) or p.record['runtime_hash']!=digest({'runtime_commit':manifest['runtime_commit'],'swap_commit':manifest['swap_commit'],'runtime_files':manifest['runtime_files'],'swap_files':manifest['swap_files']}):raise ContractError('profile artifact identity mismatch')
        job.expected={8091:r['swap_exe'],8101:r['argv'][0]}
        private=(state/'native.key').read_text().strip()
        ledger=Ledger(state/'lab.sqlite');ledger.recover(quiescent=True);ledger.stage(p.id);ledger.finish_activation(smoke_pass=True,quiescent=True)
        from .hardware_profiles import light_manifest
        sampler=GlobalSampler(state,gpu_uuid,light=True) if light_manifest(manifest) else GlobalSampler(state,gpu_uuid)
        s=sampler()
        from .governor import RESERVE
        if s.get('temperature_c') is not None:
            from .profiles import number
            if number(s['temperature_c'],0,150)>=90:raise ContractError('lab GPU thermal limit')
        if s['host_hash']!=p.host_hash:raise ContractError('physical host/profile fingerprint mismatch')
        cold=p.peak('cold')
        if any(type(s[k]) is not int or s[k]<RESERVE[k]+cold[k] for k in ('ram','vram','commit')) or not 0<=time.monotonic()-s['t']<=2:raise ContractError('cold lab preflight rejected')
        if calibration_evidence is not None:calibration_evidence('baseline',s)
        job.start([r['swap_exe'],'-config',str((state/'swap.yaml').resolve()),'-listen','127.0.0.1:8091'],Path(r['swap_exe']).parent,gpu_uuid=gpu_uuid)
        end=time.monotonic()+20
        while not job.only_manager():
            if time.monotonic()>end:raise ContractError('owned swap listener not ready')
            time.sleep(.2)
            if calibration_evidence is not None:
                startup_sample=sampler()
                if startup_sample.get('temperature_c') is None or startup_sample['temperature_c']>=90:raise ContractError('calibration startup thermal telemetry unavailable or unsafe')
                calibration_evidence('sample',startup_sample)
        def trace_sink(row):
            if calibration_evidence is not None:calibration_evidence('sample',row)
            path=state/'global-trace.jsonl'
            if path.exists() and path.stat().st_size>32*1024**2:raise ContractError('lab telemetry storage limit')
            with path.open('ab') as f:f.write(canonical(row)+b'\n')
        async def serve():
            runtime=SwapRuntime(8091,8101,private,job.owns_listener)
            service=LabService(p,ledger,runtime,Watchdog(sampler,trace_sink,host_hash=p.host_hash),job.stop,prove_resident=job.manager_and_runtime,resource_gate=default_gate(),**({'prove_empty':job.only_manager} if light_manifest(manifest) else {}))
            monitor=asyncio.create_task(service.monitor_idle())
            try:
                if calibration_exercise is not None:
                    async with asyncio.timeout(calibration_timeout):
                        return await calibration_exercise(service)
                config=uvicorn.Config(create_app(service,client_key,client_compat=(True if client_compat in ('zcode',True) else None),enable_web_rag=bool(enable_web_rag)),host='127.0.0.1',port=8090,access_log=False,log_level='warning',ws='none',limit_concurrency=12,timeout_keep_alive=5,timeout_graceful_shutdown=15)
                server=uvicorn.Server(config)
                async def check_stop():
                    notified=False
                    while not server.should_exit:
                        try:
                            if server.started and not notified and on_ready is not None:
                                on_ready();notified=True
                            requested=stop_requested()
                        except Exception:
                            server.should_exit=True;service.trip();return
                        if requested:server.should_exit=True;return
                        await asyncio.sleep(.25)
                stopper=asyncio.create_task(check_stop()) if stop_requested is not None else None
                try:
                    await server.serve()
                    if on_ready is not None and (not server.started or service.faulted):raise ContractError('gateway startup or lifecycle health not confirmed')
                finally:
                    if stopper is not None:
                        stopper.cancel();await asyncio.gather(stopper,return_exceptions=True)
            finally:
                monitor.cancel();await asyncio.gather(monitor,return_exceptions=True)
                for t in list(service.tasks):t.cancel()
                if service.tasks:await asyncio.gather(*list(service.tasks),return_exceptions=True)
                await service.await_abort()
                await runtime.close()
        if calibration_exercise is None:print('LAB ONLY: http://127.0.0.1:8090/v1 ; no ZCode or LAN exposure until qualified.',flush=True)
        return asyncio.run(serve())
    finally:
        try:
            if not job.stop():
                if calibration_exercise is not None or stop_requested is not None:raise ContractError('managed containment exit not confirmed')
                print('WARNING: containment exit not confirmed; reconcile before next trial.')
        finally:
            try:
                if sampler is not None:sampler.close()
            finally:job.close()


def execution_hash(manifest,context,settings,candidate_id):
    return digest({'schema':1,'manifest':manifest,'context':context,'settings':settings,'candidate':candidate_id,'recipe':'pinned-lab-v3-m6' })


def trial_profile(manifest,context,settings,candidate_id,host_hash,peaks,output=1024):
    """Bind a lab-only profile to a deterministic recipe, not random credentials."""
    from .hardware_profiles import validate_recipe
    validate_recipe(manifest,context,settings,candidate_id)
    from .common import require_sha
    require_sha(host_hash)
    r={'schema':1,'alias':'local-worker' if candidate_id is None else 'local-architect','model_hash':digest({'source':manifest['model_source'],'revision':manifest['model_revision'],'quantization':manifest['quantization'],'files':manifest['model_files']}),'runtime_hash':digest({'runtime_commit':manifest['runtime_commit'],'swap_commit':manifest['swap_commit'],'runtime_files':manifest['runtime_files'],'swap_files':manifest['swap_files']}),'host_hash':host_hash,'config_hash':execution_hash(manifest,context,settings,candidate_id),'context':context,'output':output,'peaks':peaks}
    return Profile.parse(r).record
