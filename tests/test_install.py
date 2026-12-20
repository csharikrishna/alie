from pathlib import Path
import zipfile
import pytest
from alie import install as mod
from alie.common import ContractError, canonical, read_json, sha256_file
from alie.source_bundle import tree_inventory
from alie.native_build import stage_cuda_libraries


def tiny_pack(tmp):
    tree=tmp/'tree'; catalog={'snapshots':{}}
    for n in mod.CORE:
        p=tree/n;p.mkdir(parents=True);(p/'README.md').write_text(n)
        catalog['snapshots'][n]=dict(tree_inventory(p),name=n,commit='a'*40)
    archive=tmp/'core.zip'
    with zipfile.ZipFile(archive,'w') as z:
        for p in tree.rglob('*.md'):z.write(p,p.relative_to(tree).as_posix())
    lock={'schema':1,'snapshots':list(mod.CORE),'bytes':archive.stat().st_size,'sha256':sha256_file(archive)}
    return archive,lock,catalog


def test_compact_core_roundtrip(tmp_path):
    a,l,c=tiny_pack(tmp_path);dest=tmp_path/'restored'
    mod.unpack_core(a,dest,l,c)
    assert (dest/mod.CORE[0]/'README.md').read_text()==mod.CORE[0]
    with pytest.raises(ContractError,match='exists'):mod.unpack_core(a,dest,l,c)


def test_compact_core_hash_rejects_tamper(tmp_path):
    a,l,c=tiny_pack(tmp_path); a.write_bytes(a.read_bytes()+b'x')
    with pytest.raises(ContractError,match='archive mismatch'):mod.unpack_core(a,tmp_path/'dest',l,c)
    assert not (tmp_path/'dest').exists()


def test_compact_core_rejects_traversal_even_with_hash(tmp_path):
    a,l,c=tiny_pack(tmp_path)
    with zipfile.ZipFile(a,'a') as z:z.writestr('../escape','bad')
    l.update(bytes=a.stat().st_size,sha256=sha256_file(a))
    with pytest.raises(ContractError):mod.unpack_core(a,tmp_path/'dest',l,c)
    assert not (tmp_path/'dest').exists() and not (tmp_path/'escape').exists()


def test_compact_core_refuses_missing_snapshot(tmp_path):
    a,l,c=tiny_pack(tmp_path);c['snapshots'][mod.CORE[1]]['files']=2
    with pytest.raises(ContractError,match='differs'):mod.unpack_core(a,tmp_path/'dest',l,c)
    assert not (tmp_path/'dest').exists()


def test_setup_lock_rejects_parallel_launch(tmp_path):
    with mod.setup_lock(tmp_path):
        with pytest.raises(ContractError,match='active'):
            with mod.setup_lock(tmp_path): pass
    with mod.setup_lock(tmp_path):pass


def test_stage_runtime_reuse_and_tamper(tmp_path):
    build=tmp_path/'build';build.mkdir(); root=tmp_path/'artifacts';root.mkdir()
    exe=build/'llama-server.exe';exe.write_bytes(b'exe');dll=build/'ggml.dll';dll.write_bytes(b'dll')
    a=mod.stage_binaries([exe,dll],root,'runtime')
    assert mod.stage_binaries([dll,exe],root,'runtime')==a
    (root/'runtime'/'unlisted.dll').write_bytes(b'x')
    with pytest.raises(ContractError,match='unexpected'):mod.stage_binaries([exe,dll],root,'runtime')
    (root/'runtime'/'unlisted.dll').unlink();(root/'runtime'/'ggml.dll').write_bytes(b'bad')
    with pytest.raises(ContractError,match='hash mismatch'):mod.stage_binaries([exe,dll],root,'runtime')


def test_cuda_runtime_dlls_from_compiler_only(tmp_path):
    bin=tmp_path/'sdk'/'bin';bin.mkdir(parents=True);(bin/'nvcc.exe').write_bytes(b'compiler')
    lib=bin/'x64';lib.mkdir();out=tmp_path/'out';out.mkdir()
    for n in ('cudart64_130.dll','cublas64_13.dll','cublasLt64_13.dll'):(lib/n).write_bytes(n.encode())
    assert len(stage_cuda_libraries(out,bin/'nvcc.exe'))==3
    assert len(stage_cuda_libraries(out,bin/'nvcc.exe'))==3
    (out/'cublas64_13.dll').write_bytes(b'bad')
    with pytest.raises(ContractError,match='conflicting'):stage_cuda_libraries(out,bin/'nvcc.exe')


def test_cuda_runtime_dll_ambiguity(tmp_path):
    bin=tmp_path/'bin';bin.mkdir();(bin/'nvcc.exe').write_bytes(b'compiler');out=tmp_path/'out';out.mkdir()
    (bin/'cudart64_12.dll').write_bytes(b'a');(bin/'cudart64_13.dll').write_bytes(b'b')
    with pytest.raises(ContractError,match='ambiguous'):stage_cuda_libraries(out,bin/'nvcc.exe')


def test_worker_and_architect_manifest_exact_pins():
    from alie.model_fetch import model_record
    for n in ('worker','qwen4-iq4xs','ornith35-q4km'):
        m=mod.make_manifest(n,[],[]);expected=model_record(n)
        assert m['model_files']==expected['files'] and m['model_revision']==expected['revision']
        assert m['runtime_commit']==mod.RUNTIMES[mod.CORE[0]][0]


def test_setup_refuses_non_windows(tmp_path,monkeypatch):
    monkeypatch.setattr(mod.platform,'system',lambda:'Linux')
    with pytest.raises(ContractError,match='native Windows'):mod.install(tmp_path,tmp_path/'work')


def test_setup_refuses_wrong_host_and_records_blocker(tmp_path,monkeypatch):
    monkeypatch.setattr(mod.platform,'system',lambda:'Windows');monkeypatch.setattr(mod.platform,'machine',lambda:'AMD64')
    def fail(_):raise ContractError('target absent')
    monkeypatch.setattr(mod,'target_gpu',fail)
    with pytest.raises(ContractError,match='target absent'):mod.install(tmp_path,tmp_path/'work')
    r=read_json(tmp_path/'work'/'install.json');assert r['status']=='blocked' and not r['production_approved']


def test_install_verified_artifact_resume_and_never_launches(tmp_path,monkeypatch):
    repo=tmp_path/'repo';repo.mkdir();work=tmp_path/'work';work.mkdir(); artifact=work/'artifacts';artifact.mkdir()
    model=artifact/'worker.gguf';model.write_bytes(b'GGUFsynthetic')
    rec={'source':'test','revision':'a'*40,'quantization':'Q6_K','files':[{'path':model.name,'bytes':model.stat().st_size,'sha256':sha256_file(model)}]}
    monkeypatch.setattr(mod,'model_record',lambda n:rec)
    monkeypatch.setattr(mod.platform,'system',lambda:'Windows');monkeypatch.setattr(mod.platform,'machine',lambda:'AMD64')
    host={'os':'Windows','release':'test','cpu':'test','logical_cpus':4,'ram_total':16*mod.GIB,'gpus':[{'uuid':'GPU-test','name':'RTX 3060','driver':'test','vram_total':12*mod.GIB}]}
    monkeypatch.setattr(mod,'target_gpu',lambda _:(host,'GPU-test'));monkeypatch.setattr(mod.shutil,'which',lambda _: 'tool')
    from collections import namedtuple
    monkeypatch.setattr(mod.shutil,'disk_usage',lambda _:namedtuple('Disk','total used free')(100*mod.GIB,0,100*mod.GIB))
    monkeypatch.setattr(mod,'restore_core',lambda *args:(repo,{}))
    for name in ('llama-server.exe','llama-swap.exe'):(repo/name).write_bytes(name.encode())
    monkeypatch.setattr(mod,'build_or_resume',lambda src,cat,name,*args:[repo/(mod.RUNTIMES[name][1]+'.exe')])
    monkeypatch.setattr(mod,'native_precheck',lambda *a:{'cuda_devices':{'exit_code':0}})
    monkeypatch.setattr(mod,'fetch_model',lambda *a:pytest.fail('cached weights must not be fetched'))
    out=mod.install(repo,work);assert out['status']=='installed_unqualified' and not out['runtime_start_authorized']
    assert read_json(work/'worker.manifest.json')['model_files']==rec['files']
    assert mod.install(repo,work)['stages']['worker']['cached']
    model.write_bytes(b'GGUFcorrupted')
    with pytest.raises(ContractError):mod.install(repo,work)
    assert read_json(work/'install.json')['status']=='blocked'
