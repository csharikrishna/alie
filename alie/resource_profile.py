"""On-demand diagnostic process-tree sampling; never grants resource admission."""
import os, platform, shutil, time, statistics, math
from pathlib import Path
import psutil
from .common import ContractError
from .profiles import integer, number
from .hardware import snapshot, windows_commit
from .windows_performance import system_commit


def _process_row(proc):
    with proc.oneshot():
        identity=proc.create_time(); mem=proc.memory_info(); cpu=proc.cpu_times()
        try:full=proc.memory_full_info()
        except (psutil.Error,NotImplementedError):full=None
        try:io=proc.io_counters()
        except (psutil.Error,NotImplementedError,AttributeError):io=None
        return {'pid':proc.pid,'created':identity,'name':proc.name(),'rss_bytes':mem.rss,
                'private_bytes':getattr(mem,'private',getattr(full,'private',None)),'uss_bytes':getattr(full,'uss',None),
                'pss_bytes':getattr(full,'pss',None),'cpu_seconds':cpu.user+cpu.system,
                'read_bytes':getattr(io,'read_bytes',None),'write_bytes':getattr(io,'write_bytes',None)}


def sample_tree(pid, created=None, *, path=Path('.'), gpu=False, process_gpu=False):
    integer(pid,1,2**32-1)
    started=time.monotonic()
    try:
        root=psutil.Process(pid)
        stamp=root.create_time()
        if created is not None and stamp!=created:raise ContractError('profile root identity changed')
        children=root.children(recursive=True)
        if len(children)>255:raise ContractError('process tree exceeds diagnostic limit')
        if len({p.pid for p in [root,*children]})!=len(children)+1:raise ContractError('ambiguous process tree')
        rows=[];errors=[]
        for p in [root,*children]:
            try:
                row=_process_row(p)
                if not p.is_running() or p.status()==psutil.STATUS_ZOMBIE or p.create_time()!=row['created']:raise psutil.NoSuchProcess(p.pid)
                rows.append(row)
            except (psutil.Error,OSError):errors.append(p.pid)
        if root.create_time()!=stamp or not root.is_running() or not any(r['pid']==pid for r in rows):raise ContractError('profile root exited')
    except psutil.Error as e:raise ContractError('profile root unavailable') from e
    vm=psutil.virtual_memory();swap=psutil.swap_memory()
    commit=windows_commit() if not gpu else None
    system=system_commit()
    host=snapshot(Path(path)) if gpu else None
    counters=[]
    if process_gpu:
        from .wddm import tree_counters
        counters=tree_counters(rows[:16])
    def total(field):
        return sum(r[field] for r in rows) if not errors and all(r[field] is not None for r in rows) else None
    if not root.is_running() or root.status()==psutil.STATUS_ZOMBIE or root.create_time()!=stamp:raise ContractError('profile root exited during sample')
    return {'schema':1,'pid':pid,'created':stamp,'monotonic_s':started,'unix_s':time.time(),
            'sample_duration_s':time.monotonic()-started,'processes':rows,'unobserved_pids':errors,
            'tree_pss_bytes':total('pss_bytes'),'tree_uss_bytes':total('uss_bytes'),
            'tree_private_bytes':total('private_bytes'),'tree_rss_sum_bytes':total('rss_bytes'),
            'rss_sum_overlaps_shared_pages':True,'system_ram_total_bytes':vm.total,
            'system_ram_available_bytes':vm.available,'system_commit_available_bytes':system['commit_available_bytes'],
            'system_commit_charge_bytes':system['committed_bytes'],'system_commit_limit_bytes':system['commit_limit_bytes'],
            'system_commit_peak_since_boot_bytes':system['commit_peak_since_boot_bytes'],'system_commit_state':system['state'],
            'controller_commit_headroom_bytes':host['commit_available'] if host else commit,
            'system_swap_total_bytes':swap.total,'swap_used_bytes':swap.used,'disk_free_bytes':shutil.disk_usage(path).free,
            'global_gpus':host['gpus'] if host else None,'gpu_errors':host['probe_errors'] if host else [],
            'process_gpu_requested':process_gpu,'process_gpu_counters':counters,'process_gpu_truncated':process_gpu and len(rows)>16,
            'model_weight_gpu_bytes':None,'kv_gpu_bytes':None,'compute_buffer_gpu_bytes':None,
            'process_wddm_budget_bytes':None,'runtime_start_authorized':False,'production_approved':False}


def _stats(values, expected):
    """Missing observations are not zeros; first/last refer to actual boundaries."""
    valid=[v for v in values if v is not None]
    if not valid:return None
    ordered=sorted(valid)
    def quantile(p):return ordered[max(0,math.ceil(len(ordered)*p)-1)]
    return {'samples':len(valid),'missing_samples':expected-len(valid),
            'initial':values[0],'last':values[-1],'min':min(valid),
            'mean':statistics.fmean(valid),'peak_observed':max(valid),'p50':statistics.median(valid),
            'p95':quantile(.95) if len(valid)>=20 else None,'p99':quantile(.99) if len(valid)>=100 else None,
            'end_minus_start':values[-1]-values[0] if values[0] is not None and values[-1] is not None else None}


def summary(rows):
    fields=('tree_pss_bytes','tree_uss_bytes','tree_private_bytes','tree_rss_sum_bytes','system_ram_available_bytes','system_commit_available_bytes','system_commit_charge_bytes','system_commit_limit_bytes','controller_commit_headroom_bytes','swap_used_bytes','sample_duration_s','disk_free_bytes')
    out={key:_stats([r.get(key) for r in rows],len(rows)) for key in fields}
    cpu=[];io={'read_bytes':[],'write_bytes':[]};gaps=[]
    for a,b in zip(rows,rows[1:]):
        before={(p['pid'],p['created']):p for p in a['processes']}
        after={(p['pid'],p['created']):p for p in b['processes']}
        interval=b['monotonic_s']-a['monotonic_s']
        if not math.isfinite(interval) or interval<=0:raise ContractError('invalid resource sample chronology')
        gaps.append(interval)
        complete=before.keys()==after.keys() and not a['unobserved_pids'] and not b['unobserved_pids']
        for field,values in [('cpu_seconds',cpu),*io.items()]:
            if complete and all(before[k].get(field) is not None and after[k].get(field) is not None and after[k][field]>=before[k][field] for k in before):
                delta=sum(after[k][field]-before[k][field] for k in before)
                values.append(delta/interval*100 if field=='cpu_seconds' else delta/interval)
            else:values.append(None)
    out['cpu_percent_one_core_equivalent']=_stats(cpu,len(cpu))
    if out['cpu_percent_one_core_equivalent'] is not None:out['cpu_percent_one_core_equivalent']['intervals']=out['cpu_percent_one_core_equivalent']['samples']
    out['io_bytes_per_second']={k:_stats(v,len(v)) for k,v in io.items()}
    out['max_sample_gap_s']=max(gaps) if gaps else None
    out['tree_complete_samples']=sum(not r['unobserved_pids'] for r in rows)
    # Build sparse series in one pass, then summarize. No cross-adapter or cross-process sums.
    gpu={};processes={};pgpu={}
    for i,r in enumerate(rows):
        for g in r.get('global_gpus') or []:
            key=g['uuid'];gpu.setdefault(key,{})[i]=g
        for p in r['processes']:
            key=(p['pid'],p['created']);processes.setdefault(key,{})[i]=p
        for report in r.get('process_gpu_counters',[]):
            if report['state']!='measured_counter':continue
            for counter in report['rows']:
                key=(report['pid'],report['process_created'],counter['adapter_luid'],counter['physical_adapter'])
                pgpu.setdefault(key,{})[i]=counter
    def series(items,field,transform=None):
        values=[transform(v) if transform else v.get(field) for v in items.values()]
        if 0 not in items:values.insert(0,None)
        if len(rows)-1 not in items:values.append(None)
        return _stats(values,len(rows))
    out['global_gpu_by_uuid']=[{'uuid':key,'name':next(iter(items.values()))['name'],
        'dedicated_used_bytes':series(items,'',lambda g:g['vram_total']-g['vram_free']),
        'dedicated_free_bytes':series(items,'vram_free'),'temperature_c':series(items,'temperature_c')} for key,items in sorted(gpu.items())]
    out['process_by_identity']=[{'pid':key[0],'created':key[1],'name':next(iter(items.values()))['name'],
        **{f:series(items,f) for f in ('rss_bytes','uss_bytes','pss_bytes','private_bytes')}} for key,items in sorted(processes.items())]
    out['process_gpu_by_adapter']=[{'pid':key[0],'created':key[1],'adapter_luid':key[2],'physical_adapter':key[3],
        **{f:series(items,f) for f in ('dedicated_usage_bytes','shared_usage_bytes','committed_bytes')}} for key,items in sorted(pgpu.items())]
    return out

def collect(pid, *, path=Path('.'), count=1, interval=1.0, gpu=False, process_gpu=False, label='diagnostic', created=None, allow_partial=False, on_sample=None):
    integer(count,1,600);number(interval,1,60)
    if type(gpu) is not bool or type(process_gpu) is not bool or (process_gpu and count!=1 and (interval<6 or count>60)):raise ContractError('repeated process GPU sampling requires interval >= 6 seconds and <= 60 samples')
    if not isinstance(label,str) or not 1<=len(label)<=64 or not label.replace('-','').replace('_','').isalnum():raise ContractError('invalid workload label')
    if created is not None:number(created,1,1e12)
    if type(allow_partial) is not bool:raise ContractError('invalid partial collection option')
    rows=[];total_process_rows=0;total_gpu_rows=0;failure=None
    for i in range(count):
        try:row=sample_tree(pid,created,path=path,gpu=gpu,process_gpu=process_gpu)
        except (ContractError,psutil.Error,OSError) as exc:
            if not allow_partial or not rows:
                if isinstance(exc,ContractError):raise
                raise ContractError("resource sample unavailable") from exc
            failure=type(exc).__name__;break
        total_process_rows+=len(row['processes'])
        total_gpu_rows+=sum(len(r['rows']) for r in row.get('process_gpu_counters',[]))
        if total_process_rows>12000 or total_gpu_rows>12000:
            if allow_partial and rows:failure='report_row_limit';break
            raise ContractError('resource report row limit exceeded')
        created=row['created'];rows.append(row)
        if on_sample is not None:on_sample(len(rows),row)
        if i+1<count:time.sleep(max(0,interval-row['sample_duration_s']))
    return {'schema':1,'label':label,'platform':platform.system(),'sample_count':len(rows),'requested_interval_s':interval,
            'requested_count':count,'collection_complete':failure is None and len(rows)==count,'failure_type':failure,
            'samples':rows,'summary':summary(rows),'sampled_peaks_are_not_allocation_maxima':True,'tree_membership_is_snapshot_not_job_inventory':True,'measurements_are_not_atomic':True,'gpu_counter_totals_may_overlap':True,
            'runtime_start_authorized':False,'production_approved':False}


def disk_inventory(path, *, max_entries=100000):
    """Bounded local tree scan; no deletion, no symlink traversal or content reads."""
    from .common import reject_link
    import stat
    root=Path(path).absolute();integer(max_entries,1,100000)
    for part in (root,*root.parents):reject_link(part)
    if not root.is_dir():raise ContractError('disk inventory requires existing directory')
    categories={};seen=set();entries=0;skipped=0;pending=[root]
    while pending:
        directory=pending.pop()
        with os.scandir(directory) as scan:
            for e in scan:
                entries+=1
                if entries>max_entries:raise ContractError('disk inventory entry limit exceeded')
                p=Path(e.path);st=e.stat(follow_symlinks=False)
                if e.is_symlink() or getattr(st,'st_file_attributes',0)&0x400:skipped+=1;continue
                if stat.S_ISDIR(st.st_mode):pending.append(p);continue
                if not stat.S_ISREG(st.st_mode):skipped+=1;continue
                if st.st_nlink>1:
                    key=(st.st_dev,st.st_ino)
                    if not st.st_ino or key in seen:skipped+=1;continue
                    seen.add(key)
                rel=p.relative_to(root);first=rel.parts[0];suffix=p.suffix.lower()
                if '.model-downloads' in rel.parts:kind='partial_downloads'
                elif first in ('backups','backup'):kind='backups'
                elif suffix=='.gguf':kind='model_weights'
                elif first in ('venv','.venv'):kind='python_environment'
                elif first in ('builds','source'):kind='native_build_and_source'
                elif first=='artifacts' and suffix in ('.exe','.dll','.so'):kind='native_binaries'
                elif suffix in ('.sqlite','.db','.sqlite3') or p.name.endswith(('-wal','-shm')):kind='database_and_sidecars'
                elif suffix=='.log':kind='logs'
                elif suffix=='.zip':kind='archives'
                else:kind='other'
                row=categories.setdefault(kind,{'files':0,'logical_bytes':0,'allocated_bytes':0});row['files']+=1;row['logical_bytes']+=st.st_size
                blocks=getattr(st,'st_blocks',None)
                row['allocated_bytes']=row['allocated_bytes']+blocks*512 if row['allocated_bytes'] is not None and blocks is not None else None
    return {'schema':1,'categories':categories,'entries':entries,'skipped_alias_or_special_entries':skipped,
            'total_logical_bytes':sum(x['logical_bytes'] for x in categories.values()),
            'total_allocated_bytes':sum(x['allocated_bytes'] for x in categories.values()) if all(x['allocated_bytes'] is not None for x in categories.values()) else None,
            'allocated_bytes_source':'st_blocks_times_512_if_supported; not exclusive physical disk space', 'disk_free_bytes':shutil.disk_usage(root).free,
            'classification':'logical_file_sizes_not_allocated_disk_blocks','hardlink_category_policy':'first_seen_only; directory order is not authoritative','filesystem_snapshot_atomic':False,'runtime_start_authorized':False}


def profile_runtime(work, **options):
    """Pin the managed controller identity, not an arbitrary name or stale PID."""
    from .lifecycle import read_state,live
    work=Path(work).absolute();state=read_state(work)
    if not state or state['state'] not in ('starting','running') or not live(state):
        raise ContractError('no live managed runtime to profile')
    result=collect(state['pid'],created=state['created'],path=work,allow_partial=True,**options)
    after=read_state(work)
    result['managed_run_id']=state['run_id']
    result['managed_controller_state_at_start']=state['state']
    result['same_run_still_live']=bool(after and after['run_id']==state['run_id'] and after['pid']==state['pid'] and after['created']==state['created'] and after['state'] in ('starting','running') and live(after))
    result['active_model_identity']=None # controller identity is not model residency evidence
    return result


def write_report(path,report):
    """Publish new local evidence without overwriting a competing writer."""
    from .common import canonical,reject_link
    import tempfile
    path=Path(path).absolute()
    for p in (path,*path.parents):reject_link(p)
    if path.exists():raise ContractError('resource output already exists')
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,tmp=tempfile.mkstemp(prefix='.alie-profile-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as stream:
            stream.write(canonical(report));stream.flush();os.fsync(stream.fileno())
        os.link(tmp,path) # fail closed on filesystems without atomic no-overwrite link
    finally:os.unlink(tmp)
