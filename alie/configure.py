"""Render a restricted, LAB-only single-worker stock llama-swap configuration."""
from pathlib import Path
import hashlib, re, secrets, subprocess, yaml
from .common import ContractError, atomic_write, canonical, digest, reject_link
from .artifacts import verify_artifacts

ALIAS='local-worker'
WORKER_SOURCE='https://huggingface.co/ornith-ai/Ornith-1.5-9B-GGUF'
WORKER_REVISION='2b651f39d00495eee09e0ff0e6aa6ad249526f01'
WORKER_HASH='b6f76e74f86245b3caee014b797c10dca931c4dfdaabfb134eab655f81e4154a'
WORKER_BYTES=7558901696

def verify_worker_identity(manifest):
    files=manifest.get('model_files')
    if (manifest.get('model_source')!=WORKER_SOURCE or manifest.get('model_revision')!=WORKER_REVISION
            or manifest.get('quantization')!='Q6_K' or not isinstance(files,list) or len(files)!=1
            or not isinstance(files[0],dict) or files[0].get('sha256')!=WORKER_HASH or files[0].get('bytes')!=WORKER_BYTES):
        raise ContractError('worker identity does not match pinned published artifact')


def safe_arg(path: Path):
    path=Path(path).absolute()
    for part in (path,*path.parents):reject_link(part)
    value=str(path.resolve())
    # No shell/metacharacters or llama-swap macro injection in supplied paths.
    if not re.fullmatch(r'[a-zA-Z0-9 _.:/\\()\-]+',value): raise ContractError('unsupported characters in local path')
    return value

def render(root: Path, manifest: dict, state: Path, context=8192):
    if context not in (8192,16384,32768): raise ContractError('M1 context must be 8K, 16K, or 32K')
    if manifest.get('schema')!=1 or manifest.get('alias')!=ALIAS or manifest.get('status')!='lab_candidate': raise ContractError('only lab worker profile permitted')
    if manifest.get('runtime_commit')!='1579b02545274244eb159d204218d8dfab37baf0': raise ContractError('unexpected runtime pin')
    verify_worker_identity(manifest)
    runtime=verify_artifacts(root,manifest['runtime_files'])
    weights=verify_artifacts(root,manifest['model_files'],gguf=True)
    servers=[p for p in runtime if p.name.lower()=='llama-server.exe']
    if len(servers)!=1 or len(weights)!=1: raise ContractError('M1 requires one server and a single worker GGUF')
    if state.exists(): raise ContractError('lab state directory already exists; use new directory')
    # Validate before generating secrets or touching disk.
    server,model=safe_arg(servers[0]),safe_arg(weights[0])
    authpath=safe_arg(state/'auth.yaml')
    key='sk-alie-'+secrets.token_urlsafe(32); admin='sk-alie-admin-'+secrets.token_urlsafe(32)
    def hashed(k): return 'sha256:'+hashlib.sha256(k.encode()).hexdigest()
    auth={'keys':[{'name':'lab-client','key':hashed(key),'grants':['inference',{'model':ALIAS}]},{'name':'lab-admin','key':hashed(admin),'grants':['root']}]}
    argv=[server,'--model',model,'--alias',ALIAS,'--host','127.0.0.1','--port','8101','--ctx-size',str(context),'--parallel','1','--slots','--n-gpu-layers','99','--cache-type-k','q8_0','--cache-type-v','q8_0','--cache-ram','0','--no-context-shift','--jinja','--no-mmproj','--no-webui','--no-agent','--api-key-file',safe_arg(state/'native.key')]
    config={'healthCheckTimeout':180,'logLevel':'warn','logToStdout':'none','captureBuffer':0,'metricsMaxInMemory':64,'maxRequestBodyMB':5,'globalConcurrencyLimit':1,'security':{'cors':{'allowedOrigins':['http://127.0.0.1:8090']}},'sendLoadingState':False,
            'auth':[{'use':'authFile','settings':{'path':authpath}}],
            'models':{ALIAS:{'cmd':subprocess.list2cmdline(argv),'proxy':'http://127.0.0.1:8101','checkEndpoint':'/health','ttl':0}},
            'groups':{'exclusive-worker':{'swap':True,'exclusive':True,'members':[ALIAS]}}}
    state.mkdir(parents=True,exist_ok=False)
    # Diagnostic clients use the same credentials at the private native endpoint.
    # The supervised gateway is the only path allowed for general lab clients.
    atomic_write(state/'native.key',(key+'\n'+admin+'\n').encode())
    atomic_write(state/'auth.yaml',yaml.safe_dump(auth,sort_keys=False).encode())
    atomic_write(state/'swap.yaml',yaml.safe_dump(config,sort_keys=False).encode())
    atomic_write(state/'lab.json',canonical({'schema':1,'status':'LAB_ONLY','profile_hash':digest(manifest),'context':context,'argv':argv,'config_hash':digest(config),'public_api_qualified':False}))
    # Caller chooses how to store the plaintext keys; never place in manifests/logs.
    return {'client_key':key,'admin_key':admin,'config':str(state/'swap.yaml'),'status':'LAB_ONLY'}


def render_cpu_worker(root: Path, manifest: dict, state: Path, *, context=2048, threads=4, batch=256, ubatch=64):
    """Render a restricted, LAB-only genuine CPU-only llama-swap configuration."""
    from .profiles import integer
    from .hardware_profiles import CPU_CONTEXTS
    if context not in CPU_CONTEXTS:
        raise ContractError('CPU worker context must be 1K, 2K, 4K, or 8K')
    integer(threads,1,64)
    integer(batch,1,2048)
    integer(ubatch,1,batch)
    if manifest.get('schema')!=1 or manifest.get('alias')!=ALIAS or manifest.get('status')!='lab_candidate':
        raise ContractError('only lab worker profile permitted')
    if manifest.get('runtime_commit')!='1579b02545274244eb159d204218d8dfab37baf0':
        raise ContractError('unexpected runtime pin')
    runtime=verify_artifacts(root,manifest['runtime_files'])
    weights=verify_artifacts(root,manifest['model_files'],gguf=True)
    servers=[p for p in runtime if p.name.lower()=='llama-server.exe']
    if len(servers)!=1 or len(weights)!=1:
        raise ContractError('CPU worker requires one server and a single worker GGUF')
    if state.exists():
        raise ContractError('lab state directory already exists; use new directory')
    server,model=safe_arg(servers[0]),safe_arg(weights[0])
    authpath=safe_arg(state/'auth.yaml')
    key='sk-alie-'+secrets.token_urlsafe(32); admin='sk-alie-admin-'+secrets.token_urlsafe(32)
    def hashed(k): return 'sha256:'+hashlib.sha256(k.encode()).hexdigest()
    auth={'keys':[{'name':'lab-client','key':hashed(key),'grants':['inference',{'model':ALIAS}]},{'name':'lab-admin','key':hashed(admin),'grants':['root']}]}
    argv=[server,'--model',model,'--alias',ALIAS,'--host','127.0.0.1','--port','8101','--ctx-size',str(context),'--parallel','1','--slots','--n-gpu-layers','0','--threads',str(threads),'--batch-size',str(batch),'--ubatch-size',str(ubatch),'--cache-ram','0','--no-context-shift','--jinja','--no-mmproj','--no-webui','--no-agent','--api-key-file',safe_arg(state/'native.key')]
    config={'healthCheckTimeout':300,'logLevel':'warn','logToStdout':'none','captureBuffer':0,'metricsMaxInMemory':64,'maxRequestBodyMB':5,'globalConcurrencyLimit':1,'security':{'cors':{'allowedOrigins':['http://127.0.0.1:8090']}},'sendLoadingState':False,
            'auth':[{'use':'authFile','settings':{'path':authpath}}],
            'models':{ALIAS:{'cmd':subprocess.list2cmdline(argv),'proxy':'http://127.0.0.1:8101','checkEndpoint':'/health','ttl':0}},
            'groups':{'exclusive-worker':{'swap':True,'exclusive':True,'members':[ALIAS]}}}
    state.mkdir(parents=True,exist_ok=False)
    atomic_write(state/'native.key',(key+'\n'+admin+'\n').encode())
    atomic_write(state/'auth.yaml',yaml.safe_dump(auth,sort_keys=False).encode())
    atomic_write(state/'swap.yaml',yaml.safe_dump(config,sort_keys=False).encode())
    atomic_write(state/'lab.json',canonical({'schema':1,'status':'LAB_ONLY','backend':'cpu','gpu_layers':0,'threads':threads,'profile_hash':digest(manifest),'context':context,'argv':argv,'config_hash':digest(config),'public_api_qualified':False}))
    return {'client_key':key,'admin_key':admin,'config':str(state/'swap.yaml'),'status':'LAB_ONLY','backend':'cpu'}


def render_zcode_config(
    state: Path | None = None,
    *,
    host: str = '127.0.0.1',
    port: int = 8090,
    model: str = ALIAS,
    architect_alias: str | None = None,
    tool_mode: str = 'auto',
    max_tools: int | None = None,
    output_reserve: int | None = None,
    api_key_env: str = 'ALIE_CLIENT_KEY',
):
    """Render a loopback-only ZCode integration config with zero hardcoded paths or keys."""
    from .zcode_compat import is_loopback_host
    from .profiles import integer
    if not is_loopback_host(host):
        raise ContractError('ZCode integration must bind to loopback host only')
    integer(port, 1024, 65535)
    if tool_mode not in ('auto', 'compat_4', 'expanded'):
        raise ContractError('unsupported ZCode tool mode')
    if max_tools is not None:
        integer(max_tools, 1, 64)
    if output_reserve is not None:
        integer(output_reserve, 64, 8192)
    if not re.fullmatch(r'[A-Z][A-Z0-9_]{1,63}', api_key_env):
        raise ContractError('invalid API key environment variable name')
    config = {
        'schema': 1,
        'client': 'zcode',
        'client_compat': 'zcode',
        'base_url': f'http://{host}:{port}/v1',
        'api_key_env': api_key_env,
        'api_key_placeholder': f'${{{api_key_env}}}',
        'models': {
            'worker': model,
            'architect': architect_alias,
        },
        'tool_config': {
            'mode': tool_mode,
            'max_tools': max_tools,
            'output_reserve': output_reserve,
        },
        'permissions': {
            'require_explicit_approval': True,
            'loopback_only': True,
        },
        'production_approved': False,
    }
    if state is not None:
        state_path = Path(state).absolute()
        for part in (state_path, *state_path.parents):
            reject_link(part)
        state_path.mkdir(parents=True, exist_ok=True)
        atomic_write(state_path / 'zcode-client.json', canonical(config))
    return config
