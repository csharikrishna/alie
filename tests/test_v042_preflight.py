"""Final hardware handoff regressions; no physical model claims."""
import pytest
from alie.common import ContractError
from alie.zcode_compat import adapt_request, select_tools
from test_zcode_compat import _light_profile, _tool
from test_lab import upstream, scenario, BODY

@pytest.mark.parametrize('choice', [{'type':'function','function':None}, {'type':'bad','function':{'name':'Read'}}, 'invalid'], ids=['null-function','wrong-type','invalid-string'])
def test_invalid_choice_not_discarded(choice):
    with pytest.raises(ContractError):
        adapt_request({'model':'local-worker','messages':[{'role':'user','content':'hi'}], 'tool_choice':choice},_light_profile())

@pytest.mark.parametrize('value',[False,{},0,None],ids=['bool','object','int','null'])
def test_invalid_tool_inventory(value):
    with pytest.raises(ContractError):
        adapt_request({'model':'local-worker','messages':[{'role':'user','content':'hi'}], 'tools':value},_light_profile())

def test_unsupported_semantic_field_rejected():
    with pytest.raises(ContractError):
        adapt_request({'model':'local-worker','messages':[{'role':'user','content':'hi'}], 'response_format':{'type':'json_object'}},_light_profile())

def test_invalid_description_is_contract_error():
    t=_tool('Read');t['function']['description']=123
    with pytest.raises(ContractError):select_tools([t],[],_light_profile())

def test_explicit_no_tools_skips_schema_work(monkeypatch):
    from alie import zcode_compat as c
    def forbidden(*args):raise AssertionError('disabled tool schema work')
    monkeypatch.setattr(c,'validate_authoritative_schema',forbidden)
    r=select_tools([_tool('Read')],[],_light_profile(),tool_choice='none')
    assert not r.model_tools and not r.authoritative_schemas

@pytest.mark.parametrize('stream',[False,True])
def test_text_only_preserves_tool_markup(tmp_path,upstream,stream):
    async def run(c,l,svc,s):
        if not stream:
            s.reply=lambda b,base: ({'role':'assistant','content':'Example <tools>literal</tools>'},'stop')
        else:
            svc.runtime.events=_text_events
        r=await c.post('/v1/chat/completions',json=dict(BODY,stream=stream),headers={'X-ALIE-Client':'zcode'})
        assert r.status_code==200
        if not stream:assert r.json()['choices'][0]['message']['content']=='Example <tools>literal</tools>'
        else:assert '[DONE]' in r.text and 'Example <tools>literal</tools>' in r.text
    scenario(tmp_path,upstream,run)

def test_stream_flushes_with_native_identity_before_length_finish(tmp_path,upstream):
    import json
    from alie.common import canonical
    async def run(c,l,svc,s):
        async def events(body,count):
            base={'id':'native123','model':body['model']}
            yield canonical(dict(base,choices=[{'index':0,'delta':{'content':'literal <to'},'finish_reason':None}])).decode()
            yield canonical(dict(base,choices=[{'index':0,'delta':{},'finish_reason':'length'}])).decode()
            yield '[DONE]'
        svc.runtime.events=events
        r=await c.post('/v1/chat/completions',json=dict(BODY,stream=True,tools=[_tool('Read')]),headers={'X-ALIE-Client':'zcode'})
        data=[line[6:] for line in r.text.splitlines() if line.startswith('data: ')]
        assert data[-1]=='[DONE]'
        chunks=[json.loads(d) for d in data[:-1]]
        assert {v['id'] for v in chunks}=={'native123'}
        assert chunks[-1]['choices'][0]['finish_reason']=='length'
        assert ''.join(v['choices'][0]['delta'].get('content','') for v in chunks)=='literal <to'
    scenario(tmp_path,upstream,run)

async def _text_events(body,count):
    from alie.common import canonical
    base={'id':'native123','model':body['model']}
    yield canonical(dict(base,choices=[{'index':0,'delta':{'content':'Example <tools>literal</tools>'},'finish_reason':None}])).decode()
    yield canonical(dict(base,choices=[{'index':0,'delta':{},'finish_reason':'stop'}])).decode()
    yield '[DONE]'
