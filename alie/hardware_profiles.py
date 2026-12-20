"""Explicit experimental hardware/model contracts; no automatic qualification."""
from .common import ContractError, digest
from .profiles import integer

MIB=1024**2
LIGHT_MODEL='qwen-coder-1.5b'
LIGHT_CONTEXTS=(1024,2048,4096,8192,16384,32768)
LEGACY_CONTEXTS=(8192,16384,32768)
CONTEXTS=tuple(dict.fromkeys(LIGHT_CONTEXTS+LEGACY_CONTEXTS))
LIGHT_RECORD={'source':'https://huggingface.co/Qwen/Qwen2.5-Coder-1.5B-Instruct-GGUF',
              'revision':'2ab9f8f42af02fc212effaef7c4850c885e965f4','quantization':'Q4_K_M',
              'files':[{'path':'qwen2.5-coder-1.5b-instruct-q4_k_m.gguf','bytes':1117320768,
                        'sha256':'cc324af070c2ecbfd324a30884d2f951a7ff756aba85cb811a6ec436933bb046'}]}

def light_manifest(m):
    return (m.get('model_source'),m.get('model_revision'),m.get('quantization'),m.get('model_files'))==(LIGHT_RECORD['source'],LIGHT_RECORD['revision'],LIGHT_RECORD['quantization'],LIGHT_RECORD['files'])

LIGHT_HASH=digest({'source':LIGHT_RECORD['source'],'revision':LIGHT_RECORD['revision'],'quantization':LIGHT_RECORD['quantization'],'files':LIGHT_RECORD['files']})

def light_hash():
    return LIGHT_HASH

def compatible_gpu(g, light=False):
    total=integer(g['vram_total'],1)
    if light:
        # First experimental CUDA build targets Turing SM75. Other architectures
        # need separately reviewed builds; memory alone does not prove compatibility.
        return g.get('compute_capability')=='7.5' and total>=3584*MIB
    return 'RTX 3060' in g['name'] and total>=11*1024*MIB and g.get('compute_capability') in (None,'8.6')

def select_gpu(s,light=False):
    if s['os']!='Windows' or s['probe_errors'] or integer(s['ram_total'],1)<14*1024*MIB:
        raise ContractError('native Windows telemetry and 16GB-class RAM required')
    inventory=s['gpus']
    if not isinstance(inventory,list) or not 1<=len(inventory)<=64:raise ContractError('GPU inventory unavailable')
    seen=set()
    for g in inventory:
        uid=g.get('uuid') if isinstance(g,dict) else None
        if not isinstance(uid,str) or not uid.strip() or uid.casefold() in seen:raise ContractError('ambiguous GPU identity')
        seen.add(uid.casefold())
    eligible=[g for g in inventory if compatible_gpu(g,light)]
    if len(eligible)!=1:raise ContractError('exactly one compatible GPU required; ambiguous or unsupported hardware')
    return eligible[0]

def light_settings(cpus):
    return {'schema':1,'gpu_layers':16,'threads':min(integer(cpus,1,1024),4),
            'batch':128,'ubatch':64,'kv':'f16','flash':'auto'}

def validate_recipe(manifest,context,settings,candidate=None):
    light=light_manifest(manifest)
    if light:
        if candidate is not None or context not in LIGHT_CONTEXTS or settings is None:
            raise ContractError('light worker requires explicit settings and supported context')
        from .worker_tuning import validate_worker_settings
        settings=validate_worker_settings(settings)
        if settings['gpu_layers']>28 or settings['batch']>512 or settings['flash'] not in ('auto','on') or settings['kv'] not in ('f16','q8_0'):
            raise ContractError('unsupported experimental low-VRAM tuning setting')
    elif context not in LEGACY_CONTEXTS:
        raise ContractError('short contexts require the pinned lightweight worker')
    return light


def capability_report(snapshot):
    """Read-only candidate detection; never infer support from VRAM size alone."""
    modes=[]
    for light,name in ((True,'UltraLight'),(False,'OriginalWorker')):
        try:
            gpu=select_gpu(snapshot,light)
            modes.append({'mode':name,'status':'experimental_candidate' if light else 'legacy_candidate','gpu_uuid':gpu['uuid'],'worker_model':LIGHT_MODEL if light else 'worker','context_tiers':list(LIGHT_CONTEXTS if light else LEGACY_CONTEXTS),'cuda_arch':75 if light else 86})
        except (ContractError,KeyError,TypeError,AttributeError) as e:
            modes.append({'mode':name,'status':'unavailable','reason':str(e)[:200]})
    modes.append({'mode':'CPUOnly','status':'not_implemented','reason':'Native CPU build exists; CPU-only inference requires a separate reviewed admission and runtime contract.'})
    return {'schema':1,'modes':modes,'hardware_classification':classify_hardware(snapshot),'other_gpu_classes':'independent CUDA build and profile review required','production_approved':False,'runtime_start_authorized':False}


CPU_CONTEXTS=(1024,2048,4096,8192)

HARDWARE_TIERS=(
    {'name':'Extended','label':'24+ GB VRAM (Extended)','vram_gb_class':24,'min_vram_bytes':23552*MIB,'contexts':(8192,16384,32768)},
    {'name':'Advanced','label':'16 GB VRAM (Advanced)','vram_gb_class':16,'min_vram_bytes':15360*MIB,'contexts':(8192,16384,32768)},
    {'name':'Performance','label':'12 GB VRAM (Performance)','vram_gb_class':12,'min_vram_bytes':11264*MIB,'contexts':(8192,16384,32768)},
    {'name':'Balanced','label':'8 GB VRAM (Balanced)','vram_gb_class':8,'min_vram_bytes':7680*MIB,'contexts':(2048,4096,8192,16384)},
    {'name':'Lightweight','label':'6 GB VRAM (Lightweight/Balanced)','vram_gb_class':6,'min_vram_bytes':5632*MIB,'contexts':(1024,2048,4096,8192)},
    {'name':'UltraLight','label':'4 GB VRAM (UltraLight)','vram_gb_class':4,'min_vram_bytes':3584*MIB,'contexts':(1024,2048,4096,8192,16384,32768)},
)


def classify_vram_tier(vram_total_bytes):
    """Classify a GPU's total VRAM into a capability tier without hardcoding a machine."""
    total=integer(vram_total_bytes,0)
    for tier in HARDWARE_TIERS:
        if total>=tier['min_vram_bytes']:
            return dict(tier)
    return None


def classify_hardware(snapshot):
    """Generalize hardware classification across CPU-only and 4..24+ GB VRAM tiers."""
    from .hardware import driver_compatibility
    ram_total=snapshot.get('ram_total')
    ram_avail=snapshot.get('ram_available')
    commit_avail=snapshot.get('commit_available')
    os_name=snapshot.get('os')
    probe_errors=list(snapshot.get('probe_errors') or [])
    gpus_out=[]
    for g in (snapshot.get('gpus') or []):
        vram_total=g.get('vram_total')
        tier=classify_vram_tier(vram_total) if isinstance(vram_total,int) and vram_total>=0 else None
        drv=driver_compatibility(g.get('driver'))
        gpus_out.append({
            'uuid':g.get('uuid'),
            'name':g.get('name'),
            'compute_capability':g.get('compute_capability'),
            'vram_total_bytes':vram_total,
            'vram_free_bytes':g.get('vram_free'),
            'shared_gpu_memory':{'state':'estimated' if (os_name=='Windows' and isinstance(ram_total,int)) else 'unsupported',
                                 'limit_bytes':(ram_total//2) if (os_name=='Windows' and isinstance(ram_total,int)) else None},
            'temperature_c':g.get('temperature_c'),
            'driver_compatibility':drv,
            'tier':tier['name'] if tier else 'BelowMinimumVRAM',
            'tier_label':tier['label'] if tier else 'Below 4 GB VRAM',
            'gtx1650_compatible':compatible_gpu(g,light=True) if isinstance(vram_total,int) and vram_total>0 else False,
            'rtx3060_compatible':compatible_gpu(g,light=False) if isinstance(vram_total,int) and vram_total>0 else False,
        })
    cpu_eligible=isinstance(ram_total,int) and ram_total>=8*1024*MIB and os_name=='Windows'
    eligible_gpu_tiers=[g for g in gpus_out if g['tier']!='BelowMinimumVRAM']
    if eligible_gpu_tiers and not probe_errors:
        order={t['name']:i for i,t in enumerate(HARDWARE_TIERS)}
        best=min(eligible_gpu_tiers,key=lambda g:order.get(g['tier'],999))
        primary_tier=best['tier']
        backend='cuda'
    elif cpu_eligible:
        primary_tier='CPUOnly'
        backend='cpu'
    else:
        primary_tier='Unsupported'
        backend='none'
    return {
        'schema':1,
        'os':os_name,
        'primary_tier':primary_tier,
        'backend':backend,
        'cpu':{
            'architecture':snapshot.get('cpu_arch'),
            'processor':snapshot.get('cpu'),
            'physical_cores':snapshot.get('physical_cpus'),
            'logical_threads':snapshot.get('logical_cpus'),
            'instructions':snapshot.get('cpu_instructions'),
        },
        'memory':{
            'ram_total_bytes':ram_total,
            'ram_available_bytes':ram_avail,
            'commit_available_bytes':commit_avail,
            'system_commit':snapshot.get('system_commit'),
        },
        'storage':{
            'disk_total_bytes':snapshot.get('disk_total'),
            'disk_free_bytes':snapshot.get('disk_free'),
        },
        'gpus':gpus_out,
        'gpu_probe_errors':probe_errors,
        'cpu_only_eligible':cpu_eligible,
        'production_approved':False,
        'runtime_start_authorized':False,
    }


def optimal_cpu_threads(snapshot):
    """Deterministic CPU thread count bounded by physical cores, leaving OS headroom."""
    phys=snapshot.get('physical_cpus')
    logical=snapshot.get('logical_cpus')
    if isinstance(phys,int) and phys>=1:
        cores=phys
    elif isinstance(logical,int) and logical>=1:
        cores=max(1,logical//2)
    else:
        raise ContractError('CPU core count unavailable')
    return max(1,min(cores-1 if cores>2 else cores,32))


def cpu_worker_profile(snapshot, *, context=2048, peak_ram=1536*MIB, peak_commit=1536*MIB):
    """Build a genuine CPU-only runtime profile without fabricating GPU telemetry."""
    if snapshot.get('os')!='Windows':
        raise ContractError('target Windows telemetry unavailable')
    if context not in CPU_CONTEXTS:
        raise ContractError('unsupported CPU worker context tier')
    ram_avail=integer(snapshot.get('ram_available'),0)
    commit_avail=integer(snapshot.get('commit_available'),0)
    integer(peak_ram,1); integer(peak_commit,1)
    reserve=2048*MIB
    if ram_avail<peak_ram+reserve:
        raise ContractError('insufficient RAM headroom for CPU worker')
    if commit_avail<peak_commit+reserve:
        raise ContractError('insufficient commit headroom for CPU worker')
    threads=optimal_cpu_threads(snapshot)
    return {
        'schema':1,
        'mode':'CPUOnly',
        'backend':'cpu',
        'runtime_selection':'native_cpu_llama_server',
        'threads':threads,
        'gpu_layers':0,
        'context':context,
        'context_limits':list(CPU_CONTEXTS),
        'peaks':{'ram':peak_ram,'vram':0,'commit':peak_commit,'wddm':0},
        'gpu_telemetry':None,
        'monitoring':{'resources':['ram','commit'],'gpu_monitoring':False},
        'lifecycle':{'exclusive_single_generation':True,'unload_verified':True},
        'cleanup':{'verify_zero_resident_processes':True,'verify_temp_staged_files_removed':True},
        'production_approved':False,
        'runtime_start_authorized':False,
    }


def reviewed_model_catalog():
    """Return the reviewed built-in model registry with pinned hashes and capabilities."""
    from .configure import WORKER_SOURCE,WORKER_REVISION,WORKER_HASH,WORKER_BYTES
    from .architect import CATALOG
    records=[
        {
            'name':LIGHT_MODEL,
            'source':LIGHT_RECORD['source'],
            'revision':LIGHT_RECORD['revision'],
            'quantization':LIGHT_RECORD['quantization'],
            'architecture':'qwen2',
            'license':'Apache-2.0',
            'files':list(LIGHT_RECORD['files']),
            'total_bytes':sum(f['bytes'] for f in LIGHT_RECORD['files']),
            'max_context':32768,
            'tasks':['coding','general'],
            'min_ram_bytes':2048*MIB,
            'min_vram_bytes':1536*MIB,
        },
        {
            'name':'worker',
            'source':WORKER_SOURCE,
            'revision':WORKER_REVISION,
            'quantization':'Q6_K',
            'architecture':'qwen2',
            'license':'Apache-2.0',
            'files':[{'path':'Ornith-1.5-9B-Q6_K.gguf','bytes':WORKER_BYTES,'sha256':WORKER_HASH}],
            'total_bytes':WORKER_BYTES,
            'max_context':32768,
            'tasks':['coding','general'],
            'min_ram_bytes':12288*MIB,
            'min_vram_bytes':11264*MIB,
        },
    ]
    for name,item in sorted(CATALOG.items()):
        records.append({
            'name':name,
            'source':item['source'],
            'revision':item['revision'],
            'quantization':item['quantization'],
            'architecture':'qwen2',
            'license':item['license'],
            'files':list(item['files']),
            'total_bytes':sum(f['bytes'] for f in item['files']),
            'max_context':32768,
            'tasks':['architect','coding','general'],
            'min_ram_bytes':24576*MIB,
            'min_vram_bytes':23552*MIB,
        })
    return records


def select_model(
    snapshot,
    *,
    task='coding',
    context=2048,
    registry=None,
    installed_root=None,
    gguf_metadata=None,
    evidence=None,
    allowed_licenses=None,
    require_evidence=False,
    download_approved=False,
    substantial_download_bytes=100*MIB,
):
    """Deterministically select a reviewed model based on hardware, memory, GGUF metadata, task/context, evidence, and license."""
    from pathlib import Path
    from .artifacts import verify_artifacts
    from .model_memory import estimate as estimate_gguf

    integer(context,1)
    catalog=reviewed_model_catalog() if registry is None else list(registry)
    hw=classify_hardware(snapshot)
    backend=hw['backend']
    ram_avail=snapshot.get('ram_available') or 0
    commit_avail=snapshot.get('commit_available') or 0
    vram_free=max((g.get('vram_free') or 0 for g in (snapshot.get('gpus') or [])),default=0) if backend=='cuda' else 0
    ram_reserve=2048*MIB
    vram_reserve=1024*MIB

    candidates=[]
    rejected=[]
    for rec in catalog:
        name=rec['name']
        reasons=[]
        if not rec.get('license'):
            reasons.append('missing license')
        elif allowed_licenses is not None and not any(lic in rec['license'] for lic in allowed_licenses):
            reasons.append('license not allowed')
        if task and task not in (rec.get('tasks') or []):
            reasons.append('task mismatch')
        if context>rec.get('max_context',0):
            reasons.append('context exceeds model max_context')
        if not rec.get('revision') or not rec.get('files'):
            reasons.append('missing pinned revision or files')
        for f in rec.get('files') or []:
            if not isinstance(f.get('sha256'),str) or len(f['sha256'])!=64:
                reasons.append('missing sha256 pin')
                break

        kv_est_bytes=0
        if gguf_metadata and name in gguf_metadata:
            try:
                est=estimate_gguf(gguf_metadata[name],context)
                kv_est_bytes=est['kv_payload_estimated_bytes']
                if est['architecture']!=rec.get('architecture'):
                    reasons.append('gguf architecture mismatch')
            except ContractError as e:
                reasons.append(f'gguf metadata invalid: {e}')

        needed_ram=rec.get('min_ram_bytes',rec['total_bytes'])+kv_est_bytes
        if ram_avail<needed_ram+ram_reserve or commit_avail<needed_ram+ram_reserve:
            reasons.append('insufficient RAM or commit headroom')
        if backend=='cuda':
            needed_vram=rec.get('min_vram_bytes',rec['total_bytes'])+kv_est_bytes
            if vram_free<needed_vram+vram_reserve:
                reasons.append('insufficient VRAM headroom')
        elif backend!='cpu':
            reasons.append('unsupported hardware backend')

        has_evidence=bool(evidence and evidence.get(name,{}).get('gate_pass') is True)
        if require_evidence and not has_evidence:
            reasons.append('missing passing measured evidence')

        verified_installed=False
        if installed_root is not None and not reasons:
            try:
                verify_artifacts(Path(installed_root),rec['files'],gguf=True)
                verified_installed=True
            except ContractError:
                verified_installed=False

        if reasons:
            rejected.append({'name':name,'reasons':reasons})
            continue
        candidates.append({
            'record':rec,
            'verified_installed':verified_installed,
            'has_measured_evidence':has_evidence,
            'download_bytes':0 if verified_installed else rec['total_bytes'],
        })

    if not candidates:
        return {
            'schema':1,
            'status':'no_compatible_model',
            'selected':None,
            'requires_approval':False,
            'download_approved':download_approved,
            'rejected':rejected,
            'production_approved':False,
            'runtime_start_authorized':False,
        }

    candidates.sort(key=lambda c:(
        not c['verified_installed'],
        not c['has_measured_evidence'],
        c['download_bytes'],
        c['record']['total_bytes'],
        c['record']['name'],
    ))
    chosen=candidates[0]
    rec=chosen['record']
    dl_bytes=chosen['download_bytes']
    needs_approval=dl_bytes>=substantial_download_bytes and not download_approved
    return {
        'schema':1,
        'status':'download_approval_required' if needs_approval else 'selected',
        'selected':{
            'name':rec['name'],
            'source':rec['source'],
            'revision':rec['revision'],
            'quantization':rec['quantization'],
            'architecture':rec.get('architecture'),
            'license':rec['license'],
            'files':rec['files'],
            'verified_installed':chosen['verified_installed'],
            'has_measured_evidence':chosen['has_measured_evidence'],
        },
        'backend':backend,
        'context':context,
        'download_bytes':dl_bytes,
        'requires_approval':needs_approval,
        'download_approved':download_approved,
        'rejected':rejected,
        'production_approved':False,
        'runtime_start_authorized':False,
    }
