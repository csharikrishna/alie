"""Frozen read-only engineering reasoning evaluation against the local LAB API.

This is not an autonomous coding benchmark: it never writes code or executes
model output. Only synthetic snippets are sent, with exact answer oracles.
"""
import argparse
import getpass
import json
import os
from pathlib import Path
from .common import ContractError, atomic_write, canonical, digest, require_sha, reject_link
from .knowledge_cli import read_json_bounded
from .m5_checks import health_identity, validate_completion_metrics
from .probe import local_client, bounded_json, chat, TextMismatch
from .profiles import exact

CATEGORIES=('python','sql','api','concurrency','security','retrieval')


def validate_suite(suite):
    exact(suite,('schema','cases'))
    if type(suite['schema']) is not int or suite['schema']!=1 or not isinstance(suite['cases'],list) or len(suite['cases'])!=30:raise ContractError('invalid engineering evaluation suite')
    ids=set();counts={c:0 for c in CATEGORIES}
    for row in suite['cases']:
        exact(row,('id','category','prompt','answer'))
        if row['category'] not in counts or not isinstance(row['id'],str) or not row['id'].isascii() or not row['id'].isalnum() or row['id'] in ids:raise ContractError('invalid case identity')
        ids.add(row['id']);counts[row['category']]+=1
        for k,limit in (('prompt',4096),('answer',128)):
            if not isinstance(row[k],str) or not row[k].strip() or len(row[k].encode('utf-8'))>limit:raise ContractError('invalid case text')
    if any(v!=5 for v in counts.values()):raise ContractError('invalid category balance')
    return suite


def evaluate(port,key,suite,report,*,alias='local-worker',release_id=None):
    validate_suite(suite)
    if alias not in ('local-worker','local-architect'):raise ContractError('unsupported engineering evaluation alias')
    if release_id is not None:require_sha(release_id)
    # Validate all inputs before creating any evidence or sending requests.
    if type(port) is not int or not 1024<=port<=65535 or not isinstance(key,str) or not key:raise ContractError('invalid local connection')
    report=Path(report).absolute()
    for path in (report,*report.parents):reject_link(path)
    if report.exists():raise ContractError('engineering evaluation report must be new')
    result={'schema':1,'mode':'LAB_ONLY','suite_hash':digest(suite),'alias':alias,'release_id':release_id,'planned':30,'completed':False,'correct':0,'incorrect':0,'rows':[],'error_type':None,'production_approved':False,'review_eligible':False,'limitations':['Exact-answer synthetic reasoning only; no repository edits, tool execution or autonomous engineering success.','No model or hardware performance comparison inferred.']}
    def save():atomic_write(report,canonical(result))
    save()
    try:
        with local_client(port,key) as client:
            with client.stream('GET','/health') as r:h=bounded_json(r)
            plan=require_sha(h['plan_id']);host=require_sha(h['host_hash']);ident=health_identity(client,plan,host)
            with client.stream('GET','/v1/models') as r:catalog=bounded_json(r)
            if alias not in [x['id'] for x in catalog['data']]:raise ContractError('model not in active catalog')
            result.update(plan_id=plan,host_hash=host,identity=ident);save()
            for case in suite['cases']:
                if health_identity(client,plan,host)!=ident:raise ContractError('lab restarted during engineering evaluation')
                payload={'model':alias,'messages':[{'role':'system','content':'Answer the synthetic engineering question. Output only the requested answer, without explanation or formatting.'},{'role':'user','content':case['prompt']}],'stream':True,'stream_options':{'include_usage':True},'max_tokens':128,'temperature':0}
                row={'id':case['id'],'category':case['category'],'request_hash':digest(payload),'status':'running'};result['rows'].append(row);save()
                try:
                    metrics=chat(client,payload,expected_text=case['answer']);correct=True
                except TextMismatch as e:
                    metrics=e.metrics;correct=False
                # A wrong answer may end at the output ceiling; it is still a
                # scored failure, not a pass. Validate accounting independently.
                if not correct and isinstance(metrics,dict) and metrics.get('finish_reason')=='length':
                    validate_completion_metrics(dict(metrics,finish_reason='stop'),payload)
                else:validate_completion_metrics(metrics,payload)
                if health_identity(client,plan,host)!=ident:raise ContractError('lab restarted during engineering evaluation')
                row.update(status='correct' if correct else 'incorrect',metrics=metrics)
                result['correct' if correct else 'incorrect']+=1;save()
            result['completed']=True
    except BaseException as e:
        result['error_type']=type(e).__name__
        if result['rows'] and result['rows'][-1]['status']=='running':result['rows'][-1]['status']='failed_or_interrupted'
        if not isinstance(e,Exception):raise
    finally:save()
    return result


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--suite',type=Path,default=Path('config/engineering-reasoning-v1.json'));p.add_argument('--report',type=Path,required=True);p.add_argument('--port',type=int,default=8090);p.add_argument('--alias',choices=['local-worker','local-architect'],default='local-worker');p.add_argument('--release-id');p.add_argument('--isolated-lab',action='store_true',required=True);a=p.parse_args(argv)
    try:
        suite=read_json_bounded(a.suite);validate_suite(suite)
        key=os.environ.get('ALIE_LAB_KEY') or getpass.getpass('Private lab key: ')
        result=evaluate(a.port,key,suite,a.report,alias=a.alias,release_id=a.release_id)
        print(json.dumps(result,indent=2));return 0 if result['completed'] else 1
    except (ValueError,OSError) as e:print(str(e));return 1


def summarize_evaluation(result):
    """Deterministic per-category accuracy, failure modes, and tokens per correct task."""
    if not isinstance(result, dict) or not isinstance(result.get('rows'), list):
        raise ContractError('evaluation result dict with rows required')
    by_category = {c: {'correct': 0, 'incorrect': 0, 'other': 0} for c in CATEGORIES}
    total_prompt = total_completion = 0
    truncations = 0
    for row in result['rows']:
        cat = row.get('category')
        bucket = by_category.setdefault(cat, {'correct': 0, 'incorrect': 0, 'other': 0})
        status = row.get('status')
        if status == 'correct':
            bucket['correct'] += 1
        elif status == 'incorrect':
            bucket['incorrect'] += 1
        else:
            bucket['other'] += 1
        metrics = row.get('metrics')
        if isinstance(metrics, dict):
            if metrics.get('finish_reason') == 'length':
                truncations += 1
            usage = metrics.get('usage')
            if isinstance(usage, dict):
                total_prompt += int(usage.get('prompt_tokens') or 0)
                total_completion += int(usage.get('completion_tokens') or 0)
    correct = int(result.get('correct') or 0)
    total_tokens = total_prompt + total_completion
    return {
        'schema': 1,
        'alias': result.get('alias'),
        'completed': bool(result.get('completed')),
        'correct': correct,
        'incorrect': int(result.get('incorrect') or 0),
        'accuracy': correct / len(result['rows']) if result['rows'] else 0.0,
        'by_category': by_category,
        'truncations': truncations,
        'total_prompt_tokens': total_prompt,
        'total_completion_tokens': total_completion,
        'tokens_per_successful_task': (total_tokens / correct) if correct > 0 else None,
    }


if __name__=='__main__':raise SystemExit(main())
