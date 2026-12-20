"""Read-only installation diagnostics. No model activation, network, or IDE mutation."""
from pathlib import Path
from .common import ContractError, read_json, reject_link, safe_relative, require_sha
from .hardware import snapshot
from .install import installed_manifest
from .artifacts import verify_artifacts
from .architect import CATALOG


def doctor(work, full=False):
    work=Path(work).absolute()
    for p in (work,*work.parents):reject_link(p)
    checks=[]
    def row(name,passed,action,observed=None):
        checks.append({'check':name,'status':'passed' if passed else 'blocked','observed':observed,'recovery':None if passed else action})
    row('installation_directory',work.is_dir(),'Run the installer with this work path.')
    if not work.is_dir():return {'schema':1,'checks':checks,'production_approved':False,'ready_for_lab':False,'installation_checks_passed':False,'full_hash_requested':full}
    try:
        from .runtime_retirement import require_active_installation
        require_active_installation(work)
        marker=safe_relative(work,'bootstrap.pending')
        row('setup_complete_marker',not marker.exists(),'Rerun setup after all previous installer processes stop.')
    except (OSError,ContractError) as e:
        row('setup_complete_marker',False,'Inspect the unsafe setup marker locally.',type(e).__name__)
    try:
        host=snapshot(work)
        from .hardware_profiles import LIGHT_MODEL,select_gpu
        from .install import _previous_receipt
        receipt=_previous_receipt(work)
        light=bool(receipt and receipt.get('worker_model')==LIGHT_MODEL)
        try:select_gpu(host,light);compatible=True
        except ContractError:compatible=False
        row('target_hardware',compatible,'Use native Windows and a compatible reviewed GPU with 16GB-class RAM.',{'os':host['os'],'ram_bytes':host['ram_total'],'gpus':[g['name'] for g in host['gpus']],'experimental_light':light})
    except (OSError,ValueError,KeyError,TypeError,RuntimeError) as e:
        row('target_hardware',False,'Check hardware telemetry and permissions; rerun doctor.',type(e).__name__)
    # No key, prompts, raw receipt, or private paths emitted.
    try:
        py=safe_relative(work,'venv/Scripts/python.exe')
        row('python_environment',py.is_file(),'Rerun Setup-ALIE.ps1.')
    except (OSError,ContractError) as e:
        row('python_environment',False,'Repair the private environment without linked paths.',type(e).__name__)
    try:
        receipt_path=work/'install.json';reject_link(receipt_path)
        if not receipt_path.is_file() or receipt_path.stat().st_nlink!=1 or receipt_path.stat().st_size>1024**2:raise ContractError('missing or oversized installation receipt')
        r=read_json(receipt_path)
        if not isinstance(r,dict) or type(r.get('schema')) is not int or r['schema']!=1 or r.get('status')!='installed_unqualified' or r.get('production_approved') is not False or r.get('runtime_start_authorized') is not False:raise ContractError('setup receipt incomplete')
        manifests=[installed_manifest(work,'worker',r)]
        if r.get('architect_manifest'):
            name=Path(r['architect_manifest']).name.removesuffix('.manifest.json')
            if name not in CATALOG:raise ContractError('unknown architect receipt')
            manifests.append(installed_manifest(work,name,r))
        row('installation_receipt',True,'')
        for i,m in enumerate(manifests):
            groups=[m[k] for k in ('runtime_files','swap_files','model_files')]
            if any(not isinstance(g,list) or not g for g in groups):raise ContractError('empty artifact manifest group')
            entries=[e for g in groups for e in g]; seen=set()
            for e in entries:
                require_sha(e['sha256'])
                if type(e['bytes']) is not int or e['bytes']<=0:raise ContractError('invalid artifact size')
                if e['path'].casefold() in seen:raise ContractError('duplicate artifact')
                seen.add(e['path'].casefold())
                p=safe_relative(work/'artifacts',e['path'])
                if not p.is_file() or p.stat().st_nlink!=1 or p.stat().st_size!=e['bytes']:raise ContractError('artifact missing or size changed')
            for group,exe in zip(groups[:2],('llama-server.exe','llama-swap.exe')):
                paths={safe_relative(work/'artifacts',e['path']) for e in group}
                executables=[p for p in paths if p.name.casefold()==exe]
                if len(executables)!=1 or len({p.parent for p in paths})!=1 or any(p.suffix.lower() not in ('.exe','.dll') for p in paths):raise ContractError('unexpected runtime layout')
                for child in executables[0].parent.iterdir():
                    if child.suffix.lower() in ('.exe','.dll'):
                        reject_link(child)
                        if child not in paths:raise ContractError('unlisted executable or DLL')
            if full:
                verify_artifacts(work/'artifacts',m['runtime_files']+m['swap_files']);verify_artifacts(work/'artifacts',m['model_files'],gguf=True)
            row('worker_artifacts' if i==0 else 'architect_artifacts',True,'', 'hash_verified' if full else 'size_only')
    except (OSError,ValueError,KeyError,TypeError,AttributeError) as e:
        row('receipt_or_artifacts',False,'Inspect install.json locally and rerun the reviewed installer.',type(e).__name__)
    # Never imply missing physical evidence is a passing installation.
    checks.append({'check':'wddm_and_model_qualification','status':'unverified','observed':None,'recovery':'Review measured budgets and run desktop acceptance; no automatic promotion.'})
    return {'schema':1,'checks':checks,'production_approved':False,'ready_for_lab':False,'installation_checks_passed':all(c['status']!='blocked' for c in checks),'full_hash_requested':full}
