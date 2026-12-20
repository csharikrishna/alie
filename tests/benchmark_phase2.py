"""Reproduce Phase 2 software-only diagnostic costs. No model payload execution."""
import argparse
import json
import platform
import statistics
import struct
import sys
import tempfile
import time
import tracemalloc
from pathlib import Path


def write_fixture(path, tensors_per_layer):
    # Synthetic GGUF v3 descriptors using pinned GGML Q4_K storage blocks.
    # File is deliberately not a valid model for inference; tensor bytes are zeros.
    def text(s):
        b=s.encode();return struct.pack('<Q',len(b))+b
    fields={'general.architecture':'qwen2','qwen2.block_count':28,'qwen2.context_length':32768,'qwen2.embedding_length':1536,'qwen2.attention.head_count':12,'qwen2.attention.head_count_kv':2}
    count=28*tensors_per_layer
    data=b'GGUF'+struct.pack('<IQQ',3,count,len(fields))+b''.join(text(k)+(struct.pack('<I',8)+text(v) if isinstance(v,str) else struct.pack('<II',4,v)) for k,v in fields.items())
    data+=b''.join(text(f'blk.{i}.tensor.{j}')+struct.pack('<IQIQ',1,256,12,(i*tensors_per_layer+j)*160) for i in range(28) for j in range(tensors_per_layer))
    data+=b'\0'*((-len(data))%32)
    with path.open('wb') as f:
        f.write(data);f.truncate(len(data)+count*160)
    return count


def measure(fn, repeats=7):
    from alie.common import digest
    expected=digest(fn());times=[]
    for _ in range(repeats):
        start=time.perf_counter_ns();result=fn();times.append((time.perf_counter_ns()-start)/1e6)
        if digest(result)!=expected:raise RuntimeError('unstable result')
    tracemalloc.start()
    try:result=fn();_,peak=tracemalloc.get_traced_memory()
    finally:tracemalloc.stop()
    if digest(result)!=expected:raise RuntimeError('unstable traced result')
    return {'wall_ms':times,'median_wall_ms':statistics.median(times),'traced_python_peak_bytes':peak,'result_sha256':expected}


def run():
    from alie import __version__
    from alie.model_memory import metadata,estimate
    from alie.context_selection import choose
    from alie.hardware_profiles import LIGHT_RECORD,light_settings
    from alie.hardware import parse_gpu_inventory
    from alie.lab_deploy import trial_profile,PIN,SWAP_PIN
    from alie.lab_monitor import fingerprint
    from alie.common import digest
    mib=1024**2
    h={'os':'Windows','release':'fixture','cpu':'fixture','logical_cpus':8,'ram_total':16*1024*mib,'ram_available':10*1024*mib,'commit_available':10*1024*mib,'measured_monotonic':100.,'probe_errors':[],'gpus':parse_gpu_inventory('GPU-X, GTX 1650, driver, 4096, 3500, 40, 7.5')}
    manifest=dict(zip(('model_source','model_revision','quantization','model_files'),(LIGHT_RECORD[k] for k in ('source','revision','quantization','files'))),schema=1,runtime_commit=PIN,swap_commit=SWAP_PIN,runtime_files=[],swap_files=[])
    peaks={p:{'ram':512*mib,'vram':512*mib,'commit':512*mib,'wddm':0} for p in ('cold','warm','decode')}
    rows=[];choices=[]
    with tempfile.TemporaryDirectory() as temp:
        path=Path(temp)/'synthetic.gguf'
        for n in (4,64,256):
            count=write_fixture(path,n)
            a=measure(lambda:estimate(metadata(path),2048))
            b=measure(lambda:estimate(metadata(path,include_tensors=True),2048,gpu_layers=16))
            r=estimate(metadata(path,include_tensors=True),2048,gpu_layers=16)
            assert r['tensor_inventory']['tensor_payload_bytes']==count*144
            rows.append({'tensor_count':count,'synthetic_file_bytes':path.stat().st_size,'metadata_only':a,'tensor_inventory':b,'payload_bytes':r['tensor_inventory']['tensor_payload_bytes'],'offload_scenario':r['offload_scenario']})
    for n in (1,3,16):
        ps=[];settings={}
        for i in range(n):
            recipe=dict(light_settings(8),gpu_layers=i)
            p=trial_profile(manifest,(1024,2048,4096)[i%3],recipe,None,fingerprint(h,'GPU-X'),peaks,512)
            ps.append(p);settings[digest(p)]=recipe
        fn=lambda:choose(manifest,h,'GPU-X',ps,700,256,settings=settings,now=100.)
        r=fn();assert r['recommended_profile'] and not r['runtime_start_authorized']
        choices.append({'profile_count':n,'measurement':measure(fn),'recommended_context':next(p['context'] for p in r['candidates'] if p['profile_id']==r['recommended_profile'])})
    return {'schema':1,'version':__version__,'python':sys.version.split()[0],'platform':platform.platform(),'environment':'synthetic software diagnostic workload; no physical GPU','tensor_diagnostics':rows,'context_advisor':choices,'production_approved':False}


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--out',type=Path,required=True);a=p.parse_args()
    # Explicitly select this reviewed source tree, not an unrelated installed ALIE.
    sys.path.insert(0,str(Path(__file__).resolve().parent.parent))
    with a.out.open('x',encoding='utf-8') as f:json.dump(run(),f,indent=2)
