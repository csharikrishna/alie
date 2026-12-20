import hashlib, json, time
from pathlib import Path
import pytest, yaml
from alie.common import ContractError, strict_json, safe_relative, atomic_write
from alie.artifacts import verify_artifacts
from alie.hardware import preflight,MIB
from alie.configure import render
from alie import acquire

def artifact(root, name, data):
    p=root/name; p.parent.mkdir(parents=True,exist_ok=True);p.write_bytes(data)
    return {'path':name,'bytes':len(data),'sha256':hashlib.sha256(data).hexdigest()}

@pytest.mark.parametrize('body',['{"x":1,"x":2}','{"x":NaN}','{"x":1e999}'])
def test_strict_json(body):
    with pytest.raises(ContractError):strict_json(body)

@pytest.mark.parametrize('name',['../escape','/absolute','C:/abc','a\\b'])
def test_paths(tmp_path,name):
    with pytest.raises(ContractError):safe_relative(tmp_path,name)

def test_artifact_integrity(tmp_path):
    x=artifact(tmp_path,'m.gguf',b'GGUFtest');assert verify_artifacts(tmp_path,[x],True)
    (tmp_path/'m.gguf').write_bytes(b'GGUFfail')
    with pytest.raises(ContractError,match='hash mismatch'):verify_artifacts(tmp_path,[x],True)

def test_shards(tmp_path):
    x=artifact(tmp_path,'m-00001-of-00002.gguf',b'GGUFtest')
    with pytest.raises(ContractError,match='incomplete'):verify_artifacts(tmp_path,[x],True)
    y=artifact(tmp_path,'m-00002-of-00002.gguf',b'GGUFtest');assert len(verify_artifacts(tmp_path,[x,y],True))==2

def test_bad_magic(tmp_path):
    x=artifact(tmp_path,'m.gguf',b'BAD!')
    with pytest.raises(ContractError,match='not GGUF'):verify_artifacts(tmp_path,[x],True)

def snap():return {'os':'Windows','probe_errors':[],'measured_monotonic':100,'ram_available':7000*MIB,'commit_available':10000*MIB,'gpus':[{'uuid':'GPU-a','name':'NVIDIA GeForce RTX 3060','vram_total':12288*MIB,'vram_free':11200*MIB}]}

def test_headroom_never_admits_production():assert preflight(snap(),'GPU-a',3000*MIB,9000*MIB,3000*MIB,101)['production_admitted'] is False
@pytest.mark.parametrize('kind',['stale','ram','commit','gpu','probe'])
def test_admission_reject(kind):
    s=snap();now=101
    if kind=='stale':now=103
    elif kind=='ram':s['ram_available']=3000*MIB
    elif kind=='commit':s['commit_available']=None
    elif kind=='gpu':s['gpus']=[]
    else:s['probe_errors']=['failed']
    with pytest.raises(ContractError):preflight(s,'GPU-a',3000*MIB,9000*MIB,3000*MIB,now)

def manifest(tmp_path):return {'schema':1,'alias':'local-worker','status':'lab_candidate','runtime_commit':'1579b02545274244eb159d204218d8dfab37baf0','runtime_files':[artifact(tmp_path,'runtime/llama-server.exe',b'test')],'model_files':[artifact(tmp_path,'models/m.gguf',b'GGUFtest')]}

def test_render(tmp_path,monkeypatch):
    monkeypatch.setattr('alie.configure.verify_worker_identity',lambda manifest:None)
    m=manifest(tmp_path);out=tmp_path/'state';r=render(tmp_path,m,out)
    cfg=yaml.safe_load((out/'swap.yaml').read_text());auth=yaml.safe_load((out/'auth.yaml').read_text())
    assert cfg['captureBuffer']==0 and list(cfg['models'])==['local-worker'] and cfg['models']['local-worker']['ttl']==0
    assert '--no-context-shift' in cfg['models']['local-worker']['cmd'] and '--no-agent' in cfg['models']['local-worker']['cmd']
    assert r['client_key'] not in (out/'auth.yaml').read_text();assert auth['keys'][0]['key']=='sha256:'+hashlib.sha256(r['client_key'].encode()).hexdigest()
    assert r['admin_key']!=r['client_key'] and 'root' not in auth['keys'][0]['grants']
    assert not json.loads((out/'lab.json').read_text())['public_api_qualified']
    with pytest.raises(ContractError,match='already exists'):render(tmp_path,m,out)

def test_architect_disabled(tmp_path):
    m=manifest(tmp_path);m['alias']='local-architect'
    with pytest.raises(ContractError):render(tmp_path,m,tmp_path/'state')
    assert not (tmp_path/'state').exists()

def test_config_injection(tmp_path,monkeypatch):
    monkeypatch.setattr('alie.configure.verify_worker_identity',lambda manifest:None)
    m=manifest(tmp_path);m['model_files']=[artifact(tmp_path,'models/${PORT}.gguf',b'GGUFtest')]
    with pytest.raises(ContractError):render(tmp_path,m,tmp_path/'state')

def test_source_no_untrusted_origin(tmp_path):
    with pytest.raises(ContractError,match='unexpected upstream'):acquire.inspect({'id':'llama.cpp','url':'https://evil.invalid/x','tag':'v1.1.1','commit':'a'*40},tmp_path,True)

def test_atomic(tmp_path):
    p=tmp_path/'x';atomic_write(p,b'one');atomic_write(p,b'two');assert p.read_bytes()==b'two'

def test_json_reject_utf16():
    with pytest.raises(UnicodeDecodeError):strict_json('{"key":"value"}'.encode('utf-16'))
