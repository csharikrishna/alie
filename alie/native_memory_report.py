"""Offline import of pinned llama.cpp fit_memory_breakdown JSONL events.

The event also appears in no-allocation fit runs: this is *reported buffer
accounting*, not proof of residency, process VRAM, or admission headroom.
"""
from pathlib import Path
import hashlib
import os
import re
from .common import ContractError, strict_json, reject_link
from .profiles import integer, exact

MAX_LOG=32*1024**2
MAX_LINE=512*1024


def parse_event(event):
    exact(event,('type','data'))
    if event['type']!='fit_memory_breakdown':raise ContractError('unexpected native event')
    data=event['data'];exact(data,('unit','rows'))
    if data['unit']!='MiB' or not isinstance(data['rows'],list) or not 1<=len(data['rows'])<=256:raise ContractError('invalid native allocation inventory')
    seen=set();rows=[]
    for row in data['rows']:
        if not isinstance(row,dict) or row.get('kind') not in ('device','host','buffer_type'):raise ContractError('invalid native allocation row')
        kind=row['kind'];fields=('kind','name','self','model','context','compute')
        if kind=='device':fields+=('description','total','free','unaccounted')
        exact(row,fields)
        name=row['name']
        if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_. ()+:/-]{1,128}',name) or (kind,name) in seen:raise ContractError('invalid or duplicate native buffer name')
        seen.add((kind,name))
        for k in ('self','model','context','compute'):integer(row[k],0,2**40)
        # Upstream independently truncates all four nonnegative values to MiB.
        if not 0<=row['self']-sum(row[k] for k in ('model','context','compute'))<=2:raise ContractError('inconsistent native allocation totals')
        safe={k:row[k] for k in ('kind','name','self','model','context','compute')}
        if kind=='device':
            total=integer(row['total'],0,2**40);free=integer(row['free'],0,total);u=integer(row['unaccounted'],-2**40,2**40)
            if abs(total-free-row['self']-u)>2:raise ContractError('inconsistent native device accounting')
            # Description is not needed; do not reproduce arbitrary log text.
            if not isinstance(row['description'],str) or len(row['description'])>512:raise ContractError('invalid native description')
            safe.update(total=total,free=free,unaccounted=u)
        rows.append(safe)
    return rows


def import_report(path):
    path=Path(path).absolute()
    for p in (path,*path.parents):reject_link(p)
    if not path.is_file() or path.stat().st_nlink!=1 or path.stat().st_size>MAX_LOG:raise ContractError('native log must be a bounded unaliased file')
    initial=path.stat()
    def identity(st):return (st.st_dev,st.st_ino,st.st_size,st.st_mtime_ns,st.st_nlink)
    events=[];hashing=hashlib.sha256();size=0
    with path.open('rb') as f:
        while True:
            line=f.readline(MAX_LINE+1)
            if not line:break
            size+=len(line)
            if size>MAX_LOG or len(line)>MAX_LINE:raise ContractError('native log exceeds bound')
            hashing.update(line)
            if not line.strip():continue
            # JSONL only: other messages are not copied to the report.
            data=strict_json(line)
            if not isinstance(data,dict):raise ContractError('invalid native JSONL row')
            if data.get('type')=='fit_memory_breakdown':
                if len(events)>=128:raise ContractError('native event limit')
                events.append(parse_event(data))
        if identity(initial)!=identity(os.fstat(f.fileno())) or identity(initial)!=identity(path.stat()) or size!=initial.st_size:raise ContractError('native log changed during inspection')
    if not events:raise ContractError('no native allocation event found')
    return {'schema':1,'source_sha256':hashing.hexdigest(),'source_bytes':size,'event_count':len(events),'events':events,'unit':'MiB',
            'classification':'backend_reported_buffers_rounded_down; may be no-allocation estimate','context_includes_more_than_kv':True,
            'device_rows_not_assumed_to_be_gpu':True,'unaccounted_is_not_driver_overhead':True,'runtime_start_authorized':False,'production_approved':False}


def native_memory_accounting(path: Path, *, pid: int | None = None, gpu_snapshot: dict | None = None, process_gpu: bool = False, native_report: dict | None = None):
    """Unified native Windows memory accounting with explicit measured/estimated/unsupported tags.

    Distinguishes global dedicated GPU, per-process dedicated GPU, shared GPU usage,
    process working set, private committed memory, system commit, available physical RAM,
    and driver-reported memory budgets. Never infers WDDM budgets from global VRAM.
    """
    import platform
    import psutil
    from .hardware import snapshot as hw_snapshot
    from .windows_performance import system_commit

    is_win=platform.system()=='Windows'
    target_pid=os.getpid() if pid is None else integer(pid,1,2**32-1)
    vm=psutil.virtual_memory()
    sys_commit=system_commit()

    proc_rss=None
    proc_private=None
    proc_state='unavailable'
    try:
        proc=psutil.Process(target_pid)
        mi=proc.memory_info()
        proc_rss=int(mi.rss)
        priv=getattr(mi,'private',None)
        if priv is None:
            try:
                priv=getattr(proc.memory_full_info(),'private',None)
            except (psutil.Error,NotImplementedError):
                priv=None
        proc_private=int(priv) if priv is not None else None
        proc_state='measured'
    except psutil.Error:
        proc_state='unavailable'

    snap=gpu_snapshot if gpu_snapshot is not None else hw_snapshot(Path(path))
    gpus=snap.get('gpus') or []
    gpu_errors=snap.get('probe_errors') or []

    global_dedicated=[]
    for g in gpus:
        total=g.get('vram_total')
        free=g.get('vram_free')
        used=(total-free) if (isinstance(total,int) and isinstance(free,int)) else None
        global_dedicated.append({
            'uuid':g.get('uuid'),
            'name':g.get('name'),
            'total_bytes':{'value':total,'state':'measured' if total is not None else 'unavailable','source':'nvidia-smi'},
            'used_bytes':{'value':used,'state':'measured' if used is not None else 'unavailable','source':'nvidia-smi'},
            'free_bytes':{'value':free,'state':'measured' if free is not None else 'unavailable','source':'nvidia-smi'},
        })

    per_proc_dedicated=[]
    per_proc_shared=[]
    per_proc_gpu_state='unsupported' if not is_win else 'unavailable'
    if process_gpu and is_win:
        from .wddm import process_counters
        pc=process_counters(target_pid)
        if pc.get('state')=='measured_counter':
            per_proc_gpu_state='measured'
            for row in pc.get('rows',[]):
                per_proc_dedicated.append({
                    'pid':target_pid,
                    'adapter_luid':row['adapter_luid'],
                    'physical_adapter':row['physical_adapter'],
                    'dedicated_usage_bytes':{'value':row['dedicated_usage_bytes'],'state':'measured','source':'Win32_PerfFormattedData_GPUPerformanceCounters_GPUProcessMemory'},
                    'committed_bytes':{'value':row['committed_bytes'],'state':'measured','source':'Win32_PerfFormattedData_GPUPerformanceCounters_GPUProcessMemory'},
                })
                per_proc_shared.append({
                    'pid':target_pid,
                    'adapter_luid':row['adapter_luid'],
                    'physical_adapter':row['physical_adapter'],
                    'shared_usage_bytes':{'value':row['shared_usage_bytes'],'state':'measured','source':'Win32_PerfFormattedData_GPUPerformanceCounters_GPUProcessMemory'},
                })
        else:
            per_proc_gpu_state=pc.get('state','unavailable')

    wddm_shared_limit={'value':vm.total//2,'state':'estimated','source':'wddm_half_ram_rule'} if is_win else {'value':None,'state':'unsupported','source':'wddm_half_ram_rule'}

    if native_report is not None:
        driver_backend_fit={'value':native_report,'state':'estimated','source':'llama.cpp fit_memory_breakdown'}
    else:
        driver_backend_fit={'value':None,'state':'unavailable','source':'llama.cpp fit_memory_breakdown'}

    return {
        'schema':1,
        'os':platform.system(),
        'pid':target_pid,
        'global_dedicated_gpu':{
            'state':'measured' if (global_dedicated and not gpu_errors) else ('unavailable' if gpu_errors or not global_dedicated else 'measured'),
            'adapters':global_dedicated,
            'probe_errors':list(gpu_errors),
        },
        'per_process_dedicated_gpu':{
            'state':per_proc_gpu_state,
            'adapters':per_proc_dedicated,
        },
        'shared_gpu':{
            'per_process_state':per_proc_gpu_state,
            'per_process_adapters':per_proc_shared,
            'global_shared_limit_bytes':wddm_shared_limit,
        },
        'process_working_set_bytes':{'value':proc_rss,'state':proc_state,'source':'psutil.Process.memory_info.rss'},
        'process_private_committed_bytes':{'value':proc_private,'state':'measured' if proc_private is not None else ('unavailable' if proc_state=='unavailable' else 'unsupported'),'source':'psutil.Process.memory_info.private'},
        'system_commit':sys_commit,
        'available_physical_ram':{
            'total_bytes':{'value':int(vm.total),'state':'measured','source':'psutil.virtual_memory'},
            'available_bytes':{'value':int(vm.available),'state':'measured','source':'psutil.virtual_memory'},
        },
        'driver_reported_budgets':{
            'wddm_process_budget_bytes':{'value':None,'state':'unsupported','source':'DXGI IDXGIAdapter3::QueryVideoMemoryInfo not queried'},
            'backend_fit_breakdown':driver_backend_fit,
        },
        'runtime_start_authorized':False,
        'production_approved':False,
    }
