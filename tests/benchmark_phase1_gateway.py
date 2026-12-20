"""Manual repeatable resource benchmark for the existing test-only gateway.
Run from source root: python -B tests/benchmark_phase1_gateway.py --out NEW.json
No models, credentials, external network or user databases. For baseline copy
this exact script into the comparison checkout's tests directory.
"""
import argparse
import asyncio
import json
import os
from pathlib import Path
import platform
import statistics
import sys
import tempfile
import time
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import psutil
from test_lab import upstream, scenario, BODY
from alie import __version__
from alie.resource_profile import sample_tree


def run(n):
    p=psutil.Process();stages={};latencies=[]
    def snapshot(name):
        m=p.memory_info();f=p.memory_full_info()
        stages[name]={'rss_bytes':m.rss,'uss_bytes':getattr(f,'uss',None),'pss_bytes':getattr(f,'pss',None),'threads':p.num_threads(),
                      'fds':p.num_fds() if hasattr(p,'num_fds') else None,'handles':p.num_handles() if hasattr(p,'num_handles') else None,
                      'cpu_seconds':sum(p.cpu_times()[:2])}
    snapshot('before_fixture')
    async def measure(c,l,svc,state):
        snapshot('gateway_initialized_fixture_idle')
        assert (await c.get('/health')).status_code==200
        for i in range(n):
            t=time.perf_counter();r=await c.post('/v1/chat/completions',json=BODY);elapsed=time.perf_counter()-t
            assert r.status_code==200 and r.json()['choices'][0]['message']['content']=='OK'
            latencies.append(elapsed)
            if i==0:snapshot('first_fixture_request_complete')
        assert l.status()['owner'] is None and svc.warm and state.abort==0
        snapshot('last_fixture_request_complete')
    with tempfile.TemporaryDirectory() as directory:
        fixture=upstream.__wrapped__();start=time.perf_counter();ports=next(fixture)
        try:scenario(Path(directory),ports,measure)
        finally:fixture.close()
        elapsed=time.perf_counter()-start
    snapshot('after_fixture_cleanup')
    bare=[];full=[]
    for i in range(12):
        start=time.perf_counter();p.memory_info();bare.append(time.perf_counter()-start)
        start=time.perf_counter();sample_tree(os.getpid());full.append(time.perf_counter()-start)
    return {'version':__version__,'platform':platform.platform(),'python':sys.version.split()[0],
            'scope':'actual process RAM/CPU and ASGI gateway with two local TCP upstream fixtures; no model or GPU; excludes import allocations before first sample',
            'requests':n,'passed':len(latencies),'latency_s':latencies,'median_latency_s':statistics.median(latencies),'fixture_wall_s':elapsed,'stages':stages,
            'profiler_overhead':{'rss_only_s':bare,'tree_sample_s':full,'tree_median_s':statistics.median(full)},'production_approved':False}

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--out',type=Path,required=True);p.add_argument('--requests',type=int,default=10);a=p.parse_args()
    if not 1<=a.requests<=30:raise SystemExit('requests must be 1..30')
    result=run(a.requests)
    with a.out.open('x',encoding='utf8') as f:json.dump(result,f,indent=2)
