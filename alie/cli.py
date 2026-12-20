from __future__ import annotations
import argparse, os, sys, getpass, json, sqlite3
from pathlib import Path
from .common import ContractError, read_json, atomic_write, canonical
from .architect import CATALOG
from .common import digest

def main(argv=None):
    p=argparse.ArgumentParser(description='ALIE M0-M6 qualification and policy tooling (not production server)')
    sp=p.add_subparsers(dest='cmd',required=True)
    d=sp.add_parser('doctor'); d.add_argument('--path',type=Path,default=Path.cwd()); d.add_argument('--work',type=Path); d.add_argument('--full-hashes',action='store_true')
    sp.add_parser('version')
    te=sp.add_parser('telemetry',help='Read-only typed host telemetry, not admission evidence');te.add_argument('--path',type=Path,default=Path.cwd());te.add_argument('--pid',type=int,help='Optional process GPU counters (diagnostic only)')
    rp=sp.add_parser('resources',help='Bounded diagnostic process-tree resource sampling');rp.add_argument('--pid',type=int,default=os.getpid());rp.add_argument('--path',type=Path,default=Path.cwd());rp.add_argument('--samples',type=int);rp.add_argument('--interval',type=float,default=1);rp.add_argument('--gpu',action='store_true');rp.add_argument('--process-gpu',action='store_true');rp.add_argument('--label',default='diagnostic');rp.add_argument('--out',type=Path);rp.add_argument('--watch',action='store_true',help='60 bounded observations unless --samples supplied');rp.add_argument('--json',action='store_true',help='JSON is already the default')
    pr=sp.add_parser('profile-runtime',help='Profile an existing managed runtime without starting inference');pr.add_argument('--work',type=Path,required=True);pr.add_argument('--samples',type=int,default=60);pr.add_argument('--interval',type=float,default=1);pr.add_argument('--gpu',action='store_true');pr.add_argument('--process-gpu',action='store_true');pr.add_argument('--workload',default='runtime');pr.add_argument('--out',type=Path,required=True)
    ps=sp.add_parser('profile-software',help='Profile bounded synthetic software workloads without inference');ps.add_argument('--records',type=int,default=1000);ps.add_argument('--repeats',type=int,default=5);ps.add_argument('--out',type=Path,required=True)
    nm=sp.add_parser('native-memory-report',help='Import diagnostic llama.cpp JSONL allocation breakdowns (not admission)');nm.add_argument('--log',type=Path,required=True);nm.add_argument('--out',type=Path,required=True)
    hc=sp.add_parser('hardware-profiles',help='Inspect candidate hardware paths without authorization');hc.add_argument('--path',type=Path,default=Path.cwd())
    me=sp.add_parser('estimate-memory',help='Read bounded GGUF metadata; estimate KV payload, not admission');me.add_argument('--model',type=Path,required=True);me.add_argument('--context',type=int,required=True);me.add_argument('--kv',choices=['f16','q8_0'],default='f16');me.add_argument('--tensor-inventory',action='store_true');me.add_argument('--gpu-layers',type=int)
    ds=sp.add_parser('disk-usage',help='Bounded read-only logical file inventory');ds.add_argument('--path',type=Path,required=True)
    sp.add_parser('models',help='Reviewed model candidate catalog (not installed or qualified status)')
    setup=sp.add_parser('setup',help='Install reviewed runtime in an existing prepared Python environment');setup.add_argument('--repo',type=Path,default=Path.cwd());setup.add_argument('--work',type=Path,required=True);setup.add_argument('--architect',choices=CATALOG);setup.add_argument('--jobs',type=int,default=2);setup.add_argument('--reviewed-upstream',action='store_true',required=True)
    setup.add_argument('--native-bundle',type=Path);setup.add_argument('--native-bundle-digest');setup.add_argument('--worker-model',choices=['worker','qwen-coder-1.5b'],default='worker')
    nb=sp.add_parser('export-native-bundle',help='Export reviewed host-bound native binaries without models');nb.add_argument('--repo',type=Path,default=Path.cwd());nb.add_argument('--work',type=Path,required=True);nb.add_argument('--destination',type=Path,required=True);nb.add_argument('--offline-reviewed',action='store_true',required=True)
    network=setup.add_mutually_exclusive_group(required=True);network.add_argument('--offline',action='store_true');network.add_argument('--allow-download',action='store_true')
    ip=sp.add_parser('setup-plan',help='Read-only local prerequisite and artifact plan');ip.add_argument('--work',type=Path,required=True);ip.add_argument('--architect',choices=CATALOG);ip.add_argument('--offline',action='store_true');ip.add_argument('--repo',type=Path,default=Path.cwd());ip.add_argument('--native-bundle',type=Path);ip.add_argument('--native-bundle-digest');ip.add_argument('--worker-model',choices=['worker','qwen-coder-1.5b'],default='worker')
    bs=sp.add_parser('backup-set',help='Bundle verified agent/knowledge snapshots after operator quiescence');bs.add_argument('--entries',type=Path,required=True);bs.add_argument('--destination',type=Path,required=True);bs.add_argument('--offline-reviewed',action='store_true',required=True)
    bv=sp.add_parser('verify-backup-set',help='Verify offline recovery bundle');bv.add_argument('--source',type=Path,required=True);bv.add_argument('--expected',required=True)
    br=sp.add_parser('restore-set',help='Restore verified offline recovery set to a new directory');br.add_argument('--source',type=Path,required=True);br.add_argument('--destination',type=Path,required=True);br.add_argument('--expected',required=True);br.add_argument('--offline-reviewed',action='store_true',required=True)
    ib=sp.add_parser('backup-installation',help='Preserve stopped installation metadata and verified databases');ib.add_argument('--work',type=Path,required=True);ib.add_argument('--entries',type=Path,required=True);ib.add_argument('--destination',type=Path,required=True);ib.add_argument('--offline-reviewed',action='store_true',required=True)
    ib.add_argument('--profile',type=Path);ib.add_argument('--worker-settings',type=Path)
    iv=sp.add_parser('verify-installation-backup');iv.add_argument('--source',type=Path,required=True);iv.add_argument('--expected',required=True)
    ir=sp.add_parser('restore-installation');ir.add_argument('--source',type=Path,required=True);ir.add_argument('--destination',type=Path,required=True);ir.add_argument('--expected',required=True);ir.add_argument('--offline-reviewed',action='store_true',required=True)
    mi=sp.add_parser('migrate-copy',help='Offline verified copy-forward agent/knowledge migration');mi.add_argument('--source',type=Path,required=True);mi.add_argument('--destination',type=Path,required=True);mi.add_argument('--domain',choices=['agent','knowledge'],required=True);mi.add_argument('--offline-reviewed',action='store_true',required=True)
    start=sp.add_parser('start',help='Foreground supervised worker LAB (reviewed budgets required)');start.add_argument('--work',type=Path,required=True);start_source=start.add_mutually_exclusive_group(required=True);start_source.add_argument('--peaks',type=Path);start_source.add_argument('--profile',type=Path,help='Explicitly reviewed immutable lab profile');start.add_argument('--worker-settings',type=Path);start.add_argument('--context',type=int,choices=[1024,2048,4096,8192,16384,32768]);start.add_argument('--reviewed-budgets',action='store_true',required=True)
    start.add_argument('--detached',action='store_true',help='Start a detached lab controller; return one-time client key');start.add_argument('--wait-seconds',type=int,default=60);start.add_argument('--client-compat',choices=['zcode'],default=None);start.add_argument('--enable-web-rag',action='store_true');start.add_argument('--reuse-client-key',action='store_true')
    restart=sp.add_parser('restart',help='Explicit cooperative stop followed by reviewed detached startup');restart.add_argument('--work',type=Path,required=True);restart.add_argument('--run-id',required=True);restart_source=restart.add_mutually_exclusive_group(required=True);restart_source.add_argument('--peaks',type=Path);restart_source.add_argument('--profile',type=Path);restart.add_argument('--worker-settings',type=Path);restart.add_argument('--context',type=int,choices=[1024,2048,4096,8192,16384,32768]);restart.add_argument('--wait-seconds',type=int,default=60);restart.add_argument('--reviewed-budgets',action='store_true',required=True);restart.add_argument('--client-compat',choices=['zcode'],default=None)
    status=sp.add_parser('status',help='Read-only managed controller status');status.add_argument('--work',type=Path,required=True)
    stop=sp.add_parser('stop',help='Cooperative shutdown request for managed foreground worker');stop.add_argument('--work',type=Path,required=True);stop.add_argument('--wait-seconds',type=int,default=30)
    rp=sp.add_parser('retirement-plan',help='Read-only verified native runtime retirement plan');rp.add_argument('--work',type=Path,required=True)
    for command in ('retire-runtime','restore-retired-runtime'):
        rcmd=sp.add_parser(command,help='Move verified native binaries only, preserve user data');rcmd.add_argument('--work',type=Path,required=True);rcmd.add_argument('--expected',required=True);rcmd.add_argument('--offline-reviewed',action='store_true',required=True)
    rc=sp.add_parser('reconcile-runtime',help='Reconcile a dead managed controller after explicit containment review');rc.add_argument('--work',type=Path,required=True);rc.add_argument('--run-id',required=True);rc.add_argument('--containment-reviewed',action='store_true',required=True)
    cg=sp.add_parser('calibration-profiles',help='Generate lab profile records from reviewed ceilings and installed identity');cg.add_argument('--work',type=Path,required=True);cg.add_argument('--ceilings',type=Path,required=True);cg.add_argument('--context',type=int,action='append',choices=[1024,2048,4096,8192,16384,32768]);cg.add_argument('--output-tokens',type=int);cg.add_argument('--out',type=Path,required=True);cg.add_argument('--reviewed-budgets',action='store_true',required=True)
    cs=sp.add_parser('select-context',help='Recommend smallest fitting reviewed cold worker profile; no runtime activation');cs.add_argument('--work',type=Path,required=True);cs.add_argument('--profiles',type=Path,required=True);cs.add_argument('--input-tokens',type=int,required=True);cs.add_argument('--output-tokens',type=int,required=True);cs.add_argument('--overhead-tokens',type=int,default=0);cs.add_argument('--reviewed-budgets',action='store_true',required=True)
    wt=sp.add_parser('worker-tuning-candidates',help='Read-only bounded worker parameter recipes');wt.add_argument('--logical-cpus',type=int,required=True);wt.add_argument('--axis',choices=['gpu_layers','threads','batch','ubatch','kv','flash'],required=True);wt.add_argument('--light',action='store_true');wt.add_argument('--anchor',type=Path)
    wp=sp.add_parser('worker-tuning-plan',help='Bind reviewed per-recipe ceilings to installed worker and host');wp.add_argument('--work',type=Path,required=True);wp.add_argument('--axis',choices=['gpu_layers','threads','batch','ubatch','kv','flash'],required=True);wp.add_argument('--ceilings',type=Path,required=True);wp.add_argument('--out',type=Path,required=True);wp.add_argument('--reviewed-budgets',action='store_true',required=True);wp.add_argument('--anchor',type=Path);wp.add_argument('--context',type=int);wp.add_argument('--output-tokens',type=int)
    ce=sp.add_parser('calibrate',help='Execute sequential reviewed Windows worker calibration LAB trials');ce.add_argument('--work',type=Path,required=True);ce.add_argument('--profiles',type=Path,required=True);ce.add_argument('--baseline',required=True);ce.add_argument('--out',type=Path,required=True);ce.add_argument('--deadline-seconds',type=int,default=1800);ce.add_argument('--reviewed-budgets',action='store_true',required=True);ce.add_argument('--isolated-lab',action='store_true',required=True)
    sb=sp.add_parser('sbom',help='Inventory resolved local Python dependencies and reviewed source bundles');sb.add_argument('--repo',type=Path,default=Path.cwd());sb.add_argument('--out',type=Path,required=True);sb.add_argument('--extra',action='append',default=[])
    va=sp.add_parser('vulnerability-scan',help='Run explicitly authorized installed-environment pip-audit scan');va.add_argument('--out',type=Path,required=True);va.add_argument('--allow-network',action='store_true',required=True);va.add_argument('--timeout',type=int,default=120)
    sg=sp.add_parser('verify-signature',help='Verify detached Ed25519 manifest signature with independently pinned public key');sg.add_argument('--source',type=Path,required=True);sg.add_argument('--manifest',type=Path,required=True);sg.add_argument('--signature',type=Path,required=True);sg.add_argument('--public-key',type=Path,required=True);sg.add_argument('--trusted-key-sha256',required=True)

    vr=sp.add_parser('verify-release',help='Read-only verification of reviewed source and expected manifest digest');vr.add_argument('--source',type=Path,required=True);vr.add_argument('--manifest',type=Path,required=True);vr.add_argument('--expected',required=True)
    for name in ('backup','restore'):
        op=sp.add_parser(name);op.add_argument('--source',type=Path,required=True);op.add_argument('--destination',type=Path,required=True);op.add_argument('--domain',choices=['agent','knowledge'],required=True)
        if name=='restore':op.add_argument('--expected-sha256',required=True);op.add_argument('--offline-reviewed',action='store_true',required=True)
    a=sp.add_parser('acquire'); a.add_argument('--lock',type=Path,default=Path('config/upstream.lock.json')); a.add_argument('--root',type=Path,default=Path('upstream')); a.add_argument('--report',type=Path,default=Path('state/source-report.json')); a.add_argument('--fetch',action='store_true')
    c=sp.add_parser('render-lab'); c.add_argument('--root',type=Path,required=True); c.add_argument('--manifest',type=Path,required=True); c.add_argument('--state',type=Path,required=True); c.add_argument('--context',type=int,default=8192)
    f=sp.add_parser('preflight'); f.add_argument('--gpu',required=True); f.add_argument('--ram-mib',type=int,required=True); f.add_argument('--vram-mib',type=int,required=True); f.add_argument('--commit-mib',type=int,required=True)
    t=sp.add_parser('probe'); t.add_argument('--port',type=int,default=8091); t.add_argument('--allow-generation',action='store_true'); t.add_argument('--report',type=Path,default=Path('state/probe.json'))
    q=sp.add_parser('token-parity'); q.add_argument('--port',type=int,default=8101); q.add_argument('--isolated-lab',action='store_true',required=True); q.add_argument('--report',type=Path,default=Path('state/parity.json'))
    v=sp.add_parser('assess'); v.add_argument('--profile',type=Path,required=True); v.add_argument('--evidence',type=Path,required=True)
    k=sp.add_parser('rank'); k.add_argument('--pairs',type=Path,required=True,help='JSON list of {profile,evidence} path pairs')
    r=sp.add_parser('register'); r.add_argument('--registry',type=Path,required=True); r.add_argument('--kind',choices=['models','runtimes','profiles','evidence'],required=True); r.add_argument('--record',type=Path,required=True); r.add_argument('--artifacts',type=Path)
    cal=sp.add_parser('calibration-plan'); cal.add_argument('--profiles',type=Path,required=True); cal.add_argument('--baseline',required=True)
    st=sp.add_parser('ledger-status'); st.add_argument('--db',type=Path,required=True)
    op=sp.add_parser('ledger-operation');op.add_argument('--db',type=Path,required=True);op.add_argument('--operation',required=True)
    mc=sp.add_parser('m3-catalog')
    mv=sp.add_parser('m3-verify'); mv.add_argument('--candidate',choices=CATALOG,required=True); mv.add_argument('--root',type=Path,required=True)
    mp=sp.add_parser('m3-plan'); mp.add_argument('--candidate',choices=CATALOG,required=True); mp.add_argument('--stage',choices=['baseline','cache','cpu-share','io','lazy','kv','context','speculation'],default='baseline'); mp.add_argument('--cache-cap-mib',type=int,default=0); mp.add_argument('--anchor',type=Path); mp.add_argument('--anchor-result-hash')
    ms=sp.add_parser('m3-assess'); ms.add_argument('--profile',type=Path,required=True); ms.add_argument('--run',type=Path,required=True); ms.add_argument('--suite',type=Path,required=True)
    mx=sp.add_parser('m3-compare'); mx.add_argument('--worker-profile',type=Path,required=True); mx.add_argument('--worker-run',type=Path,required=True); mx.add_argument('--architect-profile',type=Path,required=True); mx.add_argument('--architect-run',type=Path,required=True); mx.add_argument('--suite',type=Path,required=True)
    mr=sp.add_parser('m3-rank'); mr.add_argument('--pairs',type=Path,required=True); mr.add_argument('--suite',type=Path,required=True); mr.add_argument('--axis',choices=['runtime','runtime_bundle','context','cache_mib','cpu_share','kv','io','lazy','quantization'],required=True); mr.add_argument('--registry',type=Path)
    mb=sp.add_parser('m3-verify-bundle'); mb.add_argument('--profile',type=Path,required=True); mb.add_argument('--run',type=Path,required=True); mb.add_argument('--suite',type=Path,required=True); mb.add_argument('--bundle',type=Path,required=True); mb.add_argument('--root',type=Path,required=True)
    mi=sp.add_parser('m3-verify-profile'); mi.add_argument('--candidate',choices=CATALOG,required=True); mi.add_argument('--profile',type=Path,required=True); mi.add_argument('--registry',type=Path,required=True); mi.add_argument('--model-root',type=Path,required=True); mi.add_argument('--runtime-root',type=Path,required=True)
    mf=sp.add_parser('fetch-model'); mf.add_argument('--candidate',choices=['worker','qwen-coder-1.5b',*CATALOG],required=True); mf.add_argument('--root',type=Path,required=True); mf.add_argument('--download',action='store_true')
    lh=sp.add_parser('lab-host'); lh.add_argument('--gpu',required=True); lh.add_argument('--path',type=Path,default=Path.cwd())
    lp=sp.add_parser('lab-profile'); lp.add_argument('--manifest',type=Path,required=True); lp.add_argument('--host-hash',required=True); lp.add_argument('--peaks',type=Path,required=True); lp.add_argument('--context',type=int,default=8192); lp.add_argument('--output',type=int,default=1024); lp.add_argument('--candidate',choices=CATALOG); lp.add_argument('--settings',type=Path); lp.add_argument('--out',type=Path,required=True)
    ls=sp.add_parser('serve-lab'); ls.add_argument('--manifest',type=Path,required=True); ls.add_argument('--profile',type=Path,required=True); ls.add_argument('--root',type=Path,required=True); ls.add_argument('--state',type=Path,required=True); ls.add_argument('--gpu',required=True); ls.add_argument('--context',type=int,default=8192); ls.add_argument('--candidate',choices=CATALOG); ls.add_argument('--settings',type=Path); ls.add_argument('--isolated-lab',action='store_true',required=True); ls.add_argument('--reviewed-upstream',action='store_true',required=True); ls.add_argument('--client-compat',choices=['zcode'],default=None)
    lb=sp.add_parser('lab-bench',aliases=['benchmark']); lb.add_argument('--port',type=int,default=8090); lb.add_argument('--alias',choices=['local-worker','local-architect'],default='local-worker'); lb.add_argument('--prompts',type=int,default=30); lb.add_argument('--tools',type=int,default=100); lb.add_argument('--report',type=Path,required=True); lb.add_argument('--isolated-lab',action='store_true',required=True)
    md=sp.add_parser('serve-dual-lab'); md.add_argument('--root',type=Path,required=True); md.add_argument('--spec',type=Path,required=True); md.add_argument('--state',type=Path,required=True); md.add_argument('--gpu',required=True); md.add_argument('--isolated-lab',action='store_true',required=True); md.add_argument('--reviewed-upstream',action='store_true',required=True); md.add_argument('--reviewed-single-model-trials',action='store_true',required=True)
    ma=sp.add_parser('m4-export-agents'); ma.add_argument('--bindings',type=Path,required=True); ma.add_argument('--tools',type=Path,required=True); ma.add_argument('--out',type=Path,required=True)
    mw=sp.add_parser('m4-next'); mw.add_argument('--kind',choices=['routine','complex','routine-worker','complex-worker'],required=True); mw.add_argument('--history',type=Path,required=True); mw.add_argument('--architect-available',action='store_true')
    mb4=sp.add_parser('m4-probe'); mb4.add_argument('--port',type=int,default=8090); mb4.add_argument('--report',type=Path,required=True); mb4.add_argument('--isolated-lab',action='store_true',required=True)
    sec=sp.add_parser('m5-security'); sec.add_argument('--port',type=int,default=8090); sec.add_argument('--dual',action='store_true'); sec.add_argument('--report',type=Path,required=True); sec.add_argument('--isolated-lab',action='store_true',required=True)
    so=sp.add_parser('m5-soak'); so.add_argument('--port',type=int,default=8090); so.add_argument('--dual',action='store_true'); so.add_argument('--duration',type=int,default=28800); so.add_argument('--interval',type=int,default=10); so.add_argument('--plan-id',required=True); so.add_argument('--host-hash',required=True); so.add_argument('--report',type=Path,required=True); so.add_argument('--isolated-lab',action='store_true',required=True)
    inv=sp.add_parser('m5-inventory'); inv.add_argument('--source',type=Path,required=True); inv.add_argument('--out',type=Path,required=True)
    stage=sp.add_parser('m5-stage'); stage.add_argument('--store',type=Path,required=True); stage.add_argument('--source',type=Path,required=True); stage.add_argument('--manifest',type=Path,required=True); stage.add_argument('--expected',required=True)
    for command in ('m5-select','m5-rollback','m5-release-status'):
        sub=sp.add_parser(command);sub.add_argument('--store',type=Path,required=True)
        if command!='m5-release-status':sub.add_argument('--expected-current',required=True,help='exact digest or NONE for initial selection');sub.add_argument('--offline',action='store_true',required=True)
        if command=='m5-select':sub.add_argument('--release-id',required=True)
    accept=sp.add_parser('m5-assess'); accept.add_argument('--root',type=Path,required=True); accept.add_argument('--record',type=Path,required=True)
    imp=sp.add_parser('m6-import');imp.add_argument('--archive',type=Path,required=True);imp.add_argument('--catalog',type=Path,default=Path('config/upstream-snapshots.json'));imp.add_argument('--destination',type=Path,required=True);imp.add_argument('--snapshot',action='append',required=True);imp.add_argument('--report',type=Path,required=True)
    chk=sp.add_parser('m6-check');chk.add_argument('--root',type=Path,required=True);chk.add_argument('--catalog',type=Path,default=Path('config/upstream-snapshots.json'));chk.add_argument('--snapshot',action='append',required=True)
    restore=sp.add_parser('m6-restore');restore.add_argument('--archive',type=Path,required=True);restore.add_argument('--supplement',type=Path,required=True);restore.add_argument('--catalog',type=Path,default=Path('config/upstream-snapshots.json'));restore.add_argument('--restored-catalog',type=Path,default=Path('config/upstream-restored.json'));restore.add_argument('--destination',type=Path,required=True);restore.add_argument('--snapshot',action='append',required=True);restore.add_argument('--report',type=Path,required=True)
    from .native_build import RUNTIMES
    nb=sp.add_parser('m6-native-build');nb.add_argument('--root',type=Path,required=True);nb.add_argument('--catalog',type=Path,default=Path('config/upstream-restored.json'));nb.add_argument('--candidate',choices=RUNTIMES,required=True);nb.add_argument('--work',type=Path,required=True);nb.add_argument('--backend',choices=['cpu','cuda'],default='cpu');nb.add_argument('--jobs',type=int,default=2);nb.add_argument('--configure-only',action='store_true');nb.add_argument('--allow-go-download',action='store_true');nb.add_argument('--reviewed-upstream',action='store_true',required=True)
    cp=sp.add_parser('m6-context-probe');cp.add_argument('--fixture',type=Path,required=True);cp.add_argument('--port',type=int,default=8090);cp.add_argument('--plan-id',required=True);cp.add_argument('--host-hash',required=True);cp.add_argument('--report',type=Path,required=True);cp.add_argument('--isolated-lab',action='store_true',required=True)
    par=sp.add_parser('native-parallel-probe');par.add_argument('--port',type=int,required=True);par.add_argument('--alias',choices=['local-worker','local-architect'],default='local-worker');par.add_argument('--prompts',type=Path,required=True);par.add_argument('--report',type=Path,required=True);par.add_argument('--isolated-lab',action='store_true',required=True);par.add_argument('--reviewed-budgets',action='store_true',required=True)
    args=p.parse_args(argv)
    try:
        if args.cmd=='telemetry':
            from .hardware import telemetry
            result=telemetry(args.path)
            if args.pid is not None:
                from .wddm import process_counters
                result['process_gpu_counters']=process_counters(args.pid)
        elif args.cmd in ('resources','profile-runtime'):
            from .resource_profile import collect,profile_runtime,write_report
            if args.cmd=='resources':
                count=args.samples if args.samples is not None else (60 if args.watch else 1)
                def progress(i,row):
                    print(f"ALIE resource sample {i}/{count}: RSS sum={row['tree_rss_sum_bytes']} bytes, available RAM={row['system_ram_available_bytes']} bytes",file=sys.stderr,flush=True)
                result=collect(args.pid,path=args.path,count=count,interval=args.interval,gpu=args.gpu,process_gpu=args.process_gpu,label=args.label,allow_partial=True,on_sample=progress if args.watch else None)
            else:
                result=profile_runtime(args.work,count=args.samples,interval=args.interval,gpu=args.gpu,process_gpu=args.process_gpu,label=args.workload)
            if args.out:write_report(args.out,result)
            print(json.dumps(result,indent=2));return 0 if result['collection_complete'] else 1
        elif args.cmd=='profile-software':
            from .phase1_audit import run
            from .resource_profile import write_report
            result=run(args.records,args.repeats);write_report(args.out,result)
        elif args.cmd=='native-memory-report':
            from .native_memory_report import import_report
            from .resource_profile import write_report
            result=import_report(args.log);write_report(args.out,result)
        elif args.cmd=='disk-usage':
            from .resource_profile import disk_inventory
            result=disk_inventory(args.path)
        elif args.cmd=='hardware-profiles':
            from .hardware import snapshot
            from .hardware_profiles import capability_report
            result=capability_report(snapshot(args.path))
        elif args.cmd=='estimate-memory':
            from .model_memory import metadata,estimate
            result=estimate(metadata(args.model,include_tensors=args.tensor_inventory or args.gpu_layers is not None),args.context,args.kv,gpu_layers=args.gpu_layers)
        elif args.cmd=='models':
            from .model_fetch import model_record
            result={'candidates':{n:model_record(n) for n in ('worker','qwen-coder-1.5b',*CATALOG)},'production_approved':False,'installed_status_verified':False}
        elif args.cmd=='setup-plan':
            from .install_plan import plan_setup
            result=plan_setup(args.work,args.architect,offline=args.offline,repo=args.repo,native_bundle=args.native_bundle,native_bundle_digest=args.native_bundle_digest,**({'worker_model':args.worker_model} if args.worker_model!='worker' else {}))
        elif args.cmd=='backup-set':
            from .backup_set import create_set
            from .knowledge_cli import read_json_bounded
            result=create_set(args.destination,read_json_bounded(args.entries,32768),offline_reviewed=args.offline_reviewed)
        elif args.cmd=='verify-backup-set':
            from .backup_set import verify_set
            result=verify_set(args.source,args.expected)
        elif args.cmd=='restore-set':
            from .backup_set import restore_set
            result=restore_set(args.source,args.destination,args.expected,offline_reviewed=args.offline_reviewed)
        elif args.cmd=='backup-installation':
            from .installation_backup import backup_installation
            from .knowledge_cli import read_json_bounded
            result=backup_installation(args.work,args.destination,read_json_bounded(args.entries,32768),offline_reviewed=args.offline_reviewed,profile=args.profile,worker_settings=args.worker_settings)
        elif args.cmd=='verify-installation-backup':
            from .installation_backup import verify_installation
            result=verify_installation(args.source,args.expected)
        elif args.cmd=='restore-installation':
            from .installation_backup import restore_installation
            result=restore_installation(args.source,args.destination,args.expected,offline_reviewed=args.offline_reviewed)
        elif args.cmd=='migrate-copy':
            from .migrations import migrate_copy
            result=migrate_copy(args.source,args.destination,args.domain,offline_reviewed=args.offline_reviewed)
        elif args.cmd=='export-native-bundle':
            from .native_bundle import export_bundle
            result=export_bundle(args.repo,args.work,args.destination,offline_reviewed=args.offline_reviewed)
        elif args.cmd=='setup':
            from .install import install
            result=install(args.repo,args.work,args.architect,jobs=args.jobs,offline=args.offline,native_bundle=args.native_bundle,native_bundle_digest=args.native_bundle_digest,**({'worker_model':args.worker_model} if args.worker_model!='worker' else {}))
        elif args.cmd=='start':
            if args.detached:
                from .lifecycle_supervisor import start_detached
                result=start_detached(args.work,args.peaks,args.context,profile=args.profile,settings=args.worker_settings,wait_seconds=args.wait_seconds,**({'client_compat':args.client_compat} if args.client_compat else {}),**({'enable_web_rag':True} if args.enable_web_rag else {}))
                print(json.dumps(result,indent=2));return 0 if result['state']=='controller_present' else 1
            from .install import launch_worker
            launch_worker(args.work,args.peaks,args.context,managed=True,reviewed_profile=args.profile,worker_settings=args.worker_settings,client_compat=args.client_compat,enable_web_rag=args.enable_web_rag,reuse_client_key=args.reuse_client_key);return 0
        elif args.cmd=='restart':
            from .lifecycle_supervisor import restart
            result=restart(args.work,args.run_id,args.peaks,args.context,profile=args.profile,settings=args.worker_settings,wait_seconds=args.wait_seconds,**({'client_compat':args.client_compat} if args.client_compat else {}))
            print(json.dumps(result,indent=2));return 0 if result['state']=='controller_present' else 1
        elif args.cmd=='status':
            from .lifecycle import status
            result=status(args.work)
        elif args.cmd=='stop':
            from .lifecycle import request_stop
            result=request_stop(args.work,wait_seconds=args.wait_seconds);print(json.dumps(result,indent=2));return 0 if result['state']=='stopped' else 1
        elif args.cmd=='retirement-plan':
            from .runtime_retirement import retirement_plan
            result=retirement_plan(args.work)
        elif args.cmd in ('retire-runtime','restore-retired-runtime'):
            from .runtime_retirement import change_retirement
            result=change_retirement(args.work,args.expected,offline_reviewed=args.offline_reviewed,restore=args.cmd=='restore-retired-runtime')
        elif args.cmd=='reconcile-runtime':
            from .lifecycle import reconcile
            result=reconcile(args.work,args.run_id,containment_reviewed=args.containment_reviewed)
        elif args.cmd=='calibration-profiles':
            from .calibration import installed_profiles
            from .knowledge_cli import read_json_bounded
            from .common import reject_link
            for part in (args.out.absolute(),*args.out.absolute().parents):reject_link(part)
            if args.out.exists():raise ContractError('profile output already exists')
            result=installed_profiles(args.work,read_json_bounded(args.ceilings,16384),args.context,args.output_tokens)
            atomic_write(args.out,canonical(result['profiles']))
        elif args.cmd=='select-context':
            from .context_selection import installed_choice
            from .knowledge_cli import read_json_bounded
            raw=read_json_bounded(args.profiles)
            settings=None
            if isinstance(raw,dict):
                from .profiles import exact
                exact(raw,('profiles','baseline','worker_settings'));settings=raw['worker_settings'];raw=raw['profiles']
            result=installed_choice(args.work,raw,args.input_tokens,args.output_tokens,overhead=args.overhead_tokens,settings=settings)
        elif args.cmd=='worker-tuning-candidates':
            from .worker_tuning import candidates
            from .knowledge_cli import read_json_bounded
            opts={'light':True} if args.light else {}
            if args.anchor:opts['anchor_settings']=read_json_bounded(args.anchor,16384)
            result={'recipes':[{'id':digest(r),'settings':r} for r in candidates(args.logical_cpus,args.axis,**opts)],'runtime_start_authorized':False,'production_approved':False}
        elif args.cmd=='worker-tuning-plan':
            from .worker_tuning import make_plan
            from .install import installed_manifest,target_gpu
            from .lab_monitor import fingerprint
            from .common import safe_relative,reject_link
            from .knowledge_cli import read_json_bounded
            for part in (args.out.absolute(),*args.out.absolute().parents):reject_link(part)
            if args.out.exists():raise ContractError('plan output already exists')
            work=args.work.absolute()
            from .runtime_retirement import require_active_installation
            require_active_installation(work)
            if safe_relative(work,'bootstrap.pending').exists():raise ContractError('installation incomplete')
            receipt=read_json_bounded(safe_relative(work,'install.json'))
            if receipt.get('status')!='installed_unqualified' or receipt.get('production_approved') is not False or receipt.get('runtime_start_authorized') is not False:raise ContractError('valid unqualified install receipt required')
            manifest=installed_manifest(work,'worker',receipt)
            from .hardware_profiles import light_manifest
            host,gpu=target_gpu(work,light=True) if light_manifest(manifest) else target_gpu(work)
            if light_manifest(manifest) and receipt.get('gpu_uuid')!=gpu:raise ContractError('light installation GPU identity changed; rerun setup')
            result=make_plan(manifest,fingerprint(host,gpu),host['logical_cpus'],args.axis,read_json_bounded(args.ceilings,65536),args.output_tokens,context=args.context,anchor_settings=read_json_bounded(args.anchor,16384) if args.anchor else None)
            atomic_write(args.out,canonical(result))
        elif args.cmd=='calibrate':
            from .calibration import run_installed
            from .knowledge_cli import read_json_bounded
            raw=read_json_bounded(args.profiles)
            if isinstance(raw,dict):
                from .profiles import exact
                exact(raw,('profiles','baseline','worker_settings'))
                if raw['baseline']!=args.baseline:raise ContractError('calibration baseline mismatch')
                result=run_installed(args.work,raw['profiles'],args.baseline,args.out,args.deadline_seconds,worker_settings=raw['worker_settings'])
            else:result=run_installed(args.work,raw,args.baseline,args.out,args.deadline_seconds)
            print(json.dumps(result,indent=2));return 0 if result['completed'] else 1
        elif args.cmd=='sbom':
            from .supply_chain import inventory
            from .common import reject_link
            for part in (args.out.absolute(),*args.out.absolute().parents):reject_link(part)
            if args.out.exists():raise ContractError('SBOM output already exists')
            result=inventory(args.repo,args.extra);atomic_write(args.out,canonical(result))
        elif args.cmd=='vulnerability-scan':
            from .vulnerability_scan import scan
            result=scan(args.out,allow_network=args.allow_network,timeout=args.timeout)
            print(json.dumps(result,indent=2));return 0 if result['scan_complete'] and not result['findings'] else 1
        elif args.cmd=='verify-signature':
            from .supply_chain import verify_signed_release
            result=verify_signed_release(args.source,args.manifest,args.signature,args.public_key,args.trusted_key_sha256)
        elif args.cmd=='native-parallel-probe':
            from .parallel_probe import probe
            if args.report.exists():raise ContractError('report already exists')
            key=os.environ.get('ALIE_NATIVE_KEY') or getpass.getpass('Isolated native key: ')
            result=probe(args.port,key,args.alias,read_json(args.prompts));atomic_write(args.report,canonical(result))
        elif args.cmd=='m6-context-probe':
            from .context_probe import run
            if args.report.exists():raise ContractError('report already exists')
            key=os.environ.get('ALIE_LAB_KEY') or getpass.getpass('Lab client API key: ')
            result=run(args.port,key,read_json(args.fixture),args.plan_id,args.host_hash)
            atomic_write(args.report,canonical(result));print(json.dumps(result,indent=2));return 0 if result['passed'] else 1
        elif args.cmd=='m6-native-build':
            from .native_build import build_native
            result=build_native(args.root,read_json(args.catalog),args.candidate,args.work,args.backend,args.jobs,args.configure_only,args.allow_go_download)
            print(json.dumps(result,indent=2));return 0 if result['status']!='blocked' else 1
        elif args.cmd=='m6-restore':
            from .source_bundle import restore_bundle
            if args.report.exists():raise ContractError('source report already exists')
            result=restore_bundle(args.archive,args.supplement,args.destination,read_json(args.catalog),read_json(args.restored_catalog),args.snapshot)
            atomic_write(args.report,canonical(result))
        elif args.cmd=='m6-import':
            from .source_bundle import import_bundle
            if args.report.exists():raise ContractError('source report already exists')
            result=import_bundle(args.archive,args.destination,read_json(args.catalog),args.snapshot)
            atomic_write(args.report,canonical(result))
        elif args.cmd=='m6-check':
            from .source_bundle import verify_snapshot
            catalog=read_json(args.catalog)['snapshots']
            if not set(args.snapshot)<=set(catalog) or len(args.snapshot)!=len(set(args.snapshot)):raise ContractError('invalid source selection')
            result={'snapshots':[verify_snapshot(args.root/n,catalog[n]) for n in args.snapshot],'production_approved':False}
        elif args.cmd in ('m5-security','m5-soak'):
            from .m5_checks import run_security,run_soak
            if args.report.exists():raise ContractError('report already exists')
            key=os.environ.get('ALIE_LAB_KEY') or getpass.getpass('Lab client key: ')
            if args.cmd=='m5-security':
                result=run_security(args.port,key,args.dual);atomic_write(args.report,canonical(result))
            else:result=run_soak(args.port,key,args.report,args.plan_id,args.host_hash,args.duration,args.interval,args.dual)
            print(json.dumps({'completed':result['completed'],'report':str(args.report),'production_approved':False}));return 0 if result['completed'] else 1
        elif args.cmd=='m5-inventory':
            from .m5_release import inventory
            if args.out.exists():raise ContractError('manifest already exists')
            result=inventory(args.source);atomic_write(args.out,canonical(result));result={'release_id':digest(result),'production_approved':False}
        elif args.cmd in ('m5-stage','m5-select','m5-rollback','m5-release-status'):
            from .m5_release import ReleaseStore
            store=ReleaseStore(args.store,create=args.cmd=='m5-stage')
            if args.cmd=='m5-stage':result={'staged':store.stage(args.source,read_json(args.manifest),args.expected),'runtime_start_authorized':False}
            elif args.cmd=='m5-select':result=store.select(args.release_id,None if args.expected_current=='NONE' else args.expected_current)
            elif args.cmd=='m5-rollback':result=store.rollback(args.expected_current)
            else:result=store.status()
        elif args.cmd=='m5-assess':
            from .m5_acceptance import assess_release
            result=assess_release(args.root,read_json(args.record));print(json.dumps(result,indent=2));return 0 if result['review_eligible'] else 1
        elif args.cmd=='m4-probe':
            from .m4_probe import run as probe_dual
            key=os.environ.get('ALIE_LAB_KEY') or getpass.getpass('Dual lab client key: ')
            result=probe_dual(args.port,key)
            atomic_write(args.report,canonical(result));print(json.dumps(result,indent=2));return 0 if result['completed'] else 1
        elif args.cmd=='serve-dual-lab':
            import secrets
            from .m4_deploy import run_dual
            key='sk-alie-lab-'+secrets.token_urlsafe(32)
            print('One-time dual LAB key (keep private): '+key,flush=True)
            run_dual(args.root,read_json(args.spec),args.state,args.gpu,key);return 0
        elif args.cmd=='m4-export-agents':
            from .m4_workflow import render_agents
            result=render_agents(args.out,read_json(args.bindings),read_json(args.tools))
        elif args.cmd=='m4-next':
            from .m4_workflow import next_action
            result=next_action(args.kind,read_json(args.history),args.architect_available)
        elif args.cmd in ('lab-bench','benchmark'):
            from .lab_bench import benchmark
            key=os.environ.get('ALIE_LAB_KEY') or getpass.getpass('Lab client key: ')
            result=benchmark(args.port,key,args.alias,args.prompts,args.tools)
            atomic_write(args.report,canonical(result));print(json.dumps(result,indent=2));return 0 if result['completed'] else 1
        elif args.cmd=='fetch-model':
            from .model_fetch import fetch_model
            result=fetch_model(args.candidate,args.root,args.download)
        elif args.cmd=='lab-host':
            from .hardware import snapshot
            from .lab_monitor import fingerprint
            data=snapshot(args.path);result={'host_hash':fingerprint(data,args.gpu),'snapshot':data,'production_approved':False}
        elif args.cmd=='lab-profile':
            from .lab_deploy import trial_profile
            result=trial_profile(read_json(args.manifest),args.context,read_json(args.settings) if args.settings else None,args.candidate,args.host_hash,read_json(args.peaks),args.output)
            if args.out.exists():raise ContractError('profile output already exists')
            atomic_write(args.out,canonical(result))
        elif args.cmd=='serve-lab':
            import secrets
            from .lab_deploy import run_windows
            key='sk-alie-lab-'+secrets.token_urlsafe(32)
            print('One-time LAB client key (keep private): '+key,flush=True)
            run_windows(args.root,read_json(args.manifest),args.state,read_json(args.profile),args.gpu,key,args.context,read_json(args.settings) if args.settings else None,args.candidate,client_compat=args.client_compat)
            return 0
        elif args.cmd=='m3-catalog':
            from .architect import candidate
            result={'candidates':{k:candidate(k) for k in CATALOG},'production_approved':False}
        elif args.cmd=='m3-verify':
            from .architect import verify_candidate
            result=verify_candidate(args.candidate,args.root)
        elif args.cmd=='m3-plan':
            from .architect import tuning_plan
            result=tuning_plan(args.candidate,args.stage,args.cache_cap_mib,read_json(args.anchor) if args.anchor else None,args.anchor_result_hash)
        elif args.cmd=='m3-assess':
            from .profiles import Profile
            from .m3_evidence import run_result,suite
            data=read_json(args.suite); result=run_result(Profile.parse(read_json(args.profile)),read_json(args.run),suite(data),digest(data)); result['production_approved']=False
        elif args.cmd=='m3-compare':
            from .profiles import Profile
            from .m3_evidence import compare
            result=compare(Profile.parse(read_json(args.worker_profile)),read_json(args.worker_run),Profile.parse(read_json(args.architect_profile)),read_json(args.architect_run),read_json(args.suite))
        elif args.cmd=='m3-rank':
            from .profiles import Profile
            from .m3_evidence import rank_trials
            from .registry import Registry
            result=rank_trials([(Profile.parse(read_json(Path(x['profile']))),read_json(Path(x['run']))) for x in read_json(args.pairs)],read_json(args.suite),args.axis,Registry(args.registry) if args.registry else None)
        elif args.cmd=='m3-verify-bundle':
            from .profiles import Profile
            from .m3_bundle import verify_bundle
            result=verify_bundle(Profile.parse(read_json(args.profile)),read_json(args.run),read_json(args.suite),read_json(args.bundle),args.root)
        elif args.cmd=='m3-verify-profile':
            from .profiles import Profile
            from .m3_bundle import verify_registered_architect
            from .registry import Registry
            result=verify_registered_architect(Registry(args.registry),Profile.parse(read_json(args.profile)),args.candidate,args.model_root,args.runtime_root)
        elif args.cmd=='calibration-plan':
            from .calibration import plan
            result=plan(read_json(args.profiles),args.baseline)
        elif args.cmd=='assess':
            from .profiles import Profile,assess
            result=assess(Profile.parse(read_json(args.profile)),read_json(args.evidence))
        elif args.cmd=='rank':
            from .profiles import Profile,rank
            result=rank([(Profile.parse(read_json(Path(x['profile']))),read_json(Path(x['evidence']))) for x in read_json(args.pairs)])
        elif args.cmd=='register':
            from .registry import Registry
            reg=Registry(args.registry); data=read_json(args.record)
            if args.kind=='profiles': result={'id':reg.add_profile(data)}
            elif args.kind=='evidence': result=reg.add_evidence(data)
            else:
                if args.artifacts is None: raise ContractError('artifact root required')
                result={'id':reg.add_manifest(args.kind,data,args.artifacts)}
        elif args.cmd=='ledger-operation':
            from .ledger import Ledger
            if not args.db.is_file():raise ContractError('ledger does not exist')
            result={'request':Ledger.open_existing(args.db).operation_status(args.operation),'production_approved':False}
        elif args.cmd=='ledger-status':
            from .ledger import Ledger
            if not args.db.is_file():raise ContractError('ledger does not exist')
            result={'status':Ledger.open_existing(args.db).status(),'production_approved':False}
        elif args.cmd=='doctor':
            from .hardware import snapshot
            if args.work:
                from .operations import doctor
                result=doctor(args.work,args.full_hashes);print(json.dumps(result,indent=2));return 0 if result.get('installation_checks_passed') else 1
            result=snapshot(args.path)
        elif args.cmd=='verify-release':
            from .m5_release import verify_clean
            from .common import reject_link
            manifest=args.manifest.absolute()
            for part in (manifest,*manifest.parents):reject_link(part)
            if not manifest.is_file() or manifest.stat().st_nlink!=1 or manifest.stat().st_size>1024**2:raise ContractError('missing or oversized release manifest')
            m=read_json(manifest)
            verified=verify_clean(args.source,m,args.expected)
            result={'schema':1,'verified':True,'release_id':verified,'files':len(m['files']),'production_approved':False,'runtime_start_authorized':False}
        elif args.cmd=='version':
            from . import __version__
            result={'version':__version__,'production_approved':False}
        elif args.cmd in ('backup','restore'):
            from .state_backup import snapshot_state
            if args.cmd=='restore':
                from .common import require_sha,sha256_file
                from .db_scope import check_path
                check_path(args.source)
                if sha256_file(args.source)!=require_sha(args.expected_sha256):raise ContractError('backup hash mismatch')
                if any(Path(str(args.source)+suffix).exists() for suffix in ('-wal','-shm','-journal')):raise ContractError('restore source has database sidecars; use an offline snapshot')
            result=snapshot_state(args.source,args.destination,args.domain)
        elif args.cmd=='acquire':
            from .acquire import inspect
            deps=read_json(args.lock)['dependencies']; rows=[]
            for dep in deps:
                try: rows.append(inspect(dep,args.root,args.fetch))
                except ContractError as e: rows.append({'id':dep['id'],'status':'blocked','reason':str(e)})
            result={'schema':1,'dependencies':rows,'build_verified':False}; atomic_write(args.report,canonical(result)); print(json.dumps(result,indent=2)); return 1 if any(r['status']=='blocked' for r in rows) else 0
        elif args.cmd=='render-lab':
            from .configure import render
            result=render(args.root,read_json(args.manifest),args.state,args.context)
            print('LAB ONLY. Save these one-time credentials privately; do not share the admin key.')
        elif args.cmd=='preflight':
            from .hardware import snapshot,preflight,MIB
            result=preflight(snapshot(Path.cwd()),args.gpu,args.ram_mib*MIB,args.vram_mib*MIB,args.commit_mib*MIB)
        elif args.cmd=='token-parity':
            from .probe import local_client
            from .parity import parity
            key=os.environ.get('ALIE_NATIVE_KEY') or getpass.getpass('Native baseline key: ')
            with local_client(args.port,key) as client: result=parity(client)
            atomic_write(args.report,canonical(result)); print(json.dumps(result,indent=2)); return 0 if all(c['passed'] for c in result['checks']) else 1
        else:
            from .probe import local_client,run
            key=os.environ.get('ALIE_LAB_KEY') or getpass.getpass('Lab client API key: ')
            with local_client(args.port,key) as client: result=run(client,args.allow_generation)
            atomic_write(args.report,canonical(result)); print(json.dumps(result,indent=2)); return 0 if all(c['passed'] for c in result['checks']) else 1
        print(json.dumps(result,indent=2)); return 0
    except (ContractError,ValueError,OSError,KeyError,TypeError,sqlite3.Error) as e:
        print(f'ALIE refused operation: {e if isinstance(e,ContractError) else type(e).__name__}',file=sys.stderr); return 1

if __name__=='__main__': raise SystemExit(main())
