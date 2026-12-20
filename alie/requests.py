"""Closed text-only MVP request contract; no execution of model-generated tools."""
from __future__ import annotations
from collections import OrderedDict
import hashlib
import re
import threading
from .common import ContractError, canonical, strict_json
from .profiles import integer, number, Profile

MAX_BODY=4*1024**2
ALLOWED={'model','messages','tools','tool_choice','stream','stream_options','max_tokens','max_completion_tokens','temperature','top_p','seed','stop','n','parallel_tool_calls'}

_SCHEMA_CACHE_MAX=256
_SCHEMA_CACHE:OrderedDict[bytes,bool]=OrderedDict()
_SCHEMA_CACHE_LOCK=threading.Lock()

def require_text(v,limit=256*1024):
    if not isinstance(v,str):raise ContractError('invalid text')
    if v.isascii():
        if len(v)>limit:raise ContractError('invalid text')
        return v
    if len(v.encode('utf-8'))>limit:raise ContractError('invalid text')
    return v

def name(v):
    if not isinstance(v,str) or not re.fullmatch(r'[a-zA-Z0-9_-]{1,64}',v):raise ContractError('invalid tool name')
    return v

# Deliberately bounded lab subset. Branching, regex and quadratic array
# validators are not safe to run on the inference event loop.
SCHEMA_KEYS={'type','properties','required','additionalProperties','items',
             'enum','const','title','description','default','examples',
             'minLength','maxLength','minItems','maxItems','minProperties',
             'maxProperties','minimum','maximum','exclusiveMinimum','exclusiveMaximum'}

def walk_schema(v,depth=0,budget=None):
    if budget is None:budget=[256]
    budget[0]-=1
    if depth>12 or budget[0]<0:raise ContractError('schema complexity limit')
    if type(v) is bool:return
    if not isinstance(v,dict):raise ContractError('invalid subschema')
    if set(v)-SCHEMA_KEYS:raise ContractError('unsupported schema keyword; references, branching and regex not permitted')
    for key in ('enum','const'):
        if key not in v:continue
        values=v[key] if key=='enum' else [v[key]]
        if not isinstance(values,list) or len(values)>64 or any(isinstance(x,(list,dict)) or (isinstance(x,str) and len(x)>1024) for x in values):raise ContractError('schema value complexity limit')
    if isinstance(v.get('type'),list) and len(v['type'])>7:raise ContractError('schema type limit')
    if 'required' in v and (not isinstance(v['required'],list) or len(v['required'])>64):raise ContractError('schema required limit')
    if 'properties' in v:
        props=v['properties']
        if not isinstance(props,dict) or len(props)>64:raise ContractError('schema properties limit')
        for child in props.values():walk_schema(child,depth+1,budget)
    for key in ('items','additionalProperties'):
        if key in v:walk_schema(v[key],depth+1,budget)

def tools_check(tools):
    if not isinstance(tools,list) or len(tools)>32:raise ContractError('invalid tools')
    if not tools:return set()
    if len(canonical(tools))>256*1024:raise ContractError('tool schema size limit')
    names=set()
    for t in tools:
        if not isinstance(t,dict) or set(t)!= {'type','function'} or t['type']!='function':raise ContractError('unsupported tool')
        f=t['function']
        if not isinstance(f,dict) or not {'name','parameters'}<=set(f) or set(f)-{'name','parameters','description'}:raise ContractError('invalid function definition')
        n=name(f['name'])
        if n in names:raise ContractError('duplicate tool')
        names.add(n)
        if 'description' in f:require_text(f['description'],16384)
        schema=f['parameters']
        if not isinstance(schema,dict) or schema.get('type')!='object':raise ContractError('tool requires object schema')
        walk_schema(schema)
        key=hashlib.sha256(canonical(schema)).digest()
        with _SCHEMA_CACHE_LOCK:
            hit=_SCHEMA_CACHE.get(key)
            if hit is not None:_SCHEMA_CACHE.move_to_end(key)
        if hit is None:
            from jsonschema import Draft202012Validator
            from jsonschema.exceptions import SchemaError
            try:Draft202012Validator.check_schema(schema)
            except SchemaError as e:raise ContractError('invalid tool schema') from e
            with _SCHEMA_CACHE_LOCK:
                _SCHEMA_CACHE[key]=True
                _SCHEMA_CACHE.move_to_end(key)
                if len(_SCHEMA_CACHE)>_SCHEMA_CACHE_MAX:_SCHEMA_CACHE.popitem(last=False)
    return names

def normalize(raw:bytes, profile:Profile):
    if type(raw) is not bytes or len(raw)>MAX_BODY:raise ContractError('request body too large or invalid')
    try:return normalize_body(strict_json(raw),profile)
    except (UnicodeError,RecursionError) as e:raise ContractError('invalid request encoding or depth') from e

def normalize_body(body,profile:Profile):
    profile.validate()
    if not isinstance(body,dict) or set(body)-ALLOWED:raise ContractError('unknown request field')
    if body.get('model')!=profile.alias:raise ContractError('alias mismatch')
    body=dict(body)
    tools=body.get('tools',[])
    names=tools_check(tools)
    messages=body.get('messages')
    if not isinstance(messages,list) or not 1<=len(messages)<=1024:raise ContractError('invalid messages')
    pending=set(); seen=set(); approx_chars=0
    for m in messages:
        if not isinstance(m,dict) or m.get('role') not in ('system','user','assistant','tool'):raise ContractError('unsupported message role')
        role=m['role']; allowed={'role','content'} | ({'tool_calls'} if role=='assistant' else {'tool_call_id'} if role=='tool' else set())
        if set(m)-allowed or 'content' not in m:raise ContractError('invalid message fields')
        if role!='tool' and pending:raise ContractError('unanswered tool calls')
        if role=='tool':
            call_id=require_text(m.get('tool_call_id'),256)
            if call_id not in pending:raise ContractError('unmatched tool response')
            pending.remove(call_id); approx_chars+=len(call_id)+32
        calls=m.get('tool_calls',[])
        if not isinstance(calls,list) or len(calls)>1:raise ContractError('parallel tool calls not qualified')
        content=m['content']
        if content is not None or role!='assistant' or not calls:
            require_text(content); approx_chars+=len(content)+32
        else:
            approx_chars+=32
        for call in calls:
            if not isinstance(call,dict) or set(call)!= {'id','type','function'} or call['type']!='function':raise ContractError('invalid historical tool call')
            cid=require_text(call['id'],256)
            if not cid or cid in seen:raise ContractError('duplicate tool call ID')
            seen.add(cid);pending.add(cid)
            f=call['function']
            if not isinstance(f,dict) or set(f)!= {'name','arguments'}:raise ContractError('invalid historical function')
            name(f['name'])
            args_text=require_text(f['arguments'])
            if not isinstance(strict_json(args_text),dict):raise ContractError('invalid historical arguments')
            approx_chars+=len(cid)+len(f['name'])+len(args_text)+64
    if pending:raise ContractError('unanswered tool calls')
    if 'max_tokens' in body and 'max_completion_tokens' in body:raise ContractError('conflicting token limits')
    body['max_tokens']=integer(body.pop('max_completion_tokens',body.get('max_tokens',profile.output)),1,profile.output)
    for k in ('stream','parallel_tool_calls'):
        if k in body and type(body[k]) is not bool:raise ContractError('invalid boolean flag')
    if body.get('parallel_tool_calls',False):raise ContractError('parallel tool calls not qualified')
    if 'n' in body:integer(body['n'],1,1)
    if 'temperature' in body:number(body['temperature'],0,2)
    if 'top_p' in body:number(body['top_p'],0,1)
    if 'seed' in body:integer(body['seed'],0,2**31-1)
    if 'stop' in body:
        seq=body['stop']; seq=[seq] if isinstance(seq,str) else seq
        if not isinstance(seq,list) or not 1<=len(seq)<=4 or any(not require_text(x,256) for x in seq):raise ContractError('invalid stop sequences')
    if 'stream_options' in body:
        so=body['stream_options']
        if not body.get('stream') or not isinstance(so,dict) or set(so)!= {'include_usage'} or type(so['include_usage']) is not bool:raise ContractError('invalid stream options')
    choice=body.get('tool_choice','auto')
    if isinstance(choice,str):
        if choice not in ('auto','none','required') or (choice=='required' and not names):raise ContractError('unsupported tool choice')
    elif not isinstance(choice,dict) or set(choice)!= {'type','function'} or choice['type']!='function' or not isinstance(choice['function'],dict) or set(choice['function'])!= {'name'} or name(choice['function']['name']) not in names:raise ContractError('unknown tool choice')
    # Worst-case JSON expansion is 6x per character (\uXXXX) plus bounded tool/header overhead.
    if approx_chars*6+(256*1024 if tools else 0)+4096>MAX_BODY and len(canonical(body))>MAX_BODY:
        raise ContractError('normalized request body too large')
    return body
