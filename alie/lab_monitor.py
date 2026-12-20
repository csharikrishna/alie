"""Independent lab watchdog and actual global-memory telemetry. No WDDM emulation."""
import asyncio,time,platform
from .common import digest
from .hardware import snapshot
from .governor import RESERVE
from .common import ContractError
from .profiles import budget, number, integer

class GlobalSampler:
    """Persistent NVML connection; global budgets only. WDDM remains unknown."""
    def __init__(self,path,gpu_uuid,*,light=False):
        from .hardware import windows_commit
        import psutil
        if platform.system()!='Windows':raise ContractError('physical telemetry requires Windows')
        import pynvml
        self.nv=pynvml;self.ps=psutil;self.commit=windows_commit
        initial=snapshot(path)
        matches=[g for g in initial['gpus'] if g['uuid']==gpu_uuid]
        from .hardware_profiles import compatible_gpu
        if initial['probe_errors'] or len(matches)!=1 or not compatible_gpu(matches[0],light):raise ContractError('physical target telemetry unavailable')
        self.total=integer(matches[0]['vram_total'],1)
        self.host_hash=fingerprint(initial,gpu_uuid)
        self.nv.nvmlInit()
        try:self.handle=self.nv.nvmlDeviceGetHandleByUUID(gpu_uuid)
        except BaseException:self.nv.nvmlShutdown();raise
    def __call__(self):
        start=time.monotonic()
        mem=self.nv.nvmlDeviceGetMemoryInfo(self.handle)
        temp=self.nv.nvmlDeviceGetTemperature(self.handle,self.nv.NVML_TEMPERATURE_GPU)
        # nvidia-smi rounds total to MiB; permit less than one MiB discrepancy.
        total=integer(mem.total,1)
        if abs(total-self.total)>=1024**2:raise ContractError('GPU capacity changed during runtime')
        free=integer(mem.free,0,total)
        vm=self.ps.virtual_memory()
        return {'host_hash':self.host_hash,'t':start,'ram':integer(vm.available,0,integer(vm.total,1)),'vram':free,'commit':self.commit(),'wddm':None,'temperature_c':integer(temp,0,150)}
    def close(self):self.nv.nvmlShutdown()

def fingerprint(s,gpu_uuid):
    g=next((g for g in s['gpus'] if g['uuid']==gpu_uuid),None)
    if g is None:raise ContractError('GPU identity missing')
    gpu={k:g[k] for k in ('uuid','name','driver','vram_total')}
    if g.get('compute_capability')=='7.5':gpu['compute_capability']='7.5'
    return digest({'os':s['os'],'release':s['release'],'cpu':s['cpu'],'logical_cpus':s['logical_cpus'],'ram_total':s['ram_total'],'gpu':gpu})

class ResourcePressure(ContractError):
    """Fresh valid observation cannot accommodate the reviewed incremental peak."""


class Watchdog:
    def __init__(self,sample,trace_sink=lambda row:None,interval=.5,clock=time.monotonic,host_hash=None):
        self.sample=sample;self.trace_sink=trace_sink;self.interval=interval;self.clock=clock;self.host_hash=host_hash
        self.on_fault=None
        self._sample_lock=asyncio.Lock()
    async def read(self):
        # Idle monitoring and request guards share the same physical sampler.
        # Serialize observation and trace publication to avoid reordered evidence.
        async with self._sample_lock:
            return await self._read_serial()
    async def _read_serial(self):
        s=await asyncio.wait_for(asyncio.to_thread(self.sample),timeout=2)
        if not isinstance(s,dict):raise ContractError('invalid lab telemetry')
        if self.host_hash is not None and s.get('host_hash')!=self.host_hash:raise ContractError('host identity changed')
        if not isinstance(s,dict) or 't' not in s or not 0<=number(self.clock())-number(s['t'])<=2:raise ContractError('stale lab telemetry')
        for k in ('ram','vram','commit'):
            if type(s.get(k)) is not int or s[k]<0:raise ContractError('missing global resource data')
        if s.get('temperature_c') is not None and number(s['temperature_c'],0,150)>=90:raise ContractError('lab GPU thermal limit')
        self.trace_sink(dict(s));return s
    async def check(self,peak):
        s=await self.read()
        for k in ('ram','vram','commit'):
            if s[k]<RESERVE[k]+integer(peak[k]):raise ResourcePressure('insufficient global '+k+' headroom')
    async def guard(self,operation,timeout):
        # Independent of upstream SSE chunks / prompt prefill progress.
        async def monitor():
            while True:
                s=await self.read()
                if any(s[k]<RESERVE[k] for k in ('ram','vram','commit')):raise ContractError('lab reserve breached')
                await asyncio.sleep(self.interval)
        work=asyncio.create_task(operation);watch=asyncio.create_task(monitor())
        try:
            done,_=await asyncio.wait((work,watch),timeout=timeout,return_when=asyncio.FIRST_COMPLETED)
            if watch in done:watch.result();raise ContractError('watchdog stopped')
            if work not in done:raise ContractError('lab deadline exceeded')
            return work.result()
        except BaseException:
            # Begin containment before waiting for cancellation-resistant I/O.
            # The service remains unavailable even if cleanup cannot finish.
            if self.on_fault is not None:self.on_fault()
            raise
        finally:
            for t in (work,watch):
                if not t.done():t.cancel()
            await asyncio.gather(work,watch,return_exceptions=True)
