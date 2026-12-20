"""Optional Windows process GPU counters for diagnostics, never headroom admission.
The counter provider has known OS/driver limitations; no WDDM budget is inferred.
"""
import os
import re
import subprocess
import time
from pathlib import Path
import psutil
from .common import ContractError, strict_json
from .profiles import integer, number

_PATTERN=re.compile(r'pid_(\d+)_luid_(0x[0-9a-f]+_0x[0-9a-f]+)_phys_(\d+)',re.I)


def parse_rows(raw,pid):
    integer(pid,1,2**32-1)
    rows=strict_json(raw)
    if rows is None:rows=[]
    if isinstance(rows,dict):rows=[rows]
    if not isinstance(rows,list) or len(rows)>128:raise ContractError('invalid GPU counter inventory')
    result=[];seen=set()
    for r in rows:
        if not isinstance(r,dict) or set(r)!= {'Name','DedicatedUsage','SharedUsage','TotalCommitted'}:raise ContractError('invalid GPU counter row')
        m=_PATTERN.fullmatch(r['Name']) if isinstance(r['Name'],str) else None
        if not m or int(m[1])!=pid:raise ContractError('GPU counter process mismatch')
        key=(m[2].lower(),int(m[3]))
        if key in seen:raise ContractError('duplicate GPU process counter')
        seen.add(key)
        def val(k):
            v=r[k]
            if isinstance(v,str) and re.fullmatch(r'[0-9]{1,19}',v):v=int(v)
            return integer(v)
        result.append({'adapter_luid':key[0],'physical_adapter':key[1],'dedicated_usage_bytes':val('DedicatedUsage'),'shared_usage_bytes':val('SharedUsage'),'committed_bytes':val('TotalCommitted')})
    return sorted(result,key=lambda x:(x['adapter_luid'],x['physical_adapter']))


def process_counters(pid,*,runner=subprocess.run):
    integer(pid,1,2**32-1)
    report={'schema':1,'pid':pid,'state':'unsupported' if os.name!='nt' else 'unavailable','rows':[],
            'source':'Windows GPU Process Memory counters','wddm_budget_bytes':None,'runtime_start_authorized':False}
    if os.name!='nt':return report
    try:
        p=psutil.Process(pid);started=p.create_time();number(started,1,1e12)
        system=os.environ.get('SystemRoot')
        if not system or not Path(system).is_absolute():raise ContractError('Windows system path unavailable')
        exe=Path(system)/'System32'/'WindowsPowerShell'/'v1.0'/'powershell.exe'
        script=("$ErrorActionPreference='Stop'; "
                "@((Get-CimInstance -ClassName Win32_PerfFormattedData_GPUPerformanceCounters_GPUProcessMemory "
                f"-Filter \"Name LIKE 'pid_{pid}_%'\") | Select-Object Name,DedicatedUsage,SharedUsage,TotalCommitted) | ConvertTo-Json -Compress")
        # System PowerShell path; no shell invocation, user command or remote host.
        proc=runner([str(exe),'-NoProfile','-NonInteractive','-Command',script],capture_output=True,timeout=5,check=True)
        if len(proc.stdout)>128*1024:raise ContractError('GPU counter output limit')
        if psutil.Process(pid).create_time()!=started or not p.is_running():raise ContractError('GPU counter process identity changed')
        rows=parse_rows(proc.stdout,pid) if proc.stdout.strip() else []
        report.update(state='measured_counter' if rows else 'unavailable',rows=rows,process_created=started,measured_unix=time.time())
    except (OSError,ValueError,TypeError,psutil.Error,subprocess.SubprocessError) as e:
        report['error_type']=type(e).__name__
    return report


def tree_counters(processes, *, runner=subprocess.run):
    """One bounded CIM query for up to sixteen already observed identities.

    Counter rows are not WDDM budgets. No empty or failed query is treated as
    zero usage. Recheck every process identity around the shared query.
    """
    if not isinstance(processes,list) or not 1<=len(processes)<=16:
        raise ContractError('invalid GPU counter process inventory')
    reports={};identities={}
    for item in processes:
        pid=integer(item['pid'],1,2**32-1);created=number(item['created'],1,1e12)
        if pid in reports:raise ContractError('duplicate GPU counter process')
        reports[pid]={'schema':1,'pid':pid,'process_created':created,'state':'unsupported' if os.name!='nt' else 'unavailable','rows':[],
                      'source':'Windows GPU Process Memory counters','wddm_budget_bytes':None,'runtime_start_authorized':False}
    if os.name!='nt':return list(reports.values())
    def alive(p,created):
        try:return p.is_running() and p.status()!=psutil.STATUS_ZOMBIE and p.create_time()==created
        except psutil.Error:return False
    for pid,r in reports.items():
        try:
            p=psutil.Process(pid)
            if alive(p,r['process_created']):identities[pid]=p
        except psutil.Error:pass
    if not identities:return list(reports.values())
    try:
        system=os.environ.get('SystemRoot')
        if not system or not Path(system).is_absolute():raise ContractError('Windows system path unavailable')
        exe=Path(system)/'System32'/'WindowsPowerShell'/'v1.0'/'powershell.exe'
        where=' OR '.join(f"Name LIKE 'pid_{pid}_%'" for pid in identities)
        script=("$ErrorActionPreference='Stop'; @((Get-CimInstance -ClassName Win32_PerfFormattedData_GPUPerformanceCounters_GPUProcessMemory "
                f'-Filter "{where}") | Select-Object Name,DedicatedUsage,SharedUsage,TotalCommitted) | ConvertTo-Json -Compress')
        result=runner([str(exe),'-NoProfile','-NonInteractive','-Command',script],capture_output=True,timeout=5,check=True)
        if len(result.stdout)>512*1024:raise ContractError('GPU counter output limit')
        raw=strict_json(result.stdout) if result.stdout.strip() else []
        if raw is None:raw=[]
        if isinstance(raw,dict):raw=[raw]
        if not isinstance(raw,list) or len(raw)>2048:raise ContractError('invalid GPU counter inventory')
        by_pid={pid:[] for pid in identities}
        for row in raw:
            m=_PATTERN.fullmatch(row.get('Name','')) if isinstance(row,dict) and isinstance(row.get('Name'),str) else None
            if not m or int(m[1]) not in by_pid:raise ContractError('unexpected GPU counter process')
            by_pid[int(m[1])].append(row)
        from .common import canonical
        parsed={pid:parse_rows(canonical(rows),pid) for pid,rows in by_pid.items()}
        for pid,p in identities.items():
            if alive(p,reports[pid]['process_created']) and parsed[pid]:
                reports[pid].update(state='measured_counter',rows=parsed[pid],measured_unix=time.time())
    except (OSError,ValueError,TypeError,psutil.Error,subprocess.SubprocessError) as e:
        for r in reports.values():r['error_type']=type(e).__name__
    return list(reports.values())
