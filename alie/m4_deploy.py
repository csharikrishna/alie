"""Opt-in dual-model Windows lab. Reuses the v0.5 audited renderer and job.
No production promotion, no automatic fallback, no ZCode installation.
"""
import asyncio, platform, subprocess, time
from pathlib import Path
import psutil, uvicorn, yaml
from .resource_gate import default_gate
from .common import ContractError, atomic_write, canonical, digest
from .profiles import Profile, exact
from .lab_deploy import render_trial, trial_profile
from .m4_service import DualLabService, plan_id
from .lab_runtime import SwapRuntime
from .lab_monitor import GlobalSampler, Watchdog
from .lab_service import create_app
from .winjob import WindowsJob


def render_dual(root, spec, state):
    exact(spec,('schema','worker','architect'))
    if type(spec['schema']) is not int or spec['schema']!=1:raise ContractError('unsupported dual spec')
    if state.exists():raise ContractError('dual trial directory must be new')
    profiles={}
    for role in ('worker','architect'):
        r=spec[role];exact(r,('manifest','profile','candidate','settings'))
        from .hardware_profiles import light_manifest
        if light_manifest(r['manifest']):raise ContractError('light worker is single-model only')
        if (role=='worker') != (r['candidate'] is None):raise ContractError('candidate/role mismatch')
        p=Profile.parse(r['profile'])
        if p.alias!='local-'+role:raise ContractError('wrong role alias')
        expected=trial_profile(r['manifest'],p.context,r['settings'],r['candidate'],p.host_hash,p.record['peaks'],p.output)
        if expected!=p.record:raise ContractError('profile does not bind exact lab recipe')
        profiles[p.alias]=p
    pid=plan_id(profiles)
    # Independent renderer verifies pins, all model shards and runtime artifacts.
    state.mkdir(parents=True,exist_ok=False)
    records={}
    for role in ('worker','architect'):
        r=spec[role];p=profiles['local-'+role]
        records[role]=render_trial(root,r['manifest'],state/role,p.context,r['settings'],r['candidate'])['record']
    w,a=records['worker'],records['architect']
    if w['swap_exe']!=a['swap_exe'] or w['manifest']['swap_commit']!=a['manifest']['swap_commit'] or w['manifest']['swap_files']!=a['manifest']['swap_files']:raise ContractError('one exact shared lifecycle manager required')
    # Reuse one private credential and one swap manager; child config directories
    # are staging artifacts only. Never launch them individually.
    cfg=yaml.safe_load((state/'worker'/'swap.yaml').read_text())
    acfg=yaml.safe_load((state/'architect'/'swap.yaml').read_text())
    argv=list(a['argv']);argv[argv.index('--api-key-file')+1]=w['argv'][w['argv'].index('--api-key-file')+1]
    acfg['models']['local-architect']['cmd']=subprocess.list2cmdline(argv)
    a['argv']=argv  # record the effective shared-key argument, not the staging one
    cfg['models'].update(acfg['models']);cfg['groups']['exclusive']['members']=['local-worker','local-architect']
    auth=yaml.safe_load((state/'worker'/'auth.yaml').read_text())
    auth['keys'][0]['grants'].append({'model':'local-architect'})
    atomic_write(state/'worker'/'auth.yaml',yaml.safe_dump(auth,sort_keys=False).encode())
    atomic_write(state/'swap.yaml',yaml.safe_dump(cfg,sort_keys=False).encode())
    # Remove the unused second credential/config. Keep the worker key/ACL private.
    for name in ('native.key','auth.yaml','swap.yaml'):(state/'architect'/name).unlink()
    (state/'worker'/'swap.yaml').unlink()
    record={'schema':1,'mode':'DUAL_LAB_ONLY','plan_id':pid,'profiles':{k:p.id for k,p in profiles.items()},'config_hash':digest(cfg),'records':records}
    atomic_write(state/'dual-trial.json',canonical(record))
    return profiles,record


def run_dual(root,spec,state,gpu_uuid,key):
    if platform.system()!='Windows':raise ContractError('native Windows dual lab required')
    job=WindowsJob();sampler=None
    try:
        if any(c.status==psutil.CONN_LISTEN and c.laddr.port in (8090,8091,8101) for c in psutil.net_connections(kind='tcp')):raise ContractError('lab port occupied')
        profiles,record=render_dual(root,spec,state)
        w=record['records']['worker'];job.expected={8091:w['swap_exe'],8101:w['argv'][0]}
        expected_runtime={r['alias']:r['argv'][0] for r in record['records'].values()}
        def bind_runtime(alias):
            # Called under the single generation lease, only after old runtime exit.
            if alias not in expected_runtime or not job.only_manager():return False
            job.expected[8101]=expected_runtime[alias]
            return True
        from .ledger import Ledger
        ledger=Ledger(state/'lab.sqlite');ledger.recover(quiescent=True);ledger.stage(record['plan_id']);ledger.finish_activation(smoke_pass=True,quiescent=True)
        sampler=GlobalSampler(state,gpu_uuid)
        if sampler.host_hash!=profiles['local-worker'].host_hash:raise ContractError('host/profile mismatch')
        def trace(row):
            path=state/'global-trace.jsonl'
            if path.exists() and path.stat().st_size>32*1024**2:raise ContractError('lab telemetry storage limit')
            with path.open('ab') as f:f.write(canonical(row)+b'\n')
        watchdog=Watchdog(sampler,trace,host_hash=sampler.host_hash)
        # Check BOTH cold budgets before starting the dual trial. Each request
        # rechecks after proven eviction. Global telemetry only, lab explicitly.
        async def preflight():
            for p in profiles.values():await watchdog.check(p.peak('cold'))
        asyncio.run(preflight())
        job.start([w['swap_exe'],'-config',str((state/'swap.yaml').resolve()),'-listen','127.0.0.1:8091'],Path(w['swap_exe']).parent,gpu_uuid=gpu_uuid)
        end=time.monotonic()+20
        while not job.only_manager():
            if time.monotonic()>end:raise ContractError('clean swap startup unproven')
            time.sleep(.2)
        private=(state/'worker'/'native.key').read_text().strip()
        async def serve():
            runtime=SwapRuntime(8091,8101,private,job.owns_listener)
            service=DualLabService(profiles,ledger,runtime,watchdog,job.stop,job.only_manager,prove_resident=job.manager_and_runtime,bind_runtime=bind_runtime,resource_gate=default_gate())
            monitor=asyncio.create_task(service.monitor_idle())
            try:
                config=uvicorn.Config(create_app(service,key),host='127.0.0.1',port=8090,access_log=False,log_level='warning',ws='none',limit_concurrency=12,timeout_keep_alive=5)
                await uvicorn.Server(config).serve()
            finally:
                monitor.cancel();await asyncio.gather(monitor,return_exceptions=True)
                for t in list(service.tasks):t.cancel()
                if service.tasks:await asyncio.gather(*list(service.tasks),return_exceptions=True)
                await service.await_abort()
                await runtime.close()
        print('DUAL LAB ONLY: 127.0.0.1:8090/v1; no LAN or production exposure.',flush=True)
        asyncio.run(serve())
    finally:
        try:
            if not job.stop():print('WARNING: job exit unproven; reconcile before restarting.')
        finally:
            try:
                if sampler is not None:sampler.close()
            finally:job.close()
