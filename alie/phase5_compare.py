"""Compare reviewed ALIE source releases with identical bounded software workloads.
No model downloads, external search, live user state or hardware qualification.
Run from a trusted harness release; both compared trees must be clean and reviewed.
"""
import argparse
import json
import math
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile

from .common import ContractError, digest, reject_link, require_sha, sha256_file, strict_json
from .m5_release import verify_clean
from .resource_profile import write_report


EXPECTED_CASES=frozenset({*(f'archive_{n}' for n in (100,1000,10000)),
                          *(f'recall_{n}' for n in (100,1000,10000)),
                          *(f'citation_{n}' for n in (1000,10000,40000)),
                          *(f'normalize_{n}' for n in (1000,200000)),
                          *(f'overview_{n}' for n in (16,64)),
                          *(f'{kind}_{n}' for kind in ('lexical','hybrid') for n in (100,1000)),
                          'backup_restore','gateway_text','fresh_cli_version'})


def source_identity(root, expected):
    root = Path(root).absolute()
    require_sha(expected)
    manifest_path = root / 'release.manifest.json'
    for p in (manifest_path, root, *root.parents):
        reject_link(p)
    if not manifest_path.is_file() or manifest_path.stat().st_size > 1024**2:
        raise ContractError('reviewed release manifest required')
    manifest = strict_json(manifest_path.read_bytes())
    verify_clean(root, manifest, expected)
    # Exclude only audit/docs from executable identity, so recording evidence in
    # the final release does not create a self-referential manifest dependency.
    return {'manifest_id': expected, 'execution_inventory_id': digest([
        f for f in manifest['files'] if not f['path'].startswith(('audit/', 'docs/'))
    ]), 'files': len(manifest['files'])}


def _positive(value):
    return type(value) in (int, float) and math.isfinite(value) and value > 0


def compare_cases(before, after):
    """Never label unequal outputs or missing evidence as performance wins."""
    if not isinstance(before, dict) or not isinstance(after, dict):
        raise ContractError('invalid benchmark case inventory')
    rows = {}
    for name in sorted(set(before) | set(after)):
        a, b = before.get(name), after.get(name)
        if not isinstance(a, dict) or not isinstance(b, dict):
            rows[name] = {'status': 'unsupported_or_missing'}
            continue
        if a.get('output') is None or b.get('output') is None:
            rows[name] = {'status': 'not_comparable_missing_output'}
            continue
        if digest(a['output']) != digest(b['output']):
            rows[name] = {'status': 'output_mismatch'}
            continue
        x, y = a.get('median_wall_s'), b.get('median_wall_s')
        if (not _positive(x) or not _positive(y) or not _positive(x/y)
                or any(not isinstance(v.get('wall_s'),list) or not 3<=len(v['wall_s'])<=100
                       or not all(_positive(t) for t in v['wall_s'])
                       or statistics.median(v['wall_s'])!=v['median_wall_s'] for v in (a,b))):
            rows[name] = {'status': 'not_comparable_invalid_timing'}
            continue
        row = {'status': 'comparable', 'before_s': x, 'after_s': y,
               'speedup': x/y, 'output': a['output']}
        for field in ('python_peak_traced_bytes', 'sql_statements', 'checkpoint_validations',
                      'individual_message_hashes', 'rss_bytes', 'database_bytes'):
            va, vb = a.get(field), b.get(field)
            if type(va) is int and type(vb) is int and min(va, vb) >= 0:
                row[field] = {'before': va, 'after': vb}
        rows[name] = row
    return rows


def _worker(root, harness, output, extension):
    # Isolated interpreter: explicit reviewed source, not ambient PYTHONPATH.
    # The harness is loaded by exact path from the trusted controlling release.
    bootstrap = ('import sys,runpy; sys.path.insert(0,sys.argv[1]); '
                 'p=sys.argv[2]; sys.argv=[p,*sys.argv[3:]]; runpy.run_path(p,run_name="__main__")')
    args = [sys.executable, '-I', '-B', '-c', bootstrap, str(root), str(harness), '--out', str(output), '--extension', str(extension)]
    env = {k:v for k,v in os.environ.items() if not k.upper().startswith(('ALIE_', 'PYTHON'))}
    env.update(PYTHONDONTWRITEBYTECODE='1', PYTEST_DISABLE_PLUGIN_AUTOLOAD='1')
    env.pop('PYTHONPATH', None); env.pop('PYTEST_ADDOPTS', None); env.pop('PYTEST_PLUGINS', None)
    proc = subprocess.run(args, cwd=root, env=env, stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL, timeout=240, check=False)
    if proc.returncode or not output.is_file() or output.stat().st_size > 8*1024**2:
        raise ContractError('software workload subprocess failed; no comparison issued')
    return strict_json(output.read_bytes())


def run(baseline, baseline_id, candidate, candidate_id, extension, extension_sha):
    baseline, candidate, extension = map(lambda p: Path(p).absolute(), (baseline,candidate,extension))
    if baseline == candidate or baseline.is_relative_to(candidate) or candidate.is_relative_to(baseline):
        raise ContractError('distinct non-nested reviewed source trees required')
    require_sha(extension_sha)
    for p in (extension,*extension.parents):reject_link(p)
    if not extension.is_file() or extension.stat().st_nlink!=1 or sha256_file(extension)!=extension_sha:
        raise ContractError('native extension digest mismatch')
    a = source_identity(baseline, baseline_id); b = source_identity(candidate, candidate_id)
    if sha256_file(baseline/'tests'/'test_lab.py') != sha256_file(candidate/'tests'/'test_lab.py'):
        raise ContractError('gateway fixture differs between releases')
    harness = Path(__file__).with_name('phase5_workloads.py').absolute()
    with tempfile.TemporaryDirectory(prefix='alie-phase5-') as tmp:
        path = Path(tmp)
        old = _worker(baseline,harness,path/'baseline.json',extension)
        new = _worker(candidate,harness,path/'candidate.json',extension)
    if a != source_identity(baseline, baseline_id) or b != source_identity(candidate, candidate_id) or sha256_file(extension)!=extension_sha:
        raise ContractError('comparison inputs changed during execution')
    for key in ('python','sqlite','platform','harness_sha256','gateway_harness_sha256','extension_sha256'):
        if old.get(key) is None or old[key] != new.get(key):raise ContractError('comparison environment mismatch')
    if old['harness_sha256']!=sha256_file(harness) or old['extension_sha256']!=extension_sha or old['gateway_harness_sha256']!=sha256_file(harness.with_name('phase3_gateway_bench.py')):
        raise ContractError('comparison identity mismatch')
    if any(not isinstance(r.get('cases'),dict) or set(r['cases'])!=EXPECTED_CASES for r in (old,new)):
        raise ContractError('incomplete fixed workload inventory')
    rows=compare_cases(old['cases'],new['cases'])
    return {'schema':1,'scope':'software-only; identical synthetic workloads; no physical inference',
            'baseline':a,'candidate':b,'baseline_results':old,'candidate_results':new,'comparisons':rows,
            'equivalent_outputs':bool(rows) and all(x['status']=='comparable' for x in rows.values()),
            'physical_inference':'not_executed','production_approved':False,
            'limitations':['Sequential shared-host timing is indicative, not a CI threshold.','Mock embedding vectors are not neural-model quality evidence.','RAM allocation peaks are Python tracemalloc, not model or GPU allocations.']}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('baseline','candidate','extension','out'):p.add_argument('--'+key,type=Path,required=True)
    for key in ('baseline-id','candidate-id','extension-sha'):p.add_argument('--'+key,required=True)
    p.add_argument('--reviewed-sources',action='store_true',required=True)
    a=p.parse_args(argv)
    try:
        out=a.out.absolute()
        for q in (out,*out.parents):reject_link(q)
        if out.exists() or any(out.is_relative_to(root.absolute()) for root in (a.baseline,a.candidate)):
            raise ContractError('new evidence path outside compared releases required')
        result=run(a.baseline,a.baseline_id,a.candidate,a.candidate_id,a.extension,a.extension_sha)
        write_report(out,result)
        print(json.dumps({'comparisons':len(result['comparisons']),'equivalent_outputs':result['equivalent_outputs'],'production_approved':False}))
        return 0 if result['equivalent_outputs'] else 1
    except (OSError,ValueError,KeyError,TypeError,subprocess.SubprocessError) as e:
        print(type(e).__name__+': '+str(e)[:200],file=sys.stderr);return 1

if __name__=='__main__':raise SystemExit(main())
