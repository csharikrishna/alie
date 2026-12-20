"""One-command installation orchestration. Never starts inference or approves a profile.
Source bytes are user-supplied reviewed snapshots, not authenticated Git objects.
"""
from __future__ import annotations
import argparse, contextlib, os, platform, shutil, stat, subprocess, sys, tempfile, time, zipfile
from pathlib import Path
from .common import ContractError, atomic_write, canonical, digest, read_json, require_sha, safe_relative, sha256_file, reject_link
from .source_bundle import MAX_ARCHIVE, MAX_FILE, MAX_ENTRIES, portable_name, verify_snapshot, restore_bundle
from .native_build import build_native, RUNTIMES
from .model_fetch import fetch_model, model_record
from .artifacts import verify_artifacts
from .hardware import snapshot
from .lab_monitor import fingerprint
from .lab_deploy import trial_profile, render_trial
from .profiles import Profile

CORE = ('llama.cpp-pinned', 'llama-swap-pinned')
GIB = 1024**3

def report_write(path, data):
    atomic_write(path, canonical(data))

@contextlib.contextmanager
def setup_lock(root):
    root=Path(root).absolute()
    for p in (root,*root.parents,root/'setup.lock',root/'bootstrap.pending',root/'install.json'):reject_link(p)
    root.mkdir(parents=True, exist_ok=True)
    fd=os.open(root/'setup.lock',os.O_CREAT|os.O_RDWR|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_BINARY',0),0o600)
    with os.fdopen(fd,'r+b') as f:
        info=os.fstat(f.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_nlink!=1:raise ContractError('setup lock must be an unaliased regular file')
        # The Windows lock may extend beyond EOF; no write is needed to claim it.
        f.seek(0)
        if os.name == 'nt':
            import msvcrt
            try: msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as e: raise ContractError('another setup or launch is active') from e
        else:
            import fcntl
            try: fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as e: raise ContractError('another setup or launch is active') from e
        try: yield
        finally:
            if os.name == 'nt':
                f.seek(0); msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
            else: fcntl.flock(f, fcntl.LOCK_UN)

def unpack_core(archive, dest, lock, catalog):
    """Exact compact copy of the reviewed restored core. No overwrite."""
    archive, dest = Path(archive).absolute(), Path(dest).absolute()
    for path in (archive,dest):
        for part in (path,*path.parents):reject_link(part)
    if lock.get('schema') != 1 or lock.get('snapshots') != list(CORE): raise ContractError('invalid core pack lock')
    if not archive.is_file() or archive.stat().st_size != lock['bytes'] or archive.stat().st_size > MAX_ARCHIVE or sha256_file(archive) != require_sha(lock['sha256']):
        raise ContractError('core source archive mismatch')
    if dest.exists(): raise ContractError('source destination already exists')
    dest.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='.core-', dir=dest.parent) as tmp:
        stage = Path(tmp)/'source'; stage.mkdir()
        with zipfile.ZipFile(archive) as z:
            seen=set(); total=0
            if len(z.infolist()) > MAX_ENTRIES: raise ContractError('too many source entries')
            for item in z.infolist():
                name=portable_name(item.filename); top,sep,_=name.partition('/')
                if not sep or top not in CORE or name.casefold() in seen or item.is_dir(): raise ContractError('unexpected or duplicate core source entry')
                seen.add(name.casefold()); mode=(item.external_attr>>16)&0xffff
                if stat.S_IFMT(mode) not in (0,stat.S_IFREG) or item.file_size > MAX_FILE: raise ContractError('unsafe core source entry')
                total+=item.file_size
                if total>sum(catalog['snapshots'][n]['bytes'] for n in CORE): raise ContractError('core source size limit')
                dst=safe_relative(stage,name); dst.parent.mkdir(parents=True,exist_ok=True)
                with z.open(item) as src,dst.open('xb') as out: shutil.copyfileobj(src,out,1024**2)
                if dst.stat().st_size!=item.file_size: raise ContractError('core entry size mismatch')
        for n in CORE: verify_snapshot(stage/n,catalog['snapshots'][n])
        if dest.exists(): raise ContractError('source destination appeared')
        os.rename(stage,dest)

def restore_core(repo, work, archive=None, supplement=None):
    catalog=read_json(safe_relative(repo,'config/upstream-restored.json')); dest=work/'source'
    reject_link(dest)
    if dest.exists():
        for n in CORE: verify_snapshot(dest/n,catalog['snapshots'][n])
    elif archive is not None and supplement is not None:
        restore_bundle(archive,supplement,dest,read_json(repo/'config/upstream-snapshots.json'),catalog,list(CORE))
    elif archive is None and supplement is None:
        unpack_core(repo/'upstream-core.zip',dest,read_json(repo/'config/core-pack.json'),catalog)
    else: raise ContractError('provide both original archives, or neither')
    return dest,catalog

def checked_build_receipt(work, name, backend, catalog, *, cuda_arch=86):
    """Resume only a completed exact candidate with intact source and output bytes."""
    r=read_json(safe_relative(work,'build-receipt.json')); record=catalog['snapshots'][name]
    if (r.get('status')!='built_unqualified' or r.get('build_completed') is not True or r.get('candidate')!=name or r.get('backend')!=backend or r.get('platform')!='Windows' or r.get('machine')!=platform.machine() or r.get('source',{}).get('tree_sha256')!=record['tree_sha256']): raise ContractError('build receipt is not reusable')
    if backend=='cuda' and r.get('cuda_arch',86)!=cuda_arch:raise ContractError('CUDA build architecture mismatch')
    # Source may acquire generated files during compilation; the immutable restored
    # source is verified separately before each install. Validate outputs here.
    entries=r['artifacts']; paths=verify_artifacts(work,entries)
    exe=RUNTIMES[name][1]+'.exe'
    if len([p for p in paths if p.name.lower()==exe])!=1 or any(p.suffix.lower() not in ('.exe','.dll') for p in paths): raise ContractError('unexpected build artifact set')
    if name==CORE[0] and not all(any(p.name.lower().startswith(f) for p in paths) for f in ('cudart64_','cublas64_','cublaslt64_')): raise ContractError('CUDA runtime DLLs not staged; use a fresh build workspace')
    if len({p.parent for p in paths})!=1: raise ContractError('runtime output layout mismatch')
    parent=paths[0].parent
    if {p.resolve() for p in parent.iterdir() if p.is_file() and p.suffix.lower() in ('.exe','.dll')}!={p.resolve() for p in paths}: raise ContractError('unlisted build output')
    return paths

def build_or_resume(source,catalog,name,work,backend,jobs,builder=build_native,*,offline=False,cuda_arch=86):
    base=safe_relative(work,'builds/'+(('lc-sm75' if cuda_arch==75 else 'lc') if name==CORE[0] else 'ls')); base.mkdir(parents=True,exist_ok=True)
    for attempt in sorted(base.glob('attempt-*'),reverse=True):
        receipt=safe_relative(attempt,'build-receipt.json')
        if not receipt.is_file(): continue
        r=read_json(receipt)
        if r.get('build_completed') is True:
            return checked_build_receipt(attempt,name,backend,catalog,**({'cuda_arch':cuda_arch} if cuda_arch!=86 else {}))
    attempt=base/f'attempt-{time.time_ns():x}'
    r=builder(source,catalog,name,attempt,backend,jobs,False,name=='llama-swap-pinned' and not offline,**({'cuda_arch':cuda_arch} if cuda_arch!=86 else {}))
    if r.get('status')!='built_unqualified': raise ContractError(f'{name} build blocked; see {attempt / "build-receipt.json"}')
    return checked_build_receipt(attempt,name,backend,catalog,**({'cuda_arch':cuda_arch} if cuda_arch!=86 else {}))

def describe_binaries(paths, directory):
    """Hash build outputs before recording publication intent."""
    if not paths:raise ContractError('empty runtime artifact set')
    for path in paths:
        for part in (path,*path.parents):reject_link(part)
        if not path.is_file() or path.stat().st_nlink!=1:raise ContractError('build artifact must be an unaliased regular file')
    if len({p.name.casefold() for p in paths})!=len(paths):raise ContractError('duplicate runtime artifact name')
    return [{'path':f'{directory}/{p.name}','bytes':p.stat().st_size,'sha256':sha256_file(p)} for p in sorted(paths,key=lambda p:p.name.casefold())]

def stage_binaries(paths, root, directory, *, expected=None):
    root=Path(root).absolute();target=safe_relative(root,directory)
    actual=describe_binaries(paths,directory)
    if expected is not None and actual!=expected:raise ContractError('native publication intent differs from build outputs')
    expected=actual
    if target.exists():
        verified=verify_artifacts(root,expected)
        if {p.resolve() for p in target.iterdir()}!=set(verified): raise ContractError('unexpected installed runtime file')
        return expected
    with tempfile.TemporaryDirectory(prefix='.bin-',dir=root) as tmp:
        stage=Path(tmp)/directory; stage.mkdir()
        for p in paths: shutil.copyfile(p,stage/p.name)
        verify_artifacts(Path(tmp),expected)
        if target.exists(): raise ContractError('runtime destination appeared')
        os.rename(stage,target)
    return expected

def make_manifest(name,runtime_files,swap_files):
    record=model_record(name)
    return {'schema':1,'runtime_commit':RUNTIMES[CORE[0]][0],'swap_commit':RUNTIMES[CORE[1]][0],
            'runtime_files':runtime_files,'swap_files':swap_files,'model_files':record['files'],
            'model_source':record['source'],'model_revision':record['revision'],'quantization':record['quantization']}

def target_gpu(work, *, light=False):
    from .hardware_profiles import select_gpu
    s=snapshot(work)
    return s,select_gpu(s,light)['uuid']

def cuda_device_list_valid(output, *, light=False):
    """Validate actual pinned --list-devices records, not CUDA log messages."""
    import re
    if not isinstance(output,str) or len(output)>128*1024:return False
    if output.count('Available devices:')!=1:return False
    section=output.split('Available devices:',1)[1]
    rows=re.findall(r'^\s*CUDA([0-9]+): ([^\r\n]+) \(([0-9]+) MiB, ([0-9]+) MiB free\)\s*$',section,re.M)
    if len(rows)!=1:return False
    idx,name,total,free=rows[0]
    if len(total)>10 or len(free)>10:return False
    total,free=int(total),int(free)
    return idx=='0' and 0<=free<=total and (total>=3584 if light else total>=11*1024 and 'RTX 3060' in name)


def native_precheck(root, manifest, work, gpu):
    """Validate binaries and generated swap config without loading a model."""
    from .winjob import runtime_environment
    results={}
    def run(label, exe, args, expected=None):
        env=runtime_environment(os.environ,exe.parent,gpu)
        r=subprocess.run([str(exe),*args],cwd=exe.parent,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,timeout=60,check=False)
        # No plaintext config, credentials or prompts in report. Retain output
        # only for the device query; the config validator may print secrets.
        result={'exit_code':r.returncode}
        if label=='cuda_devices':result['output']=r.stdout.decode('utf-8',errors='replace')[:8192]
        results[label]=result;report_write(work/'native-precheck.json',results)
        if r.returncode or (expected is not None and not expected(r.stdout.decode('utf-8',errors='replace'))):raise ContractError(f'{label} failed; see native-precheck.json')
    with tempfile.TemporaryDirectory(prefix='check-',dir=work) as tmp:
        from .hardware_profiles import light_manifest,light_settings
        light=light_manifest(manifest)
        state=Path(tmp)/'trial'; rendered=(render_trial(root,manifest,state,2048,light_settings(4)) if light else render_trial(root,manifest,state,8192))['record']
        exe=Path(rendered['argv'][0]); swap=Path(rendered['swap_exe'])
        run('cuda_devices',exe,['--list-devices'],lambda output:cuda_device_list_valid(output,light=light))
        run('swap_version',swap,['-version'])
        run('swap_config',swap,['-validate','-config',str(state/'swap.yaml')])
    return results


def _previous_receipt(work):
    """Read an existing install receipt without destroying recovery evidence."""
    from .knowledge_cli import read_json_bounded
    path=safe_relative(work,'install.json')
    if not path.exists():
        if any(safe_relative(work,n).exists() for n in ('artifacts/runtime','artifacts/swap','worker.manifest.json')):
            raise ContractError('installation receipt missing for existing runtime; preserve state and recover explicitly')
        return None
    if path.stat().st_nlink != 1:raise ContractError('installation receipt must be unaliased')
    r=read_json_bounded(path,1024**2)
    if (not isinstance(r,dict) or type(r.get('schema')) is not int or r['schema']!=1 or
        r.get('status') not in ('running','blocked','interrupted','installed_unqualified') or
        r.get('production_approved') is not False or r.get('runtime_start_authorized') is not False or
        not isinstance(r.get('stages'),dict)):
        raise ContractError('invalid installation receipt; preserve state and recover explicitly')
    return r


def native_checkpoint_binding(host_hash,catalog,name,backend,*,cuda_arch=86):
    data={'schema':1,'host_hash':host_hash,'catalog':catalog,'candidate':name,'backend':backend,'runtime':RUNTIMES[name]}
    if backend=='cuda' and cuda_arch!=86:data['cuda_arch']=cuda_arch
    return digest(data)


def _verified_runtime_stage(artifact, directory, entries):
    """An install checkpoint is useful only after checking its entire byte inventory."""
    if not isinstance(entries,list) or not entries:raise ContractError('empty runtime checkpoint')
    paths=verify_artifacts(artifact,entries)
    target=safe_relative(artifact,directory)
    exe='llama-server.exe' if directory=='runtime' else 'llama-swap.exe'
    if (any(p.parent!=target or p.suffix.lower() not in ('.exe','.dll') for p in paths) or
        sum(p.name.lower()==exe for p in paths)!=1):raise ContractError('invalid runtime checkpoint inventory')
    children=list(target.iterdir())
    for p in children:reject_link(p)
    if set(children)!=set(paths):raise ContractError('unexpected installed runtime file')
    return entries


def install(repo,work,architect=None,archive=None,supplement=None,jobs=2,*,offline=False,bootstrap_managed=False,native_bundle=None,native_bundle_digest=None,worker_model='worker'):
    from .hardware_profiles import LIGHT_MODEL
    if worker_model not in ('worker',LIGHT_MODEL):raise ContractError('unsupported worker model')
    light=worker_model==LIGHT_MODEL
    if light and (architect or native_bundle):raise ContractError('light worker excludes architect and legacy native bundles')
    from .profiles import integer
    integer(jobs,1,4)
    if type(offline) is not bool:raise ContractError('invalid offline selection')
    if type(bootstrap_managed) is not bool:raise ContractError('invalid bootstrap selection')
    if (native_bundle is None)!=(native_bundle_digest is None):raise ContractError('provide both native bundle and independently trusted digest')
    if native_bundle_digest is not None:require_sha(native_bundle_digest)
    if (archive is None)!=(supplement is None):raise ContractError('provide both original archives, or neither')
    names=[worker_model]+([architect] if architect else [])
    for name in names:model_record(name)
    repo,work=Path(repo).absolute(),Path(work).absolute()
    for root in (repo,work):
        for p in (root,*root.parents):reject_link(p)
    if platform.system()!='Windows': raise ContractError('setup requires native Windows x64')
    if platform.machine().lower() not in ('amd64','x86_64'): raise ContractError('Windows x64 required')
    from .configure import safe_arg
    safe_arg(work)
    with setup_lock(work):
        from .runtime_retirement import require_active_installation
        require_active_installation(work)
        pending_marker=safe_relative(work,'bootstrap.pending')
        if pending_marker.exists() and not bootstrap_managed:raise ContractError('bootstrap incomplete; resume through Setup-ALIE.ps1')
        if bootstrap_managed and (not pending_marker.is_file() or pending_marker.stat().st_nlink!=1):raise ContractError('valid bootstrap marker required')
        report=work/'install.json'; previous=_previous_receipt(work)
        if previous and previous.get('worker_model','worker')!=worker_model:raise ContractError('use a separate work directory for a different worker model')
        # Keep validated checkpoint candidates across interrupted attempts. Never carry
        # a launchable status or trust an old success marker without rechecking bytes.
        data={'schema':1,'status':'running','stages':{},'production_approved':False,'runtime_start_authorized':False}
        if light:data['worker_model']=worker_model
        if previous:
            for key in ('runtime_checkpoint','swap_checkpoint','runtime_intent','swap_intent'):
                if key in previous['stages']:data['stages'][key]=previous['stages'][key]
        def stage(name,value): data['stages'][name]=value; report_write(report,data)
        report_write(report,data)
        try:
            host,gpu=target_gpu(work,light=True) if light else target_gpu(work); host_hash=fingerprint(host,gpu)
            stage('host',{'gpu_uuid':gpu,'host_hash':host_hash,'snapshot':host})
            artifact=safe_relative(work,'artifacts'); artifact.mkdir(exist_ok=True)
            pending=0
            for n in names:
                files=model_record(n)['files']
                if offline:verify_artifacts(artifact,files,gguf=True)
                else:
                    for f in files:
                        dest=safe_relative(artifact,f['path'])
                        if dest.exists():verify_artifacts(artifact,[f],gguf=False)
                        else:pending+=f['bytes']
            # Read the reviewed catalog before considering checkpoint reuse. The full
            # source tree is independently reverified below, before native execution.
            catalog_path=safe_relative(repo,'config/upstream-restored.json')
            catalog_hint=read_json(catalog_path) if catalog_path.is_file() else None
            def binding(catalog,name,backend):
                return native_checkpoint_binding(host_hash,catalog,name,backend,**({'cuda_arch':75} if light and backend=='cuda' else {}))
            def reuse(directory,name,backend,catalog):
                key=directory+'_checkpoint'; row=data['stages'].get(key)
                intent=data['stages'].get(directory+'_intent')
                if row is not None and intent is not None and row!=intent:raise ContractError('native checkpoint and publication intent disagree')
                row=row if row is not None else intent
                if row is None:
                    if safe_relative(artifact,directory).exists():raise ContractError('native runtime exists without a publication intent; recover explicitly')
                    return None
                if (not isinstance(row,dict) or set(row)!={'binding','files'} or
                    row['binding']!=binding(catalog,name,backend)):
                    raise ContractError('native checkpoint identity changed; use a fresh reviewed build workspace')
                if not safe_relative(artifact,directory).exists():
                    if key in data['stages']:raise ContractError('completed native runtime missing')
                    return None # intent persisted before publication; resume verified build
                entries=_verified_runtime_stage(artifact,directory,row['files'])
                if key not in data['stages']:stage(key,row)
                return entries
            native=(('runtime',CORE[0],'cuda'),('swap',CORE[1],'cpu'))
            imported={}
            if native_bundle is not None:
                from .native_bundle import verify_bundle
                if catalog_hint is None:raise ContractError('reviewed catalog required for native bundle')
                imported=verify_bundle(native_bundle,native_bundle_digest,host_hash,catalog_hint)
            reuse_hint={d:reuse(d,n,b,catalog_hint) for d,n,b in native} if catalog_hint is not None else {}
            # The reserve covers potential source restoration and native builds. A
            # completely staged, reverified runtime does not require build space.
            reserve=2*GIB if all(reuse_hint.get(d) for d,_,_ in native) and (work/'source').is_dir() else 12*GIB
            if imported and (work/'source').is_dir():reserve=2*GIB+sum(f['bytes'] for d in imported if not reuse_hint.get(d) for f in imported[d]['files'])
            if shutil.disk_usage(work).free < pending+reserve:raise ContractError('insufficient disk space for requested weights and provisional setup reserve')
            source,catalog=restore_core(repo,work,archive,supplement); stage('source',{'snapshots':list(CORE),'verified':True})
            builds={}
            for directory,name,backend in native:
                entries=reuse(directory,name,backend,catalog)
                if entries is None:
                    if directory in imported:
                        row=imported[directory]
                        if row['binding']!=binding(catalog,name,backend):raise ContractError('native bundle catalog changed')
                        paths=verify_artifacts(Path(native_bundle),row['files'])
                    else:
                        required=('cmake','nvcc') if backend=='cuda' else ('go',)
                        for tool in required:
                            if not shutil.which(tool):raise ContractError(f'{tool} missing from PATH')
                        build_options={'offline':True} if offline else {}
                        if light and backend=='cuda':build_options['cuda_arch']=75
                        paths=build_or_resume(source,catalog,name,work,backend,jobs,**build_options)
                    intent={'binding':binding(catalog,name,backend),'files':describe_binaries(paths,directory)}
                    if directory in imported and intent!=imported[directory]:raise ContractError('native bundle bytes changed')
                    old=data['stages'].get(directory+'_intent')
                    if old is not None and old!=intent:raise ContractError('resumed build differs from native publication intent; recover explicitly')
                    stage(directory+'_intent',intent)
                    entries=stage_binaries(paths,artifact,directory,expected=intent['files'])
                    _verified_runtime_stage(artifact,directory,entries)
                    stage(directory+'_checkpoint',intent)
                builds[directory+'_files']=entries
            runtime,swap=builds['runtime_files'],builds['swap_files']
            stage('native_builds',builds)
            for n in names:
                record=model_record(n)
                if all(safe_relative(artifact,f['path']).is_file() for f in record['files']):
                    verify_artifacts(artifact,record['files'],gguf=True); info={'download_verified':True,'cached':True,'revision':record['revision']}
                elif offline:raise ContractError('offline model artifact missing')
                else: info=fetch_model(n,artifact,True)
                # Never trust a downloader's success flag as artifact verification.
                verify_artifacts(artifact,record['files'],gguf=True)
                manifest=make_manifest(n,runtime,swap)
                role='worker' if n==worker_model else n
                report_write(work/f'{role}.manifest.json',manifest); stage(role,info)
            stage('native_precheck',native_precheck(artifact,read_json(work/'worker.manifest.json'),work,gpu))
            data.update(status='installed_unqualified',gpu_uuid=gpu,artifact_root=str(artifact),worker_manifest=str(work/'worker.manifest.json'))
            if architect: data['architect_manifest']=str(work/f'{architect}.manifest.json')
        except KeyboardInterrupt:
            data.update(status='interrupted',error='operator interruption; rerun after checking vendor processes')
            raise
        except Exception as exc:
            data.update(status='blocked',error=str(exc) if isinstance(exc,ContractError) else type(exc).__name__)
            raise
        finally: report_write(report,data)
    return data

def installed_manifest(work,name,receipt):
    path=work/f'{name}.manifest.json'
    for part in (path,*path.parents):reject_link(part)
    field='worker_manifest' if name=='worker' else 'architect_manifest'
    builds=receipt.get('stages',{}).get('native_builds',{})
    if receipt.get(field)!=str(path) or not isinstance(builds.get('runtime_files'),list) or not isinstance(builds.get('swap_files'),list):
        raise ContractError('installation manifest receipt incomplete; rerun setup')
    manifest=read_json(path)
    model=receipt.get('worker_model','worker') if name=='worker' else name
    from .hardware_profiles import LIGHT_MODEL
    if name=='worker' and model not in ('worker',LIGHT_MODEL):raise ContractError('unsupported installed worker identity')
    if manifest!=make_manifest(model,builds['runtime_files'],builds['swap_files']):
        raise ContractError('installation manifest differs from receipt; rerun setup')
    return manifest


def launch_worker(work,peaks=None,context=None,*,managed=False,reviewed_profile=None,worker_settings=None,client_key=None,expected_stopped_run=None,detached=False,client_compat=None,enable_web_rag=False,reuse_client_key=False):
    """Explicit lab launch. Operator budgets are mandatory; no synthetic certification."""
    from .lab_deploy import run_windows
    from .hardware import preflight
    import secrets
    work=Path(work).absolute()
    with setup_lock(work):
        from .runtime_retirement import require_active_installation
        require_active_installation(work)
        if managed:
            from .lifecycle_supervisor import _ready_to_start
            prior=_ready_to_start(work,expected_stopped_run,allow_self=not detached)
            if detached and expected_stopped_run is None and prior is not None:raise ContractError('detached startup state changed')
        if (work/'bootstrap.pending').exists():
            raise ContractError('setup did not finish; rerun Setup-ALIE.ps1 before launch')
        receipt=read_json(work/'install.json')
        if receipt.get('status')!='installed_unqualified' or any(k in receipt and receipt[k] is not False for k in ('production_approved','runtime_start_authorized')): raise ContractError('successful unqualified setup receipt required')
        manifest=installed_manifest(work,'worker',receipt)
        if receipt.get('production_approved') is not False or receipt.get('runtime_start_authorized') is not False:raise ContractError('installation receipt qualification flags missing')
        from .hardware_profiles import light_manifest,light_settings
        light=light_manifest(manifest)
        if context is None:context=2048 if light else 8192
        host,gpu=target_gpu(work,light=True) if light else target_gpu(work)
        if light and receipt.get('gpu_uuid')!=gpu:raise ContractError('light installation GPU identity changed; rerun setup')
        from .knowledge_cli import read_json_bounded
        if (peaks is None)==(reviewed_profile is None):raise ContractError('choose reviewed peaks or a reviewed profile, not both')
        settings=None
        if worker_settings is not None:
            from .worker_tuning import validate_worker_settings
            settings=validate_worker_settings(read_json_bounded(Path(worker_settings),16384))
            if settings['threads']>host['logical_cpus']:raise ContractError('worker threads exceed detected logical CPUs')
        if light and settings is None:settings=light_settings(host['logical_cpus'])
        host_id=fingerprint(host,gpu)
        if reviewed_profile is not None:
            p=Profile.parse(read_json_bounded(Path(reviewed_profile),16384))
            context=p.context
            record=trial_profile(manifest,context,settings,None,host_id,p.record['peaks'],p.output)
            if Profile.parse(record).id!=p.id:raise ContractError('reviewed profile does not match installed runtime, hardware or settings')
        else:
            record=trial_profile(manifest,context,settings,None,host_id,read_json_bounded(Path(peaks),16384),**({'output':1024 if context>=8192 else 512} if light else {}))
            p=Profile.parse(record)
        # All phase ceilings require review; a zero warm/decode reservation is not a measured peak.
        if any(p.peak(phase)[k]<=0 for phase in ('cold','warm','decode') for k in ('ram','vram','commit')): raise ContractError('positive reviewed resource budgets required')
        cold=p.peak('cold')
        preflight(host,gpu,cold['ram'],cold['vram'],cold['commit'],**({'light':True} if light else {}))
        trial=safe_relative(work,f'trials/worker-{time.time_ns()}')
        trial.parent.mkdir(parents=True,exist_ok=True)
        report_write(trial.with_suffix('.profile.json'),record)
        if client_key is not None:
            key=client_key
        elif reuse_client_key:
            import re as _re
            key_path=safe_relative(work,'.lab_key')
            reject_link(key_path)
            existing=key_path.read_text(encoding='ascii').strip() if key_path.exists() else ''
            if _re.fullmatch(r'sk-alie-lab-[A-Za-z0-9_-]{43}',existing):
                key=existing
            else:
                key='sk-alie-lab-'+secrets.token_urlsafe(32)
                atomic_write(key_path,key)
        else:
            key='sk-alie-lab-'+secrets.token_urlsafe(32)
        if not detached:print('Private lab API key (do not share): '+key,flush=True)
        if not managed:
            return run_windows(work/'artifacts',manifest,trial,record,gpu,key,context,settings,client_compat=client_compat,enable_web_rag=enable_web_rag)
        from .lifecycle import ForegroundRun
        control=ForegroundRun(work)
        try:
            run_windows(work/'artifacts',manifest,trial,record,gpu,key,context,settings,stop_requested=control.stop_requested,on_ready=lambda:control.publish('running'),client_compat=client_compat,enable_web_rag=enable_web_rag)
        except BaseException:
            control.publish('failed');raise
        else:control.publish('stopped')


def launch_dual(work,worker_peaks,architect,architect_peaks,settings,worker_context=8192):
    """Explicit dual lab startup from installed manifests; no automatic promotion."""
    import secrets
    from .m4_deploy import run_dual
    from .architect import CATALOG,validate_settings
    from .hardware import preflight
    if architect not in CATALOG:raise ContractError('unsupported architect candidate')
    work=Path(work).absolute()
    with setup_lock(work):
        from .runtime_retirement import require_active_installation
        require_active_installation(work)
        if (work/'bootstrap.pending').exists():raise ContractError('incomplete setup; rerun installer')
        receipt=read_json(work/'install.json');expected=work/f'{architect}.manifest.json'
        if receipt.get('status')!='installed_unqualified' or receipt.get('production_approved') is not False or receipt.get('runtime_start_authorized') is not False or receipt.get('architect_manifest')!=str(expected):raise ContractError('selected architect is not in successful setup receipt; rerun setup with -Architect')
        from .hardware_profiles import LIGHT_MODEL
        if receipt.get('worker_model')==LIGHT_MODEL:raise ContractError('light worker is single-model only')
        wm=installed_manifest(work,'worker',receipt);am=installed_manifest(work,architect,receipt);settings=validate_settings(read_json(Path(settings)))
        host,gpu=target_gpu(work);host_hash=fingerprint(host,gpu)
        specs={}
        for role,manifest,ctx,setting,candidate,peaks in (('worker',wm,worker_context,None,None,worker_peaks),('architect',am,settings['context'],settings,architect,architect_peaks)):
            profile=trial_profile(manifest,ctx,setting,candidate,host_hash,read_json(Path(peaks)));p=Profile.parse(profile)
            if any(p.peak('cold')[k]<=0 for k in ('ram','vram','commit')):raise ContractError('positive reviewed cold budgets required for each model')
            preflight(host,gpu,p.peak('cold')['ram'],p.peak('cold')['vram'],p.peak('cold')['commit'])
            specs[role]={'manifest':manifest,'profile':profile,'candidate':candidate,'settings':setting}
        spec={'schema':1,**specs};trial=safe_relative(work,f'trials/dual-{time.time_ns()}')
        trial.parent.mkdir(parents=True,exist_ok=True);report_write(trial.with_suffix('.spec.json'),spec)
        key='sk-alie-lab-'+secrets.token_urlsafe(32)
        print('Private dual LAB key (do not share): '+key,flush=True)
        run_dual(work/'artifacts',spec,trial,gpu,key)


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__); sp=p.add_subparsers(dest='cmd',required=True)
    a=sp.add_parser('setup');a.add_argument('--repo',type=Path,required=True);a.add_argument('--work',type=Path,required=True);a.add_argument('--archive',type=Path);a.add_argument('--supplement',type=Path);a.add_argument('--architect',choices=['qwen4-iq4xs','qwen4-iq3xxs','ornith35-q4km']);a.add_argument('--jobs',type=int,default=2);a.add_argument('--reviewed-upstream',action='store_true',required=True);a.add_argument('--offline',action='store_true');a.add_argument('--bootstrap-managed',action='store_true',help=argparse.SUPPRESS);a.add_argument('--native-bundle',type=Path);a.add_argument('--native-bundle-digest');a.add_argument('--worker-model',choices=['worker','qwen-coder-1.5b'],default='worker')
    b=sp.add_parser('start-worker');b.add_argument('--work',type=Path,required=True);b.add_argument('--peaks',type=Path,required=True);b.add_argument('--context',type=int,choices=[1024,2048,4096,8192,16384,32768]);b.add_argument('--reviewed-budgets',action='store_true',required=True)
    d=sp.add_parser('start-dual');d.add_argument('--work',type=Path,required=True);d.add_argument('--peaks',type=Path,required=True);d.add_argument('--context',type=int,choices=[8192,16384,32768],default=8192);d.add_argument('--architect',choices=['qwen4-iq4xs','qwen4-iq3xxs','ornith35-q4km'],required=True);d.add_argument('--architect-peaks',type=Path,required=True);d.add_argument('--architect-settings',type=Path,required=True);d.add_argument('--reviewed-budgets',action='store_true',required=True);d.add_argument('--reviewed-single-model-trials',action='store_true',required=True)
    args=p.parse_args(argv)
    try:
        if args.cmd=='setup':
            install(args.repo,args.work,args.architect,args.archive,args.supplement,args.jobs,offline=args.offline,bootstrap_managed=args.bootstrap_managed,native_bundle=args.native_bundle,native_bundle_digest=args.native_bundle_digest,worker_model=args.worker_model)
            print('Installation complete. LAB ONLY; see install.json and docs/INSTALL.md.')
        elif args.cmd=='start-worker': launch_worker(args.work,args.peaks,args.context)
        else:launch_dual(args.work,args.peaks,args.architect,args.architect_peaks,args.architect_settings,args.context)
        return 0
    except KeyboardInterrupt:
        print('ALIE interrupted. Inspect receipts and rerun the setup command after vendor processes stop.',file=sys.stderr);return 130
    except Exception as exc:
        print(f'ALIE setup stopped: {exc if isinstance(exc,ContractError) else type(exc).__name__}. See installation/build logs.',file=sys.stderr);return 1

if __name__=='__main__': raise SystemExit(main())
