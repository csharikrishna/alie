from __future__ import annotations
import platform, subprocess, shutil, time, ctypes, csv
from pathlib import Path
import psutil
from .common import ContractError
from .profiles import integer, number
MIB=1024**2

def windows_commit():
    if platform.system()!='Windows': return None
    from ctypes import wintypes
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_=[('dwLength',wintypes.DWORD),('dwMemoryLoad',wintypes.DWORD)]+[(k,ctypes.c_ulonglong) for k in ('ullTotalPhys','ullAvailPhys','ullTotalPageFile','ullAvailPageFile','ullTotalVirtual','ullAvailVirtual','ullAvailExtendedVirtual')]
    s=MEMORYSTATUSEX(); s.dwLength=ctypes.sizeof(s)
    if not ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(s)): return None
    return int(s.ullAvailPageFile)


_WIN_CPU_FEATURES={
    'sse2':10,
    'sse3':13,
    'avx':39,
    'avx2':40,
    'avx512f':41,
}


def cpu_capabilities():
    """Detect CPU architecture, core/thread counts, and instruction support."""
    arch=platform.machine() or 'unknown'
    phys=psutil.cpu_count(logical=False)
    logical=psutil.cpu_count(logical=True)
    is_win=platform.system()=='Windows'
    is_x86=arch.lower() in ('amd64','x86_64','x86','i386','i686')
    instructions={}
    if is_win and is_x86:
        try:
            fn=ctypes.windll.kernel32.IsProcessorFeaturePresent
            for feat,code in _WIN_CPU_FEATURES.items():
                instructions[feat]={'value':bool(fn(code)),'state':'measured','source':'IsProcessorFeaturePresent'}
        except (OSError,AttributeError):
            for feat in _WIN_CPU_FEATURES:
                instructions[feat]={'value':None,'state':'unavailable','source':'IsProcessorFeaturePresent'}
    else:
        for feat in _WIN_CPU_FEATURES:
            instructions[feat]={'value':None,'state':'unsupported','source':'IsProcessorFeaturePresent'}
    return {
        'architecture':arch,
        'processor':platform.processor(),
        'physical_cores':{'value':phys,'state':'measured' if phys is not None else 'unavailable','source':'psutil'},
        'logical_threads':{'value':logical,'state':'measured' if logical is not None else 'unavailable','source':'psutil'},
        'instructions':instructions,
    }


def parse_driver_version(driver_str):
    """Parse NVIDIA driver version string into (major, minor) tuple or None."""
    if not isinstance(driver_str,str):
        return None
    import re
    m=re.fullmatch(r'\s*([0-9]{1,4})(?:\.([0-9]{1,4}))?(?:\.[0-9]{1,4})*\s*',driver_str)
    if not m:
        return None
    return (int(m.group(1)),int(m.group(2)) if m.group(2) is not None else 0)


def driver_compatibility(driver_str, *, min_major=525):
    """Evaluate NVIDIA driver compatibility without hardcoding a specific machine."""
    parsed=parse_driver_version(driver_str)
    if parsed is None:
        return {'driver_version':driver_str,'major':None,'minor':None,'compatible':None,'state':'unavailable','reason':'unrecognized driver version format'}
    major,minor=parsed
    ok=major>=min_major
    return {
        'driver_version':driver_str.strip(),
        'major':major,
        'minor':minor,
        'compatible':ok,
        'state':'measured',
        'reason':'compatible' if ok else f'driver major {major} below minimum {min_major}',
    }


def storage_info(path: Path):
    """Return disk capacity and free bytes for the target path."""
    du=shutil.disk_usage(path)
    return {
        'total_bytes':{'value':du.total,'state':'measured','source':'shutil.disk_usage'},
        'used_bytes':{'value':du.used,'state':'measured','source':'shutil.disk_usage'},
        'free_bytes':{'value':du.free,'state':'measured','source':'shutil.disk_usage'},
    }


def snapshot(path: Path):
    started=time.monotonic()
    vm=psutil.virtual_memory()
    du=shutil.disk_usage(path)
    from .windows_performance import system_commit
    sys_commit=system_commit()
    cpu_caps=cpu_capabilities()
    result={'schema':1,'os':platform.system(),'release':platform.release(),'cpu':platform.processor(),
            'cpu_arch':cpu_caps['architecture'],
            'physical_cpus':cpu_caps['physical_cores']['value'],
            'logical_cpus':psutil.cpu_count(),'ram_total':vm.total,
            'ram_available':vm.available,'commit_available':windows_commit(),
            'system_commit':sys_commit,
            'disk_total':du.total,'disk_free':du.free,
            'cpu_instructions':cpu_caps['instructions'],
            'gpus':[], 'probe_errors':[]}
    try:
        fields='uuid,name,driver_version,memory.total,memory.free,temperature.gpu,compute_cap'
        try:
            out=subprocess.run(['nvidia-smi',f'--query-gpu={fields}','--format=csv,noheader,nounits'],check=True,capture_output=True,text=True,timeout=5).stdout
        except subprocess.CalledProcessError:
            # Older driver query schemas may lack compute_cap. Preserve legacy
            # diagnostics; the experimental profile still rejects unknown SM.
            out=subprocess.run(['nvidia-smi',f'--query-gpu={fields.rsplit(",",1)[0]}','--format=csv,noheader,nounits'],check=True,capture_output=True,text=True,timeout=5).stdout
        result['gpus']=parse_gpu_inventory(out)
    except (OSError,subprocess.SubprocessError,ValueError,csv.Error): result['probe_errors'].append('nvidia-smi unavailable or invalid')
    result['backend']='cuda' if (result['gpus'] and not result['probe_errors']) else 'cpu'
    result['wddm_process_budget']=None # deliberately not inferred from global VRAM
    result['measured_monotonic']=started; result['measured_unix']=time.time()
    return result

def parse_gpu_inventory(raw):
    """Reject partial, duplicate or physically impossible NVIDIA inventory."""
    if not isinstance(raw,str) or len(raw)>128*1024:raise ContractError('invalid GPU inventory')
    rows=[];seen=set()
    for row in csv.reader(raw.splitlines(),skipinitialspace=True):
        if len(row) not in (6,7):raise ContractError('invalid GPU inventory row')
        uuid,name,driver,total,free,temp=row[:6]
        if not all(isinstance(v,str) and v.strip() for v in (uuid,name,driver)) or uuid.casefold() in seen:
            raise ContractError('missing or duplicate GPU identity')
        import re
        total=integer(int(total),1);free=integer(int(free),0,total)
        temperature=integer(round(float(temp)),0,150) if re.fullmatch(r'[0-9]+(?:\.[0-9]+)?',temp) else None
        if len(rows)>=64:raise ContractError('GPU inventory limit')
        seen.add(uuid.casefold());gpu={'uuid':uuid,'name':name,'driver':driver,'vram_total':total*MIB,'vram_free':free*MIB,'temperature_c':temperature}
        if len(row)==7:
            import re
            gpu['compute_capability']=row[6] if re.fullmatch(r'[0-9]{1,2}\.[0-9]',row[6]) else None
        rows.append(gpu)
    if not rows:raise ContractError('empty GPU inventory')
    return rows


def preflight(s, gpu_uuid, peak_ram, peak_vram, peak_commit, now=None, *, light=False):
    now=time.monotonic() if now is None else now
    try:
        age=number(now)-number(s['measured_monotonic'])
        if not 0<=age<=2:raise ContractError('stale resource snapshot')
        if s['os']!='Windows' or s['probe_errors']:raise ContractError('target Windows telemetry unavailable')
        matches=[g for g in s['gpus'] if g['uuid']==gpu_uuid]
        if len(matches)!=1:raise ContractError('target GPU identity missing or ambiguous')
        g=matches[0];total=integer(g['vram_total'],1)
        from .hardware_profiles import compatible_gpu
        if not compatible_gpu(g,light):raise ContractError('target GPU capability mismatch')
        integer(g['vram_free'],0,total)
        if 'ram_total' in s:integer(s['ram_available'],0,integer(s['ram_total'],1))
        temp=g.get('temperature_c')
        if light and temp is None:raise ContractError('light GPU thermal telemetry unavailable')
        if temp is not None and number(temp,0,150)>=85:raise ContractError('lab GPU thermal limit')
        for value in (peak_ram,peak_vram,peak_commit):integer(value)
        for label,free,needed,reserve in [('RAM',s['ram_available'],peak_ram,2048*MIB),('VRAM',g['vram_free'],peak_vram,1024*MIB),('commit',s['commit_available'],peak_commit,2048*MIB)]:
            if type(free) is not int or free<needed+reserve:raise ContractError(f'insufficient or unknown {label} headroom')
    except (KeyError,TypeError,AttributeError) as e:raise ContractError('malformed resource snapshot') from e
    return {'global_headroom_pass':True,'production_admitted':False,'reason':'WDDM and continuous monitoring not qualified'}


def cpu_preflight(s, peak_ram, peak_commit, now=None):
    """Genuine CPU-only admission preflight. Never fabricates GPU telemetry."""
    now=time.monotonic() if now is None else now
    try:
        age=number(now)-number(s['measured_monotonic'])
        if not 0<=age<=2:raise ContractError('stale resource snapshot')
        if s['os']!='Windows':raise ContractError('target Windows telemetry unavailable')
        if 'ram_total' in s:integer(s['ram_available'],0,integer(s['ram_total'],1))
        for value in (peak_ram,peak_commit):integer(value)
        for label,free,needed,reserve in [('RAM',s['ram_available'],peak_ram,2048*MIB),('commit',s['commit_available'],peak_commit,2048*MIB)]:
            if type(free) is not int or free<needed+reserve:raise ContractError(f'insufficient or unknown {label} headroom')
    except (KeyError,TypeError,AttributeError) as e:raise ContractError('malformed resource snapshot') from e
    return {'global_headroom_pass':True,'backend':'cpu','gpu_telemetry':'not_applicable_cpu_only','production_admitted':False,'reason':'CPU-only runtime requires separate reviewed qualification'}


def telemetry(path: Path):
    """Read-only host inventory. Explicitly report unsupported/unavailable metrics.

    This is diagnostic data, not an admission snapshot. The existing strict
    governor contract is unchanged.
    """
    s=snapshot(path)
    def metric(value,source,unsupported=False,state=None):
        resolved_state=state if state is not None else ('measured' if value is not None else ('unsupported' if unsupported else 'unavailable'))
        return {'value':value,'state':resolved_state,'source':source}
    vm=psutil.virtual_memory()
    proc_mem=psutil.Process().memory_info()
    cpu_caps=cpu_capabilities()
    sys_commit=s.get('system_commit') or {}
    is_win=s['os']=='Windows'
    wddm_shared_est=vm.total//2 if is_win else None
    gpus_with_driver=[
        {**g,'driver_compatibility':driver_compatibility(g.get('driver'))}
        for g in s['gpus']
    ]
    return {'schema':1,'os':s['os'],'release':s['release'],'architecture':platform.machine(),
            'cpu':s['cpu'],'cpu_capabilities':cpu_caps,
            'logical_cpus':metric(s['logical_cpus'],'psutil'),
            'physical_cpus':metric(psutil.cpu_count(logical=False),'psutil'),
            'ram_total_bytes':metric(vm.total,'psutil'),'ram_available_bytes':metric(vm.available,'psutil'),
            'commit_available_bytes':metric(s['commit_available'],'GlobalMemoryStatusEx',not is_win),
            'system_commit':sys_commit,
            'disk_total_bytes':metric(s.get('disk_total'),'shutil.disk_usage'),
            'disk_free_bytes':metric(s['disk_free'],'shutil.disk_usage'),
            'gpus':gpus_with_driver,'gpu_probe_errors':s['probe_errors'],
            'backend':s.get('backend','cpu'),
            'controller_working_set_bytes':metric(proc_mem.rss,'psutil controller only'),
            'controller_private_bytes':metric(getattr(proc_mem,'private',None),'psutil controller only'),
            'estimated_wddm_shared_gpu_limit_bytes':metric(wddm_shared_est,'wddm_half_ram_rule',not is_win,state='estimated' if is_win else 'unsupported'),
            'inference_wddm_budget_bytes':metric(None,'not measured by controller',not is_win),
            'inference_shared_gpu_bytes':metric(None,'not measured by controller',not is_win),
            'measured_unix':s['measured_unix'],'runtime_start_authorized':False,'production_approved':False}
