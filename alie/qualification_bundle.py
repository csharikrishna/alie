"""Read-only verification of a completed desktop evidence inventory.

The independently retained digest binds bytes, not the truth of measurements.
Neither collection nor verification authorizes inference or production.
"""
from pathlib import Path
import argparse
import json
import re
from .common import ContractError, atomic_write, canonical, digest, require_sha, reject_link, sha256_file
from .knowledge_cli import read_json_bounded
from .profiles import exact, integer, number
from .m5_checks import security_evidence_valid, validate_completion_metrics
from .lab_bench import benchmark_payload
from .m5_acceptance import soak_reasons

MAX_BYTES=64*1024**2
STAGE=re.compile(r'(?:security|local-worker-bench|local-architect-bench|switching|context-[1-9][0-9]?|soak)\Z')


def _root(root):
    root=Path(root).absolute()
    for part in (root,*root.parents):reject_link(part)
    if not root.is_dir():raise ContractError('qualification directory missing')
    return root


def _file(root,name):
    if not isinstance(name,str) or not re.fullmatch(r'[a-zA-Z0-9-]+\.json',name):raise ContractError('invalid evidence filename')
    path=root/name;reject_link(path)
    if not path.is_file() or path.stat().st_nlink!=1 or not 0<path.stat().st_size<=MAX_BYTES:raise ContractError('missing or aliased qualification evidence')
    return path


def _inventory(root, *, sealed):
    summary=read_json_bounded(_file(root,'summary.json'))
    if not isinstance(summary,dict) or type(summary.get('schema')) is not int or summary['schema']!=1 or summary.get('mode')!='LAB_ONLY' or summary.get('completed') is not True or summary.get('production_approved') is not False or summary.get('review_eligible') is not False:
        raise ContractError('qualification collection incomplete or invalid')
    exact(summary['identity'],('instance_id','epoch'));require_sha(summary['identity']['instance_id'],32);integer(summary['identity']['epoch'],1)
    for k in ('plan_id','host_hash'):require_sha(summary[k])
    release=summary.get('release_id')
    if release is not None:require_sha(release)
    aliases=summary['aliases']
    if aliases not in (['local-worker'],['local-worker','local-architect']):raise ContractError('invalid qualification aliases')
    smoke=summary.get('smoke');duration=summary.get('soak_seconds');count=summary.get('context_fixtures')
    if type(smoke) is not bool or type(duration) is not int or duration not in (0,1800,28800,86400):raise ContractError('invalid collection scope')
    integer(count,0,32)
    expected=['security',*[a+'-bench' for a in aliases]]+(['switching'] if len(aliases)==2 else [])+[f'context-{i+1}' for i in range(count)]+(['soak'] if duration else [])
    stages=summary.get('stages')
    if not isinstance(stages,list) or len(stages)!=len(expected):raise ContractError('incomplete stage inventory')
    names=['summary.json']
    for row,name in zip(stages,expected):
        exact(row,('stage','status','started','ended'))
        if not STAGE.fullmatch(name) or row['stage']!=name or row['status']!='passed':raise ContractError('invalid stage sequence')
        started=number(row['started']);number(row['ended'],started)
        # Wall clock may be adjusted between stages. Duration evidence is monotonic in individual probes.
        path=_file(root,name+'.json');names.append(path.name)
        obj=read_json_bounded(path,MAX_BYTES)
        if not isinstance(obj,dict) or obj.get('production_approved') is True:raise ContractError('invalid stage result')
        if name=='security':
            if not security_evidence_valid(obj):raise ContractError('invalid security result')
        elif name.startswith('context-'):
            if obj.get('passed') is not True or obj.get('plan_id')!=summary['plan_id'] or obj.get('host_hash')!=summary['host_hash'] or obj.get('identity')!=summary['identity'] or obj.get('alias') not in aliases:raise ContractError('context stage did not pass or identity differs')
        elif obj.get('completed') is not True:raise ContractError('incomplete stage result')
        if name=='soak':
            if obj.get('plan_id')!=summary['plan_id'] or obj.get('host_hash')!=summary['host_hash'] or obj.get('identity')!=summary['identity'] or obj.get('dual') is not (len(aliases)==2) or obj.get('duration_target_s')!=duration or number(obj.get('elapsed_s'))<duration or obj.get('error_type') is not None:
                raise ContractError('soak scope or identity mismatch')
            if soak_reasons(obj,summary['plan_id'],summary['host_hash'],len(aliases)==2,minimum_duration=duration):raise ContractError('soak evidence incomplete')
        if name.endswith('-bench'):
            text_count=2 if smoke else 30;tool_count=2 if smoke else 100
            if obj.get('planned_text')!=text_count or obj.get('planned_tool')!=tool_count or obj.get('tool_valid')!=tool_count or not isinstance(obj.get('rows'),list) or len(obj['rows'])!=text_count+tool_count or any(not isinstance(r,dict) or r.get('passed') is not True for r in obj['rows']):raise ContractError('incomplete benchmark evidence')
            alias=name.removesuffix('-bench')
            for index,r in enumerate(obj['rows']):
                kind='text' if index<text_count else 'tool';case=index if kind=='text' else index-text_count
                payload=benchmark_payload(alias,kind,case)
                if r.get('kind')!=kind or type(r.get('case')) is not int or r['case']!=case or r.get('request_hash')!=digest(payload):raise ContractError('benchmark request identity mismatch')
                validate_completion_metrics(r,payload)
    expected_names=set(names)|({'evidence.manifest.json'} if sealed else set())
    if {p.name for p in root.iterdir()}!=expected_names:raise ContractError('unexpected qualification inventory')
    files=[{'path':name,'bytes':_file(root,name).stat().st_size,'sha256':sha256_file(_file(root,name))} for name in sorted(names)]
    return {'schema':1,'kind':'desktop_evidence','release_id':release,'scope':'smoke' if smoke else ('sustained' if duration>=28800 else 'preliminary'),'files':files,'production_approved':False,'review_eligible':False}


def seal(root):
    root=_root(root);manifest=_inventory(root,sealed=False)
    atomic_write(root/'evidence.manifest.json',canonical(manifest))
    return verify(root,digest(manifest))


def verify(root,expected):
    root=_root(root);require_sha(expected)
    p=root/'evidence.manifest.json';reject_link(p)
    if not p.is_file() or p.stat().st_nlink!=1:raise ContractError('missing or aliased evidence manifest')
    manifest=read_json_bounded(p,1024**2)
    if digest(manifest)!=expected or manifest!=_inventory(root,sealed=True):raise ContractError('qualification manifest mismatch')
    return {'manifest_id':expected,'files_verified':len(manifest['files']),'release_id':manifest['release_id'],'scope':manifest['scope'],'review_eligible':False,'production_approved':False,'limitations':['Byte integrity only; independent physical and security evidence review required.']}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--root',type=Path,required=True);p.add_argument('--expected',required=True);a=p.parse_args(argv)
    try:print(json.dumps(verify(a.root,a.expected),indent=2));return 0
    except (OSError,ValueError,KeyError,TypeError) as e:print(str(e));return 1

if __name__=='__main__':raise SystemExit(main())
