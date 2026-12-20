import json, zipfile
import pytest
from alie.common import ContractError, digest, sha256_file
from alie.source_bundle import restore_bundle, tree_inventory
from test_m6 import bundle


def fixture(tmp_path, *, overwrite=False, wrong_manifest=False):
    base,cat,n=bundle(tmp_path);sup=tmp_path/'supp.zip'
    manifest=[{'name':n,'actual_commit':('b' if wrong_manifest else 'a')*40}]
    rel='CMakeLists.txt' if overwrite else 'src/models/test.cpp'
    with zipfile.ZipFile(sup,'w') as z:
        z.writestr('./SOURCE_MANIFEST.json',json.dumps(manifest));z.writestr(n+'/'+rel,'new')
    expected=tmp_path/'expected';expected.mkdir();(expected/'CMakeLists.txt').write_text('project(test)')
    (expected/rel).parent.mkdir(parents=True,exist_ok=True);(expected/rel).write_text('new')
    restored={'schema':1,'base_archive_sha256':cat['archive_sha256'],'supplement_sha256':sha256_file(sup),'manifest_sha256':cat['manifest_sha256'],'snapshots':{n:dict(tree_inventory(expected),commit='a'*40)},'added':{n:1}}
    return base,sup,cat,restored,n


def test_restore(tmp_path):
    b,s,c,r,n=fixture(tmp_path);out=tmp_path/'out'
    report=restore_bundle(b,s,out,c,r,[n]);assert report['added']=={n:1};assert not report['build_verified'];assert (out/n/'src/models/test.cpp').read_text()=='new'
    with pytest.raises(ContractError):restore_bundle(b,s,out,c,r,[n])


@pytest.mark.parametrize('case',['overwrite','wrong_manifest','tamper','bad_tree','bad_commit'])
def test_restore_fail_closed(tmp_path,case):
    b,s,c,r,n=fixture(tmp_path,overwrite=case=='overwrite',wrong_manifest=case=='wrong_manifest');out=tmp_path/'out'
    if case=='tamper':s.write_bytes(s.read_bytes()+b'tamper')
    if case=='bad_tree':r['snapshots'][n]['tree_sha256']='0'*64
    if case=='bad_commit':r['snapshots'][n]['commit']='b'*40
    with pytest.raises(ContractError):restore_bundle(b,s,out,c,r,[n])
    assert not out.exists()
