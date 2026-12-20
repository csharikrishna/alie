"""Deterministic, scoped recall of original archived messages, not model-generated facts."""
import re
from .common import ContractError, canonical, digest
from .agent_store import nonempty
from .profiles import integer
import time


def tokens(value):
    return set(re.findall(r'[^\W_]+',value.casefold()))


def archived_records(store, db, w, a):
    for item in store._archives(db,w,a):
        for index, message in enumerate(item['archive']['messages']):
            yield {'id':digest([w,a,item['revision'],index,message]),'archive_revision':item['revision'],'message_index':index,'category':'episodic','trust':'untrusted_historical_data','message':message}


def reviewed_records(state):
    records=state.get('reviewed_memories',[])
    superseded={old for r in records for old in r['supersedes']} | {r['id'] for r in state.get('retired_memories',[])}
    return [r for r in records if r['id'] not in superseded]


def promote(store,db,state,category,content,sources,importance,supersedes):
    if category not in ('semantic','procedural','episodic'):raise ContractError('invalid memory category')
    nonempty(content,2048);integer(importance,1,5)
    if not isinstance(sources,list) or not 1<=len(sources)<=6:raise ContractError('original archive evidence required')
    records=resolve(store,db,state,sources,archive_only=True)
    old=state.get('reviewed_memories',[])
    if len(old)>=64:raise ContractError('reviewed memory quota; export before adding more')
    active={r['id'] for r in reviewed_records(state)}
    if not isinstance(supersedes,list) or len(supersedes)>6 or any(not isinstance(x,str) or x not in active for x in supersedes) or len(set(supersedes))!=len(supersedes):raise ContractError('invalid supersession')
    if set(supersedes)&set(state.get('selected_memory',[])):raise ContractError('clear selected superseded evidence explicitly first')
    if any(r['category']==category and r['content']==content and r['id'] in active for r in old):raise ContractError('duplicate active memory')
    record={'schema':1,'workflow':state['workflow'],'agent':state['agent'],'category':category,'content':content,'sources':[r['id'] for r in records],'importance':importance,'supersedes':supersedes,'revision':state['revision']+1,'created':time.time(),'trust':'operator_reviewed_unverified_claim'}
    record['id']=digest(record)
    state['reviewed_memories']=old+[record]
    return record


def _rank_payload(payload, terms):
    # Short messages: native regex collection is cheaper than a Python loop.
    # Bound the fast path by characters (Unicode casefold can expand them);
    # large transcripts still retain only the matched query words.
    if len(payload)<=1024:
        return len(terms & tokens(payload))
    matched=set()
    for word in re.finditer(r'[^\W_]+',payload.casefold()):
        value=word.group()
        if value in terms:
            matched.add(value)
            if len(matched)==len(terms):break
    return len(matched)


def recall(store,w,a,query,k,*,categories=None,include_constraints=False):
    nonempty(query,2048);integer(k,1,8)
    valid_cats=('semantic','episodic','procedural')
    if categories is not None:
        if not isinstance(categories,(list,tuple,set,frozenset)) or not categories or any(c not in valid_cats for c in categories):
            raise ContractError('invalid memory categories')
        cat_set=set(categories)
    else:cat_set=None
    terms=tokens(query)
    if not terms:raise ContractError('query requires words')
    best=[]
    q_stripped=query.strip()
    exact_identifier=q_stripped.casefold() if q_stripped.isidentifier() and "_" in query else None
    pattern=re.compile(r'(?<!\w)'+re.escape(exact_identifier)+r'(?!\w)') if exact_identifier else None
    soft_ident=q_stripped.casefold() if (exact_identifier is None and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_./:-]{1,127}',q_stripped) and (('/' in q_stripped or '.' in q_stripped) or (any(c.isupper() for c in q_stripped) and any(c.islower() for c in q_stripped)))) else None
    soft_pattern=re.compile(r'(?<![A-Za-z0-9_])'+re.escape(soft_ident)+r'(?![A-Za-z0-9_])') if soft_ident else None
    def consider(record,payload):
        if cat_set is not None and record.get('category') not in cat_set:return
        score=_rank_payload(payload,terms)
        if not score or (pattern is not None and not pattern.search(payload.casefold())):return
        exact_bonus=1 if (pattern is not None or (soft_pattern is not None and soft_pattern.search(payload.casefold()))) else 0
        key=(exact_bonus,score,record.get('importance',0),record.get('archive_revision',record.get('revision',0)),record.get('message_index',0))
        # Stable ranking: ties retain the earlier encountered record. A losing
        # candidate cannot displace any winner, irrespective of its byte size.
        if len(best)==k and key<=best[-1][0]:return
        size=len(canonical(record))
        if size>8192:return
        best.append((key,record,size));best.sort(key=lambda x:x[0],reverse=True);del best[k:]
    with store.read() as db:
        state=store._load(db,w,a)
        # _archives still validates every archive and compaction event. Defer
        # individual message-ID hashing until a record survives ranking. The
        # fixed ASCII placeholder has exactly the same serialized size as SHA256.
        if cat_set is None or 'episodic' in cat_set:
            for item in store._archives(db,w,a):
                for index,message in enumerate(item['archive']['messages']):
                    payload=message.get('content') or ''
                    for call in message.get('tool_calls',[]):
                        fn=call.get('function',{})
                        payload+=' '+str(fn.get('name',''))+' '+str(fn.get('arguments',''))
                    consider({'id':'0'*64,'archive_revision':item['revision'],'message_index':index,'category':'episodic','trust':'untrusted_historical_data','message':message},payload)
        for record in reviewed_records(state):consider(record,record['content'])
    results=[];selected=[];used=2
    for _,record,size in best:
        if 'message' in record:
            record['id']=digest([w,a,record['archive_revision'],record['message_index'],record['message']])
        results.append(record)
        extra=size+bool(selected)
        if len(selected)<6 and used+extra<=8192:
            selected.append(record['id']);used+=extra
    out={'schema':1,'workflow':w,'agent':a,'revision':state['revision'],'results':results,'selectable_ids':selected,'notice':'Original archived messages and explicitly reviewed claims; lexical relevance is not verified truth.'}
    if include_constraints:
        out['governed_constraints']=list(state.get('constraints') or [])
    return out


def resolve(store,db,state,ids,archive_only=False):
    if not isinstance(ids,list) or len(ids)>6 or any(not isinstance(x,str) or not re.fullmatch(r'[a-f0-9]{64}',x) for x in ids) or len(set(ids))!=len(ids):raise ContractError('invalid recall selection')
    if not ids:return []
    reviewed={} if archive_only else {r['id']:r for r in reviewed_records(state) if r['id'] in ids}
    groups=[r['sources'] for r in reviewed.values()]
    needed=(set(ids)-set(reviewed)) | {ref for group in groups for ref in group}
    originals={}
    # Continue authenticating every archive even after all references are
    # resolved. Only individual message hashes cease, not archive validation.
    w,a=state['workflow'],state['agent']
    for item in store._archives(db,w,a):
        messages=item['archive']['messages']
        if not isinstance(messages,list):raise ContractError('invalid archived messages')
        if len(originals)==len(needed):continue
        for index,message in enumerate(messages):
            mid=digest([w,a,item['revision'],index,message])
            if mid in needed:
                originals[mid]={'id':mid,'archive_revision':item['revision'],'message_index':index,'category':'episodic','trust':'untrusted_historical_data','message':message}
                if len(originals)==len(needed):break
    if set(originals)!=needed:raise ContractError('active memory reference not found in agent scope')
    # Preserve the original provenance budget for each reviewed record, without
    # re-reading the same archived transcript for each selected claim.
    for group in groups:
        if len(canonical([originals[i] for i in group]))>8192:raise ContractError('original memory evidence exceeds context byte budget')
    records={**originals,**reviewed}
    result=[records[i] for i in ids]
    if len(canonical(result))>8192:raise ContractError('selected archive evidence exceeds context byte budget')
    return result


def inventory(state):
    """Review queue based on common original sources, not semantic inference."""
    retired={r['id']:r for r in state.get('retired_memories',[])}
    superseded={old:r['id'] for r in state.get('reviewed_memories',[]) for old in r['supersedes']}
    selected=set(state.get('selected_memory',[]))
    records=[];groups={}
    for r in state.get('reviewed_memories',[]):
        mid=r['id'];status='retired' if mid in retired else 'superseded' if mid in superseded else 'active'
        row={**r,'status':status,'selected':mid in selected}
        if status=='retired':row['retirement']=retired[mid]
        if status=='superseded':row['superseded_by']=superseded[mid]
        records.append(row)
        if status=='active':
            for source in r['sources']:groups.setdefault(source,[]).append(r)
    candidates=[{'source':source,'ids':[r['id'] for r in rows]} for source,rows in sorted(groups.items()) if len({r['content'] for r in rows})>1]
    return {'schema':1,'workflow':state['workflow'],'agent':state['agent'],'revision':state['revision'],'records':records,'review_candidates':candidates,'semantic_contradictions_verified':False,'notice':'Shared provenance with different claims is a review hint, not proof of contradiction. No records changed.'}


def reconstruct_context(store, w, a, *, query=None, k=4, categories=None, max_bytes=8192):
    """Deterministic, provenance-preserving context reconstruction without auto-approval.

    Preserves governed constraints, excludes superseded and retired memories,
    and retains archived evidence references within max_bytes.
    """
    integer(k, 1, 8)
    integer(max_bytes, 256, 8192)
    valid_cats = ('semantic', 'episodic', 'procedural')
    if categories is not None:
        if not isinstance(categories, (list, tuple, set, frozenset)) or not categories or any(c not in valid_cats for c in categories):
            raise ContractError('invalid memory categories')
        cat_set = set(categories)
    else:
        cat_set = None

    with store.read() as db:
        state = store._load(db, w, a)
        constraints = list(state.get('constraints') or [])
        all_reviewed = state.get('reviewed_memories', [])
        retired_ids = {r['id'] for r in state.get('retired_memories', [])}
        superseded_ids = {old for r in all_reviewed for old in r['supersedes']}
        active_reviewed = reviewed_records(state)
        archive_count = sum(1 for _ in store._archives(db, w, a))

    if query is not None:
        recalled = recall(store, w, a, query, k, categories=categories, include_constraints=True)
        candidates = recalled['results']
    else:
        filtered = [r for r in active_reviewed if cat_set is None or r.get('category') in cat_set]
        candidates = sorted(filtered, key=lambda r: (r.get('importance', 0), r.get('revision', 0)), reverse=True)[:k]

    selected_records = []
    selectable_ids = []
    used = len(canonical(constraints))
    for rec in candidates:
        rec_bytes = len(canonical(rec))
        if len(selectable_ids) < 6 and used + rec_bytes <= max_bytes:
            selected_records.append(rec)
            selectable_ids.append(rec['id'])
            used += rec_bytes

    return {
        'schema': 1,
        'workflow': w,
        'agent': a,
        'revision': state['revision'],
        'governed_constraints': constraints,
        'selected_records': selected_records,
        'selectable_ids': selectable_ids,
        'excluded_superseded_count': len(superseded_ids),
        'excluded_retired_count': len(retired_ids),
        'archive_count': archive_count,
        'summary_present': state.get('summary') is not None,
        'archived_evidence_preserved': True,
        'approved': False,
        'used_bytes': used,
        'notice': 'Reconstructed context preserves governed constraints and archived provenance; never auto-approves lossy summaries.',
    }
