"""Strict lab protocol validator; never executes model-generated tools."""
from __future__ import annotations
from .common import strict_json, ContractError

class SSE:
    """Bounded byte-line parser; no rescanning of growing fragmented lines."""
    def __init__(self, max_frame=256*1024, max_total=4*1024*1024):
        self.buffer=bytearray(); self.lines=[]; self.frame_size=0; self.total=0
        self.max_frame=max_frame; self.max_total=max_total; self.line_count=0

    def feed(self, data: bytes):
        self.total+=len(data)
        if self.total>self.max_total: raise ContractError('SSE total limit')
        self.line_count+=data.count(b'\n')
        if self.line_count>65536:raise ContractError('SSE line count limit')
        parts=data.split(b'\n'); tail=parts.pop(); events=[]
        for part in parts:
            size=len(self.buffer)+len(part)+1
            if self.frame_size+size>self.max_frame:raise ContractError('SSE frame limit')
            self.buffer.extend(part)
            line=self.buffer.decode('utf-8',errors='strict').removesuffix('\r')
            self.buffer.clear();self.frame_size+=size
            if not line:
                if self.lines:events.append('\n'.join(self.lines))
                self.lines=[];self.frame_size=0
            elif line.startswith('data:'):
                self.lines.append(line[5:].removeprefix(' '))
            elif not line.startswith(':'):
                raise ContractError('unexpected SSE field')
        if self.frame_size+len(self.buffer)+len(tail)>self.max_frame:raise ContractError('SSE frame limit')
        self.buffer.extend(tail)
        return events

    def finish(self):
        self.buffer.decode('utf-8',errors='strict')
        if self.buffer or self.lines or self.frame_size:raise ContractError('incomplete SSE event')

class Completion:
    def __init__(self, model, tools=()):
        self.model=model; self.id=None; self.finish_reason=None; self.done=False; self.calls={}; self.content=''; self.reasoning=''; self.usage=None
        self.tools={t['function']['name']:t['function']['parameters'] for t in tools}
    def _identity(self,v):
        if not isinstance(v,dict) or not isinstance(v.get('id'),str) or not v['id'] or v.get('model')!=self.model: raise ContractError('wrong completion identity')
        if self.id is None: self.id=v['id']
        if self.id!=v['id']: raise ContractError('mixed completion IDs')
    def _usage(self,v):
        u=v.get('usage')
        if u is not None:
            if not isinstance(u,dict) or any(type(u.get(k)) is not int or u[k]<0 for k in ('prompt_tokens','completion_tokens')): raise ContractError('invalid usage')
            if 'total_tokens' in u and (type(u['total_tokens']) is not int or u['total_tokens']!=u['prompt_tokens']+u['completion_tokens']):raise ContractError('inconsistent usage total')
            if self.usage is not None and self.usage!=u:raise ContractError('conflicting usage')
            self.usage=u
    def _delta(self,d):
        if not isinstance(d,dict): raise ContractError('invalid delta')
        if set(d)-{'role','content','reasoning_content','tool_calls'} or d.get('role') not in (None,'assistant'):raise ContractError('unsupported assistant delta')
        for name in ('content','reasoning_content'):
            x=d.get(name)
            if x is not None:
                if not isinstance(x,str): raise ContractError('invalid content')
                attr='content' if name=='content' else 'reasoning'; setattr(self,attr,getattr(self,attr)+x)
        calls=d.get('tool_calls')
        if calls is None: calls=[]
        if not isinstance(calls,list): raise ContractError('invalid tool calls')
        for c in calls:
            if not isinstance(c,dict): raise ContractError('invalid tool call')
            if set(c)-{'index','id','type','function'}:raise ContractError('unsupported tool call fields')
            i=c.get('index')
            if type(i) is not int or not 0<=i<16: raise ContractError('invalid call index')
            slot=self.calls.setdefault(i,{'id':None,'name':'','arguments':''})
            if c.get('type','function')!='function': raise ContractError('unsupported tool type')
            if 'id' in c and c['id'] is not None and not isinstance(c['id'],str):raise ContractError('invalid tool ID')
            if c.get('id'):
                if not isinstance(c['id'],str) or slot['id'] not in (None,c['id']): raise ContractError('mixed tool IDs')
                slot['id']=c['id']
            f=c.get('function',{})
            if not isinstance(f,dict) or set(f)-{'name','arguments'}: raise ContractError('invalid tool function')
            for field in ('name','arguments'):
                piece=f.get(field,'')
                if not isinstance(piece,str): raise ContractError('invalid tool fragment')
                slot[field]+=piece
                if len(slot[field].encode('utf-8'))>256*1024: raise ContractError('tool field limit')
    def event(self,data):
        if self.done: raise ContractError('data after DONE')
        if data=='[DONE]':
            if self.finish_reason is None: raise ContractError('DONE without finish')
            self.validate_tools(); self.done=True; return
        v=strict_json(data); self._identity(v); self._usage(v)
        choices=v.get('choices')
        if choices==[] and self.finish_reason is not None and v.get('usage') is not None: return
        if self.finish_reason is not None or not isinstance(choices,list) or len(choices)!=1 or not isinstance(choices[0],dict) or type(choices[0].get('index')) is not int or choices[0].get('index')!=0: raise ContractError('unexpected choice')
        c=choices[0]
        if set(c)-{'index','delta','finish_reason','logprobs'}:raise ContractError('unsupported stream choice fields')
        self._delta(c.get('delta',{})); reason=c.get('finish_reason')
        if reason is not None:
            if reason not in ('stop','length','tool_calls'): raise ContractError('unsupported finish reason')
            self.finish_reason=reason
    def validate_tools(self):
        if self.finish_reason=='tool_calls':
            if not self.calls or set(self.calls)!=set(range(len(self.calls))): raise ContractError('incomplete calls')
            from jsonschema import Draft202012Validator
            seen=set()
            for c in self.calls.values():
                if not c['id'] or c['id'] in seen or c['name'] not in self.tools: raise ContractError('unknown or duplicate tool')
                seen.add(c['id'])
                if len(c['arguments'].encode('utf-8'))>65536:raise ContractError('tool argument size limit')
                args=strict_json(c['arguments'])
                # Bound instance traversal independently of the wire byte limit.
                stack=[args];nodes=0
                while stack:
                    x=stack.pop();nodes+=1
                    if nodes>4096:raise ContractError('tool argument complexity limit')
                    if isinstance(x,list):stack.extend(x)
                    elif isinstance(x,dict):stack.extend(x.values())
                if not isinstance(args,dict) or not Draft202012Validator(self.tools[c['name']]).is_valid(args): raise ContractError('invalid tool arguments')
        elif self.calls: raise ContractError('tool calls without tool finish')
    def result(self):
        if not self.done: raise ContractError('truncated SSE')
        return {'finish_reason':self.finish_reason,'tool_calls':len(self.calls),'usage':self.usage,'content_chars':len(self.content)}

def validate_json_completion(v, model, tools=()):
    c=Completion(model,tools); c._identity(v); c._usage(v)
    choices=v.get('choices')
    if not isinstance(choices,list) or len(choices)!=1 or not isinstance(choices[0],dict) or type(choices[0].get('index')) is not int or choices[0].get('index')!=0: raise ContractError('unexpected choice')
    choice=choices[0]
    if set(choice)-{'index','message','finish_reason','logprobs'}:raise ContractError('unsupported completion choice fields')
    message=choice.get('message')
    if not isinstance(message,dict) or message.get('role')!='assistant': raise ContractError('invalid assistant message')
    calls=message.get('tool_calls')
    if calls is None: calls=[]
    if not isinstance(calls,list) or any(not isinstance(c,dict) for c in calls): raise ContractError('invalid tool calls')
    d=dict(message); d['tool_calls']=[dict(call,index=i) for i,call in enumerate(calls)]
    c._delta(d); c.finish_reason=choice.get('finish_reason')
    if c.finish_reason not in ('stop','length','tool_calls'): raise ContractError('unsupported finish reason')
    c.validate_tools(); c.done=True; return c.result()
