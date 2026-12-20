"""Finalization regressions: no physical hardware or external downloads."""
import json
import pytest
from alie.common import ContractError, canonical
from alie.zcode_compat import (
    ZCodeCompatConfig, ContextBudgetError, adapt_request, budget_context,
    validate_authoritative_schema, validate_tool_arguments, select_tools,
)
from test_zcode_compat import _light_profile, _tool
from alie.lab_service import _validate_compat_terminal

def test_protected_roles_ignore_untrusted_category():
    msgs=[{'role':'system','x_alie_category':'memory','content':'X'*16000},
          {'role':'user','content':'Current task'}]
    with pytest.raises(ContextBudgetError):
        budget_context(msgs,[],_light_profile(),allow_reconstruction=True)

def test_current_tool_result_not_truncated():
    msgs=[{'role':'user','content':'Read full output'},
          {'role':'assistant','content':None,'tool_calls':[{'id':'c','type':'function','function':{'name':'Read','arguments':'{}'}}]},
          {'role':'tool','tool_call_id':'c','content':'X'*18000}]
    with pytest.raises(ContextBudgetError):
        budget_context(msgs,[],_light_profile(),allow_reconstruction=True,reconstruct_tool_results=True)

def test_no_lossy_reconstruction_by_default():
    msgs=[{'role':'user','content':'X'*16000},{'role':'user','content':'Current task'}]
    with pytest.raises(ContextBudgetError):
        adapt_request({'model':'local-worker','messages':msgs},_light_profile())

def test_required_choice_never_downgraded():
    with pytest.raises(ContractError,match='required tool unavailable'):
        select_tools([_tool('Grep')],[],_light_profile(),
                     tool_choice={'type':'function','function':{'name':'Grep'}})

def test_cache_not_mutable_by_caller():
    from alie.zcode_compat import _get_validator
    schema={'type':'object','properties':{'x':{'type':'integer'}},'required':['x']}
    original=json.loads(json.dumps(schema))
    _get_validator(schema)
    schema['properties']['x']['type']='string'
    assert validate_tool_arguments('Read',{'x':1},{'Read':original})=={'x':1}
    with pytest.raises(ContractError):
        validate_tool_arguments('Read',{'x':'unsafe'},{'Read':original})

@pytest.mark.parametrize('schema',[
    {'type':'object','patternProperties':{'(a+)+$':{'type':'string'}}},
    {'type':'object','not':{'$ref':'https://invalid.example/schema'}},
    {'type':'object','properties':{'x':{'type':'string','pattern':'(a|aa)+$'}}},
    {'type':'object','$schema':'https://json-schema.org/draft-07/schema#'},
],ids=['regex-hidden','nested-ref','ambiguous-regex','dialect'])
def test_unreviewed_authoritative_schema_rejected(schema):
    with pytest.raises(ContractError):
        validate_authoritative_schema(schema)

def test_authoritative_format_enforced():
    schema=validate_authoritative_schema({'type':'object','properties':{'x':{'type':'string','format':'ipv4'}},'required':['x']})
    with pytest.raises(ContractError):
        validate_tool_arguments('Read',{'x':'invalid'},{'Read':schema})

def test_stream_validates_complete_arguments():
    schema=validate_authoritative_schema({'type':'object','properties':{'x':{'type':'integer'}},'required':['x']})
    def events(arg):
        return [canonical({'choices':[{'delta':{'tool_calls':[{'index':0,'function':{'name':'Read','arguments':part}}]}}]}).decode()
                for part in [arg[:4],arg[4:]]]+['[DONE]']
    # name fragments appear once, as in the native stream.
    def stream(arg):
        e=events(arg); obj=json.loads(e[1]); obj['choices'][0]['delta']['tool_calls'][0]['function'].pop('name');e[1]=json.dumps(obj);return e
    _validate_compat_terminal(stream('{"x":1}'),{'Read':schema})
    with pytest.raises(ContractError):
        _validate_compat_terminal(stream('{"x":"invalid"}'),{'Read':schema})

def test_compat4_skips_unused_schema_validation(monkeypatch):
    from alie import zcode_compat as compat
    tools=[_tool('Read'),_tool('Edit'),_tool('Write'),_tool('Bash')]+[_tool(f'Tool{i}') for i in range(51)]
    old=compat.validate_authoritative_schema; calls=[]
    def count(s):calls.append(1);return old(s)
    monkeypatch.setattr(compat,'validate_authoritative_schema',count)
    result=select_tools(tools,[],_light_profile())
    assert result.kept_names==['Read','Edit','Write','Bash']
    assert len(calls)==4

def test_detached_compat_cli_forwarded(monkeypatch,tmp_path):
    from alie import cli,lifecycle_supervisor as sup
    seen=[]
    def start(*a,**kw):seen.append(kw['client_compat']);return {'state':'controller_present'}
    monkeypatch.setattr(sup,'start_detached',start)
    p=tmp_path/'p.json';p.write_text('{}')
    assert cli.main(['start','--work',str(tmp_path),'--peaks',str(p),'--detached','--reviewed-budgets','--client-compat','zcode'])==0
    assert seen==['zcode']

def test_managed_gateway_rejects_text_to_tool_promotion():
    from alie.lab_service import create_app
    with pytest.raises(ContractError,match='text-to-tool promotion'):
        create_app(None,'x'*40,client_compat=ZCodeCompatConfig(allow_structured_tool_tags=True))

# Actual upstream TCP sockets; public ASGI fixture uses the same managed gateway.
from test_lab import upstream, scenario, BODY

def test_compat_stream_never_publishes_invalid_arguments(tmp_path,upstream):
    async def run(c,l,svc,s):
        def tool(pattern):
            return _tool('lookup_demo',params={'type':'object','properties':{'key':{'type':'string','pattern':pattern}},'required':['key']})
        headers={'X-ALIE-Client':'zcode'}
        bad=await c.post('/v1/chat/completions',json=dict(BODY,stream=True,tools=[tool('^[b]+$')]),headers=headers)
        assert 'execution_failed' in bad.text
        assert 'lookup_demo' not in bad.text and '[DONE]' not in bad.text
        assert l.status()['owner'] is None and l.status()['state']=='READY'
        good=await c.post('/v1/chat/completions',json=dict(BODY,stream=True,tools=[tool('^[a-z]+$')]),headers=headers)
        assert 'lookup_demo' in good.text and '[DONE]' in good.text
    scenario(tmp_path,upstream,run)
