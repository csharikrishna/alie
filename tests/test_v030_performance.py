import copy
import os
import sqlite3
import struct
import time
from pathlib import Path

import pytest
from alie.common import ContractError, canonical, digest
from alie.hardware import preflight, parse_gpu_inventory
from alie.hardware_profiles import LIGHT_RECORD, light_hash, light_settings, select_gpu, validate_recipe
from alie.profiles import Profile
from alie.model_memory import metadata, estimate
from alie.resource_profile import collect
from alie.agent_store import AgentStore
from alie.knowledge_store import KnowledgeStore
from alie.native_build import cmake_commands

MIB=1024**2

def manifest():
    return dict(zip(('model_source','model_revision','quantization','model_files'), (LIGHT_RECORD[k] for k in ('source','revision','quantization','files'))))

def host(cap='7.5',free=3500):
    return {'os':'Windows','probe_errors':[],'ram_total':16*1024*MIB,'ram_available':10*1024*MIB,'commit_available':12*1024*MIB,'measured_monotonic':100.,'gpus':parse_gpu_inventory(f'GPU-X, GTX 1650, 555, 4096, {free}, 40, {cap}')}

def test_low_gpu_explicit():
    h=host();assert select_gpu(h,True)['uuid']=='GPU-X'
    with pytest.raises(ContractError):select_gpu(h)
    assert preflight(h,'GPU-X',1000*MIB,2000*MIB,1000*MIB,now=100.,light=True)['production_admitted'] is False
    with pytest.raises(ContractError):preflight(h,'GPU-X',1000*MIB,3000*MIB,1000*MIB,now=100.,light=True)

@pytest.mark.parametrize('cap',['8.6','N/A','6.1'])
def test_unsupported_cuda(cap):
    with pytest.raises(ContractError):select_gpu(host(cap),True)

def test_ambiguous_gpu():
    h=host();h['gpus'].append(dict(h['gpus'][0],uuid='GPU-Y'))
    with pytest.raises(ContractError):select_gpu(h,True)

def profile(context=2048,output=512):
    return {'schema':1,'alias':'local-worker','model_hash':light_hash(),'runtime_hash':'a'*64,'host_hash':'b'*64,'config_hash':'c'*64,'context':context,'output':output,'peaks':{p:{k:1 for k in ('ram','vram','commit','wddm')} for p in ('cold','warm','decode')}}

@pytest.mark.parametrize('ctx',[1024,2048,4096])
def test_light_profile(ctx):
    assert Profile.parse(profile(ctx)).context==ctx
    assert validate_recipe(manifest(),ctx,light_settings(8))

@pytest.mark.parametrize('data',[{'context':512},{'output':513},{'model_hash':'d'*64},{'alias':'local-architect'}])
def test_invalid_light_profile(data):
    with pytest.raises(ContractError):Profile.parse(dict(profile(),**data))

def test_invalid_light_settings():
    with pytest.raises(ContractError):validate_recipe(manifest(),2048,dict(light_settings(8),gpu_layers=99))
    with pytest.raises(ContractError):validate_recipe(manifest(),2048,light_settings(8),'architect')

def test_sm75_recipe(tmp_path,monkeypatch):
    monkeypatch.setattr("alie.native_build.platform.system",lambda:"Windows")
    args=cmake_commands('llama.cpp-pinned',tmp_path/'src',tmp_path/'build','cuda',2,cuda_arch=75)
    assert 'CMAKE_CUDA_ARCHITECTURES=75' in repr(args)

def gguf(path,extra=None):
    d={'general.architecture':'qwen2','qwen2.block_count':28,'qwen2.context_length':32768,'qwen2.embedding_length':1536,'qwen2.attention.head_count':12,'qwen2.attention.head_count_kv':2}
    d.update(extra or {})
    def st(x):b=x.encode();return struct.pack('<Q',len(b))+b
    path.write_bytes(b'GGUF'+struct.pack('<IQQ',3,1,len(d))+b''.join(st(k)+(struct.pack('<I',8)+st(v) if isinstance(v,str) else struct.pack('<II',4,v)) for k,v in d.items()))

def test_metadata_estimation(tmp_path):
    p=tmp_path/'m.gguf';gguf(p)
    r=estimate(metadata(p),2048);assert r['kv_payload_estimated_bytes']==56*MIB and r['gpu_weight_bytes'] is None and r['runtime_start_authorized'] is False
    assert estimate(metadata(p),4096)['kv_payload_estimated_bytes']==112*MIB
    assert estimate(metadata(p),2048,'q8_0')['kv_payload_estimated_bytes']<56*MIB

def test_metadata_invalid(tmp_path):
    p=tmp_path/'m.gguf';gguf(p,{'qwen2.attention.key_length':0})
    with pytest.raises(ContractError):estimate(metadata(p),2048)
    p.write_bytes(b'GGUF')
    with pytest.raises(ContractError):metadata(p)

def test_actual_process_sample(tmp_path):
    r=collect(os.getpid(),path=tmp_path,count=1)
    assert r['samples'][0]['tree_rss_sum_bytes']>0
    assert r['samples'][0]['model_weight_gpu_bytes'] is None
    assert r['runtime_start_authorized'] is False
    with pytest.raises(ContractError):collect(os.getpid(),count=2,process_gpu=True)

def test_archive_batched_and_integrity():
    db=sqlite3.connect(':memory:');db.executescript('CREATE TABLE agent_archive(workflow,agent,revision,payload); CREATE TABLE agent_events(workflow,agent,revision,kind,detail);')
    for i in range(50):
        a={'messages':[{'content':str(i)}]};db.execute('INSERT INTO agent_archive VALUES(?,?,?,?)',('w','a',i*2,canonical(a)));db.execute('INSERT INTO agent_events VALUES(?,?,?,?,?)',('w','a',i*2+1,'compacted',canonical({'archive_hash':digest(a)})))
    q=[];db.set_trace_callback(q.append);assert len(list(AgentStore._archives(None,db,'w','a')))==50
    assert len(q)==2
    db.execute('DELETE FROM agent_events WHERE revision=3')
    with pytest.raises(ContractError):list(AgentStore._archives(None,db,'w','a'))

def test_citation_cache_validates_every_chunk():
    import hashlib
    body='one\ntwo\nthree';h=hashlib.sha256(body.encode()).hexdigest();ident=['w','code','x','t',h,h,'text'];s=digest(ident)
    r=dict(zip(('workspace','kind','locator','title','sha','raw_sha','parser'),ident),source=s,full_body=body,start=0,end=3,line_start=1,line_end=1,body='one',id=digest([s,0,3]),created=0,active=1)
    cache={};assert KnowledgeStore._result(r,cache)['content']=='one'
    r2=dict(r,start=4,end=7,line_start=2,line_end=2,body='two',id=digest([s,4,7]));assert KnowledgeStore._result(r2,cache)['content']=='two'
    with pytest.raises(ContractError):KnowledgeStore._result(dict(r2,body='bad'),cache)
    with pytest.raises(ContractError):KnowledgeStore._result(dict(r2,full_body='bad'),cache)


def test_disk_inventory(tmp_path):
    from alie.resource_profile import disk_inventory
    (tmp_path/'model.gguf').write_bytes(b'weights')
    (tmp_path/'builds').mkdir();(tmp_path/'builds'/'bin').write_bytes(b'build')
    r=disk_inventory(tmp_path);assert r['total_logical_bytes']==12 and r['categories']['model_weights']['logical_bytes']==7
    with pytest.raises(ContractError):disk_inventory(tmp_path,max_entries=1)


def test_light_render_and_tuning(tmp_path,monkeypatch):
    from alie import lab_deploy, install
    from alie.worker_tuning import candidates,make_plan
    from alie.model_fetch import model_record
    m=install.make_manifest('qwen-coder-1.5b',[],[])
    assert m['model_files']==model_record('qwen-coder-1.5b')['files']==LIGHT_RECORD['files']
    for n in ('runtime','swap','weights'):(tmp_path/n).mkdir()
    paths=[tmp_path/'runtime/llama-server.exe',tmp_path/'swap/llama-swap.exe',tmp_path/'weights/model.gguf']
    for p in paths:p.write_bytes(b'fixture')
    # Artifact verification is separately tested. Do not pretend these bytes are the pinned model.
    groups=iter([[p] for p in paths]);monkeypatch.setattr(lab_deploy,'verify_artifacts',lambda *a,**k:next(groups))
    r=lab_deploy.render_trial(tmp_path,m,tmp_path/'trial',2048,light_settings(8))['record']
    for flag,value in [('--ctx-size','2048'),('--n-gpu-layers','16'),('--cache-type-k','f16'),('--batch-size','128'),('--parallel','1')]:assert r['argv'][r['argv'].index(flag)+1]==value
    ceilings={digest(s):profile()['peaks'] for s in candidates(8,'gpu_layers',light=True)}
    plan=make_plan(m,'b'*64,8,'gpu_layers',ceilings)
    assert len(plan['profiles'])==6 and all(p['context']==2048 and p['output']==512 for p in plan['profiles'])


def test_light_install_uses_distinct_native_recipe(tmp_path,monkeypatch):
    from collections import namedtuple
    from alie import install as mod
    from alie.common import read_json,sha256_file
    repo=tmp_path/'repo';repo.mkdir();work=tmp_path/'work';art=work/'artifacts';art.mkdir(parents=True)
    model=art/'worker.gguf';model.write_bytes(b'GGUFsynthetic')
    rec={'source':'fixture','revision':'a'*40,'quantization':'Q4_K_M','files':[{'path':model.name,'bytes':model.stat().st_size,'sha256':sha256_file(model)}]}
    monkeypatch.setattr(mod,'model_record',lambda n:rec)
    monkeypatch.setattr(mod.platform,'system',lambda:'Windows');monkeypatch.setattr(mod.platform,'machine',lambda:'AMD64')
    h=dict(host(),release='fixture',cpu='fixture',logical_cpus=4);monkeypatch.setattr(mod,'snapshot',lambda _:h)
    monkeypatch.setattr(mod.shutil,'which',lambda _:'tool');monkeypatch.setattr(mod.shutil,'disk_usage',lambda _:namedtuple('Disk','total used free')(100*mod.GIB,0,100*mod.GIB))
    monkeypatch.setattr(mod,'restore_core',lambda *args:(repo,{}))
    for n in ('llama-server.exe','llama-swap.exe'):(repo/n).write_bytes(n.encode())
    calls=[]
    def build(src,cat,name,*args,**kwargs):
        calls.append((name,kwargs));return [repo/(mod.RUNTIMES[name][1]+'.exe')]
    monkeypatch.setattr(mod,'build_or_resume',build);monkeypatch.setattr(mod,'native_precheck',lambda *a:{'cuda_devices':{'exit_code':0}})
    r=mod.install(repo,work,worker_model='qwen-coder-1.5b');assert r['status']=='installed_unqualified' and not r['runtime_start_authorized']
    assert r['worker_model']=='qwen-coder-1.5b' and calls[0][1]['cuda_arch']==75 and 'cuda_arch' not in calls[1][1]
    assert read_json(work/'worker.manifest.json')['model_files']==rec['files']
    assert mod.install(repo,work,worker_model='qwen-coder-1.5b')['status']=='installed_unqualified' and len(calls)==2
    with pytest.raises(ContractError):mod.install(repo,work)
