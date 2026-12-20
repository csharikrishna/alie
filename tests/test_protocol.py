import json,httpx,pytest
from alie.common import ContractError
from alie.protocol import SSE,Completion,validate_json_completion
from alie.probe import run,chat,TOOL
M='local-worker'
def event(delta=None,reason=None,id='c1'):
    return json.dumps({'id':id,'model':M,'choices':[{'index':0,'delta':delta or {},'finish_reason':reason}]},ensure_ascii=False)
def stream_bytes(*events):return ''.join('data: '+x+'\r\n\r\n' for x in events).encode()
def parse(data,tools=()):
    p=SSE();c=Completion(M,tools)
    for byte in data:
        for item in p.feed(bytes([byte])):c.event(item)
    p.finish();return c.result()
def test_utf8_fragmentation():assert parse(stream_bytes(event({'content':'日本語'}),event(reason='stop'),'[DONE]'))['content_chars']==3
@pytest.mark.parametrize('events',[(event({'content':'x'}),),(event(reason='stop'),),(event(), '[DONE]'),(event(reason='stop'),'[DONE]',event()),(event(),event(reason='stop',id='other'),'[DONE]')])
def test_truncation_and_identity(events):
    with pytest.raises(ContractError):parse(stream_bytes(*events))
def test_incomplete_utf8():
    p=SSE();p.feed(b'data: \xe3')
    with pytest.raises(UnicodeDecodeError):p.finish()
def test_frame_bound():
    with pytest.raises(ContractError):SSE(max_frame=8).feed(b'data: abcde')
def tool_event(arguments,name='lookup_demo'):
    return event({'tool_calls':[{'index':0,'id':'t1','type':'function','function':{'name':name,'arguments':arguments}}]})
def test_split_tool():
    tail=event({'tool_calls':[{'index':0,'function':{'arguments':'"alpha"}'}}]})
    assert parse(stream_bytes(tool_event('{"key":'),tail,event(reason='tool_calls'),'[DONE]'),[TOOL])['tool_calls']==1
@pytest.mark.parametrize('args,name',[('{"key":"bad"}','lookup_demo'),('{"key":"alpha"}','unknown'),('{"key":','lookup_demo'),('{"key":"alpha","key":"alpha"}','lookup_demo')])
def test_invalid_tools(args,name):
    with pytest.raises((ContractError,ValueError)):parse(stream_bytes(tool_event(args,name),event(reason='tool_calls'),'[DONE]'),[TOOL])
def response():return {'id':'c1','model':M,'choices':[{'index':0,'message':{'role':'assistant','content':'OK'},'finish_reason':'stop'}],'usage':{'prompt_tokens':9,'completion_tokens':1}}
def test_json():assert validate_json_completion(response(),M)['usage']['prompt_tokens']==9

def test_mock_pipeline():
    calls=[]
    def handler(req):
        calls.append(req.url.path)
        assert req.headers['Authorization']=='Bearer test'
        if req.url.path=='/v1/models':return httpx.Response(200,json={'data':[{'id':M}]})
        if req.url.path=='/running':return httpx.Response(403)
        b=json.loads(req.content)
        if not b.get('stream'):return httpx.Response(200,json=response())
        e= [tool_event('{"key":"alpha"}'),event(reason='tool_calls'),'[DONE]'] if b.get('tools') else [event({'content':'OK'}),event(reason='stop'),'[DONE]']
        return httpx.Response(200,content=stream_bytes(*e),headers={'content-type':'text/event-stream'})
    with httpx.Client(base_url='http://127.0.0.1:8091',headers={'Authorization':'Bearer test'},transport=httpx.MockTransport(handler)) as c:r=run(c,True)
    assert len(r['checks'])==5 and all(x['passed'] for x in r['checks']) and not r['production_qualified']
    assert calls.count('/v1/chat/completions')==3

def test_no_dispatch_on_bad_catalog():
    with httpx.Client(base_url='http://127.0.0.1:8091',transport=httpx.MockTransport(lambda r:httpx.Response(200,json={'data':[]}))) as c:r=run(c,True)
    assert len(r['checks'])==1 and not r['checks'][0]['passed']

def test_native_count_parity():
    from alie.parity import parity
    bodies=[]
    def h(req):
        if req.url.path=='/health':return httpx.Response(200,json={'status':'ok'})
        if req.url.path=='/v1/models':return httpx.Response(200,json={'data':[{'id':M}]})
        if req.url.path=='/slots':return httpx.Response(200,json=[{'is_processing':False,'n_ctx':8192}])
        body=json.loads(req.content);bodies.append(body)
        if req.url.path.endswith('/input_tokens'):return httpx.Response(200,json={'input_tokens':9})
        r=response()
        if body.get('tools'):r['choices'][0].update(message={'role':'assistant','content':None,'tool_calls':[{'id':'t1','type':'function','function':{'name':'lookup_demo','arguments':'{"key":"alpha"}'}}]},finish_reason='tool_calls')
        return httpx.Response(200,json=r)
    with httpx.Client(base_url='http://127.0.0.1:8101',transport=httpx.MockTransport(h)) as c:r=parity(c)
    assert len(r['checks'])==2 and all(x['passed'] for x in r['checks'])
    assert bodies[0]==bodies[1] and bodies[2]==bodies[3]

def test_busy_native_slot_stops():
    from alie.parity import parity
    def h(req):
        if req.url.path=='/health':return httpx.Response(200,json={'status':'ok'})
        if req.url.path=='/v1/models':return httpx.Response(200,json={'data':[{'id':M}]})
        if req.url.path=='/slots':return httpx.Response(200,json=[{'is_processing':True,'n_ctx':8192}])
        pytest.fail('no generation allowed')
    with httpx.Client(base_url='http://127.0.0.1:8101',transport=httpx.MockTransport(h)) as c:
        with pytest.raises(ContractError,match='idle'):parity(c)
