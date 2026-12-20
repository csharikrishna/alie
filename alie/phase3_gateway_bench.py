"""Bounded gateway fixture benchmark (ASGI client, real local TCP upstream).

Uses the release's test fixtures. No real inference or GPU measurements.
Run from the reviewed source tree, with test extras installed.
"""
import argparse
import asyncio
import json
from pathlib import Path
import platform
import statistics
import sys
import tempfile
import time


def run(count=30):
    if not 1<=count<=100:raise ValueError('1–100 requests required')
    import psutil
    from alie import __version__
    # Explicitly test-only; reuse the same reviewed local upstream in both releases.
    sys.path.insert(0,str(Path.cwd()/'tests'))
    from test_lab import upstream,scenario,BODY,TOOL
    proc=psutil.Process()
    stages={};latencies=[];idle=[];tool=[]
    def measure(stage):
        memory=proc.memory_info();cpu=proc.cpu_times()
        try:full=proc.memory_full_info()
        except (psutil.Error,NotImplementedError):full=None
        stages[stage]={'rss_bytes':memory.rss,'uss_bytes':getattr(full,'uss',None),'pss_bytes':getattr(full,'pss',None),'threads':proc.num_threads(),'handles':proc.num_handles() if sys.platform=='win32' else proc.num_fds(),'cpu_s':cpu.user+cpu.system,'schema_loaded':'jsonschema' in sys.modules}
    measure('before_fixture');fixture=upstream.__wrapped__();start=time.perf_counter()
    with tempfile.TemporaryDirectory(prefix='alie-gateway-bench-') as tmp:
        try:
            server=next(fixture)
            async def exercise(client,ledger,svc,state):
                measure('initialized')
                monitor=asyncio.create_task(svc.monitor_idle())
                try:
                    wall=time.perf_counter();cpu=time.process_time();await asyncio.sleep(2.2)
                    idle.append({'wall_s':time.perf_counter()-wall,'cpu_s':time.process_time()-cpu})
                    measure('idle_2s')
                    for i in range(count):
                        t=time.perf_counter();r=await client.post('/v1/chat/completions',json=BODY);latencies.append(time.perf_counter()-t)
                        if r.status_code!=200 or r.json()['choices'][0]['message']['content']!='OK':raise RuntimeError('text fixture failed')
                        if i==0 or (i+1)%10==0:measure(f'text_{i+1}')
                    measure('after_text');t=time.perf_counter();r=await client.post('/v1/chat/completions',json=dict(BODY,stream=True,tools=[TOOL]));tool.append(time.perf_counter()-t)
                    if r.status_code!=200 or 'data: [DONE]' not in r.text or 'lookup_demo' not in r.text:raise RuntimeError('tool fixture failed')
                    measure('after_tool')
                    if ledger.status()['owner'] is not None or svc.faulted:raise RuntimeError('lease not released')
                finally:
                    monitor.cancel();await asyncio.gather(monitor,return_exceptions=True)
            scenario(Path(tmp),server,exercise)
        finally:fixture.close()
    measure('after_cleanup')
    return {'schema':1,'version':__version__,'platform':platform.platform(),'python':platform.python_version(),'scope':'synthetic ASGI gateway + real local TCP upstream, process includes test fixture dependencies, no model/VRAM','requests':count,'successful':len(latencies),'latency_s':latencies,'median_text_latency_s':statistics.median(latencies),'tool_latency_s':tool[0],'idle':idle[0],'fixture_wall_s':time.perf_counter()-start,'stages':stages,'production_approved':False}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);p.add_argument('--count',type=int,default=30);a=p.parse_args();r=run(a.count)
    with a.out.open('x',encoding='utf-8') as f:json.dump(r,f,indent=2,sort_keys=True)
