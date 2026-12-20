"""Actual gateway request measurements; no fabricated coding or physical approval."""
import time,statistics
from .probe import local_client,chat,TOOL
from .common import ContractError,digest
from .profiles import integer
from .m5_checks import validate_completion_metrics


def benchmark_payload(alias,kind,i,max_tokens=128):
    payload={'model':alias,'messages':[{'role':'user','content':f'Case {i}: Reply with OK.' if kind=='text' else f'Case {i}: Call lookup_demo with key alpha.'}],'max_tokens':max_tokens if kind=='text' else 512,'stream':True,'stream_options':{'include_usage':True},'temperature':0}
    if kind=='tool':payload.update(tools=[TOOL],tool_choice={'type':'function','function':{'name':'lookup_demo'}})
    return payload


def benchmark(port,key,alias,prompts=30,tools=100,max_tokens=128):
    integer(prompts,1,100);integer(tools,0,200);integer(max_tokens,64,1024)
    if alias not in ('local-worker','local-architect'):raise ContractError('unknown alias')
    rows=[]
    with local_client(port,key) as c:
        for kind,n in [('text',prompts),('tool',tools)]:
            for i in range(n):
                payload=benchmark_payload(alias,kind,i,max_tokens)
                try:
                    result=chat(c,payload,expected_text='OK' if kind=='text' else None)
                    validate_completion_metrics(result,payload)
                    rows.append({'kind':kind,'case':i,'request_hash':digest(payload),'passed':True,**result})
                except Exception as e:
                    rows.append({'kind':kind,'case':i,'passed':False,'error_type':type(e).__name__})
                    return summarize(rows,prompts,tools,False)
    return summarize(rows,prompts,tools,True)


def summarize(rows,prompts,tools,finished):
    times=sorted(r['first_payload_s'] for r in rows if r['passed'] and r.get('first_payload_s') is not None)
    rates=[]
    for r in rows:
        if not r['passed'] or not r.get('usage') or r.get('elapsed_s',0)<=0:continue
        # End-to-end delivered tokens / total wall time, NOT ordinary decode rate.
        rates.append(r['usage']['completion_tokens']/r['elapsed_s'])
    return {'mode':'LAB_ONLY','completed':finished,'planned_text':prompts,'planned_tool':tools,'rows':rows,'p95_first_payload_s':times[max(0,(95*len(times)+99)//100-1)] if times else None,'median_end_to_end_output_tps':statistics.median(rates) if rates else None,'tool_valid':sum(r['kind']=='tool' and r['passed'] for r in rows),'production_approved':False,'limitations':['No coding task success or physical WDDM evidence inferred','End-to-end throughput includes prefill, scheduling and verification','Tool fragments intentionally held pending full validation']}
