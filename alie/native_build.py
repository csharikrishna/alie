"""Build supplied, hash-verified upstream snapshots without a Git checkout.
Each run gets an isolated source copy, a build directory and a truthful receipt.
No automatic dependency downloads, model execution or promotion.
"""
from pathlib import Path
import os, platform, re, shutil, subprocess, time
from .common import ContractError, atomic_write, canonical, digest, sha256_file, reject_link
from .source_bundle import verify_snapshot
from .profiles import integer

RUNTIMES = {
    'llama.cpp-pinned': ('1579b02545274244eb159d204218d8dfab37baf0', 'llama-server'),
    'llama.cpp-current': ('e985837fb173deda811150be0f003d585c950504', 'llama-server'),
    'Betelgeuse': ('957ba270805487823396c59ea4e09339bb4680b5', 'bel-server'),
    'tandem.cpp': ('6bf15136c20b06490b2b4073669fcb0521132b56', 'llama-server'),
    'llama-swap-pinned': ('d7950a921be6863eb08fafd93bc9b410a1cdfa0e', 'llama-swap'),
}

# Actual names from the supplied CMake source, not from marketing names.
def cmake_commands(name, source, build, backend, jobs, configure_only=False, *, cuda_arch=86):
    if cuda_arch not in (75,86) or type(cuda_arch) is not int:raise ContractError('unsupported CUDA build architecture')
    if name not in RUNTIMES or name=='llama-swap-pinned' or backend not in ('cpu','cuda'):
        raise ContractError('invalid native build selection')
    integer(jobs,1,8)
    if backend=='cuda' and platform.system()!='Windows':
        raise ContractError('CUDA candidate requires native Windows lab')
    configure=['cmake','-S',str(source),'-B',str(build),'-DCMAKE_BUILD_TYPE=Release',
               '-DGGML_NATIVE=OFF','-DGGML_CUDA='+('ON' if backend=='cuda' else 'OFF'),
               '-DLLAMA_BUILD_SERVER=ON','-DLLAMA_BUILD_TOOLS=ON','-DLLAMA_BUILD_COMMON=ON',
               '-DLLAMA_BUILD_EXAMPLES=OFF','-DLLAMA_BUILD_TESTS=ON','-DLLAMA_BUILD_APP=OFF',
               '-DLLAMA_BUILD_UI=OFF','-DFETCHCONTENT_FULLY_DISCONNECTED=ON']
    if backend=='cuda':configure+=[f'-DCMAKE_CUDA_ARCHITECTURES={cuda_arch}']
    if name=='Betelgeuse':configure+=['-DLLAMA_BUILD_INKLING2_ENGINE=OFF']
    # Betelgeuse CMake calls the target llama-server but emits bel-server.
    return [configure] if configure_only else [configure,['cmake','--build',str(build),'--config','Release','--target','llama-server','-j',str(jobs)]]


def go_version(text):
    m=re.search(r'\bgo(\d+)\.(\d+)(?:\.(\d+))?\b',text)
    if not m:raise ContractError('Go version not recognized')
    return tuple(int(v or 0) for v in m.groups())


def go_required(source):
    m=re.search(r'^go\s+(\d+\.\d+(?:\.\d+)?)\s*$',(source/'go.mod').read_text(),re.M)
    if not m:raise ContractError('Go module version missing')
    return go_version('go'+m.group(1))


def stage_cuda_libraries(output, compiler):
    """Stage only the three CUDA runtime library families linked by this upstream.
    The Windows job intentionally strips PATH. Use the compiler's toolkit, never
    a DLL discovered elsewhere on PATH. Local hashes do not certify publisher trust.
    """
    compiler=Path(compiler).resolve(); output=Path(output)
    if compiler.name.lower()!='nvcc.exe' or not compiler.is_file():raise ContractError('invalid CUDA compiler path')
    base=compiler.parent
    dirs=[base,base/'x64'] if base.name.lower()!='x64' else [base,base.parent]
    result=[]
    for family in ('cudart64_', 'cublas64_', 'cublaslt64_'):
        matches={p.resolve() for d in dirs if d.is_dir() for p in d.iterdir() if p.is_file() and re.fullmatch(re.escape(family)+r'\d+\.dll',p.name,re.I)}
        if len(matches)!=1:raise ContractError('missing or ambiguous CUDA runtime DLL: '+family)
        p=matches.pop();target=output/p.name
        if target.exists():
            if sha256_file(p)!=sha256_file(target):raise ContractError('conflicting CUDA runtime DLL')
        else:shutil.copyfile(p,target)
        result.append(target)
    return result


def cuda_compiler(cache):
    m=re.search(r'^CMAKE_CUDA_COMPILER:[^=]+=(.+)$',Path(cache).read_text(errors='replace'),re.M)
    if m and Path(m.group(1).strip()).is_file():return Path(m.group(1).strip())
    # Visual Studio generators can omit the compiler cache entry. Refuse an
    # ambiguous PATH/toolkit pairing rather than copy DLLs from a different SDK.
    path=shutil.which('nvcc');sdk=os.environ.get('CUDA_PATH')
    if not path or not sdk or not Path(path).resolve().is_relative_to(Path(sdk).resolve()):raise ContractError('cannot identify CUDA compiler toolkit')
    return Path(path)


def build_native(root, catalog, name, work, backend='cpu', jobs=2, configure_only=False, allow_go_download=False, *, cuda_arch=86):
    if type(cuda_arch) is not int or cuda_arch not in (75,86):raise ContractError('unsupported CUDA build architecture')
    if name not in RUNTIMES or catalog.get('schema')!=1:raise ContractError('unknown source candidate')
    if backend not in ('cpu','cuda'):raise ContractError('unsupported backend')
    integer(jobs,1,8)
    root=Path(root).absolute();work=Path(work).absolute()
    for path in (root,work):
        for part in (path,*path.parents):reject_link(part)
    root=root.resolve();work=work.resolve()
    if work.exists() or work.is_relative_to(root) or root.is_relative_to(work):raise ContractError('build workspace must be new and outside reviewed source')
    record=catalog['snapshots'][name]
    if record['commit']!=RUNTIMES[name][0] or record['name']!=name:raise ContractError('candidate pin mismatch')
    verified=verify_snapshot(root/name,record)
    missing=[x for x in verified['known_missing'] if not x.endswith('(standalone ggml build)')]
    if missing:raise ContractError('required source missing: '+', '.join(missing))
    work.mkdir(parents=True,exist_ok=False)
    report={'schema':1,'candidate':name,'source':verified,'backend':backend,'platform':platform.system(),'machine':platform.machine(),'jobs':jobs,'steps':[],'build_completed':False,'configure_completed':False,'artifacts':[],'production_approved':False,'runtime_start_authorized':False,'status':'running'}
    if backend=='cuda':report['cuda_arch']=cuda_arch
    receipt=work/'build-receipt.json'
    def save():atomic_write(receipt,canonical(report))
    save()
    env=dict(os.environ)
    # No implicit Go toolchain upgrades. Dependency fetching must be explicit.
    env['GOTOOLCHAIN']='local';env['CGO_ENABLED']='0'
    env.update(GOENV='off',GOWORK='off',GOFLAGS='',GOPRIVATE='',GONOPROXY='none',GONOSUMDB='none',GOSUMDB='sum.golang.org' if allow_go_download else 'off',GOPROXY='https://proxy.golang.org' if allow_go_download else 'off')
    def step(label, argv, cwd):
        start=time.monotonic();log=work/(label+'.txt')
        if not shutil.which(argv[0]):raise ContractError('tool unavailable: '+argv[0])
        with log.open('wb') as f:
            code=subprocess.run(argv,cwd=cwd,env=env,stdout=f,stderr=subprocess.STDOUT,check=False).returncode
        report['steps'].append({'name':label,'argv':argv,'exit_code':code,'elapsed_s':round(time.monotonic()-start,3),'log_sha256':sha256_file(log)});save()
        if code:raise ContractError(label+' failed; inspect '+log.name)
        return log
    try:
        src=work/'source';shutil.copytree(root/name,src)
        # Revalidate the isolated bytes before executing upstream build scripts.
        verify_snapshot(src,record)
        if name=='llama-swap-pinned':
            if backend!='cpu':raise ContractError('swap is a CPU service; select cpu')
            log=step('go-version',['go','version'],work)
            if go_version(log.read_text())<go_required(src):raise ContractError('installed Go below go.mod minimum')
            report['configure_completed']=True;save()
            if not configure_only:
                # Upstream !embed_ui / !embed_src implementations permit headless build.
                out=work/('llama-swap.exe' if os.name=='nt' else 'llama-swap')
                step('build',['go','build','-mod=readonly','-trimpath','-o',str(out),'.'],src)
                report['artifacts']=[{'path':out.name,'bytes':out.stat().st_size,'sha256':sha256_file(out)}]
        else:
            if backend=='cuda':step('nvcc-version',['nvcc','--version'],work)
            step('cmake-version',['cmake','--version'],work)
            commands=cmake_commands(name,src,work/'build',backend,jobs,configure_only,**({'cuda_arch':cuda_arch} if cuda_arch!=86 else {}))
            step('configure',commands[0],work);report['configure_completed']=True;save()
            if not configure_only:
                step('build',commands[1],work)
                basename=RUNTIMES[name][1]+('.exe' if os.name=='nt' else '')
                exes=[p for p in (work/'build'/'bin').rglob(basename) if p.is_file()]
                if len(exes)!=1:raise ContractError('expected server output not found or ambiguous')
                exe=exes[0]
                if backend=='cuda' and os.name=='nt':stage_cuda_libraries(exe.parent,cuda_compiler(work/'build'/'CMakeCache.txt'))
                # Inventory executable and adjacent library artifacts; runtime DLL
                # dependency resolution is still a separate deployment check.
                files=[p for p in exe.parent.iterdir() if p.is_file() and (p==exe or p.suffix.lower()=='.dll' or '.so' in p.name or p.suffix=='.dylib')]
                report['artifacts']=[{'path':p.relative_to(work).as_posix(),'bytes':p.stat().st_size,'sha256':sha256_file(p)} for p in sorted(files)]
        report['build_completed']=not configure_only
        report['status']='configured' if configure_only else 'built_unqualified'
    except (OSError,ContractError,ValueError) as e:
        report['status']='blocked';report['reason']=str(e) if isinstance(e,ContractError) else type(e).__name__
    finally:save()
    return report
