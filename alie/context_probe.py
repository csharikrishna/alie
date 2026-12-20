"""Measure a caller-provided populated-context fixture against the actual gateway.
No token guessing, automatic replay, tool execution, or physical qualification claim.
"""
from .common import ContractError,digest
from .profiles import exact,integer
from .probe import chat,local_client,bounded_json
from .m5_checks import health_identity


def run_context(client,fixture,plan_id,host_hash):
    exact(fixture,('schema','alias','context','max_tokens','target_input_tokens','messages','expected_text'))
    if type(fixture['schema']) is not int or fixture['schema']!=1 or fixture['alias'] not in ('local-worker','local-architect'):raise ContractError('invalid context fixture')
    from .hardware_profiles import CONTEXTS,LEGACY_CONTEXTS
    ctx=integer(fixture['context'],1024,32768)
    if ctx not in CONTEXTS or (ctx not in LEGACY_CONTEXTS and fixture['alias']!='local-worker'):raise ContractError('invalid context tier')
    output=integer(fixture['max_tokens'],1,min(512 if ctx not in LEGACY_CONTEXTS else 4096,ctx-1));target=integer(fixture['target_input_tokens'],1,ctx-output)
    if not isinstance(fixture['expected_text'],str) or not fixture['expected_text'] or len(fixture['expected_text'].encode())>4096:raise ContractError('invalid expected text')
    messages=fixture['messages']
    if not isinstance(messages,list) or not messages or len(messages)>1024:raise ContractError('invalid messages')
    ident=health_identity(client,plan_id,host_hash)
    # Low-context evidence must be tied to the actual live profile. For legacy
    # callers also verify it when using a real client; old fixture adapters may
    # not expose the new authenticated diagnostic fields.
    if client is not None or ctx not in LEGACY_CONTEXTS:
        with client.stream('GET','/health') as response:h=bounded_json(response)
        limits=h.get('profile_contexts',{}).get(fixture['alias'],{})
        if h.get('plan_id')!=plan_id or h.get('host_hash')!=host_hash or h.get('instance_id')!=ident['instance_id'] or h.get('epoch')!=ident['epoch'] or h.get('busy') is not False or limits.get('context')!=ctx or integer(limits.get('output'),1,ctx-1)<output:
            raise ContractError('fixture context differs from active reviewed profile')
    body={'model':fixture['alias'],'messages':messages,'max_tokens':output,'stream':True,'stream_options':{'include_usage':True},'temperature':0}
    metrics=chat(client,body,expected_text=fixture['expected_text'])
    if health_identity(client,plan_id,host_hash)!=ident:raise ContractError('service instance changed')
    usage=metrics.get('usage')
    if not isinstance(usage,dict):raise ContractError('missing native usage')
    observed=integer(usage.get('prompt_tokens'),1);completion=integer(usage.get('completion_tokens'),1,output)
    passed=target<=observed<=ctx-output
    return {'schema':1,'mode':'LAB_ONLY','fixture_hash':digest(fixture),'request_hash':digest(body),'plan_id':plan_id,'host_hash':host_hash,'identity':ident,'alias':fixture['alias'],'context':ctx,'target_input_tokens':target,'observed_input_tokens':observed,'completion_tokens':completion,'passed':passed,'metrics':metrics,'production_approved':False,'limitations':['Actual API usage only; no physical evidence authenticity or coding-quality claim.','Use a fixture near the complete configured context budget and independently verify telemetry.']}


def run(port,key,fixture,plan_id,host_hash):
    with local_client(port,key) as client:return run_context(client,fixture,plan_id,host_hash)


def probe_evidence_entry(probe_result):
    """Extract a normalized evidence record from a context_probe result for context_selection."""
    if not isinstance(probe_result, dict) or probe_result.get('schema') != 1:
        raise ContractError('invalid context probe result')
    return {
        'context': integer(probe_result['context'], 1024, 1048576),
        'observed_input_tokens': integer(probe_result['observed_input_tokens'], 1),
        'completion_tokens': integer(probe_result['completion_tokens'], 1),
        'passed': probe_result.get('passed') is True,
        'stable': True,
        'fixture_hash': probe_result.get('fixture_hash'),
    }
