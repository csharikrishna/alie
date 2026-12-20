from pathlib import Path
import yaml
import pytest
from alie.common import ContractError,digest
from alie.m5_release import inventory,verify
from test_m5 import make_source


def test_ci_workflow_is_manifest_verified(tmp_path):
    source=tmp_path/'source';make_source(source,1)
    path=source/'.github/workflows/ci.yml';path.parent.mkdir(parents=True);path.write_text('name: fixture')
    manifest=inventory(source);assert '.github/workflows/ci.yml' in {r['path'] for r in manifest['files']}
    assert verify(source,manifest,digest(manifest))==digest(manifest)
    path.write_text('name: changed')
    with pytest.raises(ContractError):verify(source,manifest,digest(manifest))


def test_workflow_uses_read_only_and_pinned_actions():
    path=Path(__file__).resolve().parents[1]/'.github/workflows/ci.yml'
    data=yaml.safe_load(path.read_text())
    assert data['permissions']=={'contents':'read'}
    assert 'pull_request_target' not in data['on']
    import re
    for job in data['jobs'].values():
        for step in job['steps']:
            if 'uses' in step:assert re.fullmatch(r'[\w-]+/[\w-]+@[a-f0-9]{40}',step['uses'])
