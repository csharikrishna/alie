"""Bounded retrieval routing and evidence assembly; never interprets scores as confidence."""
import re
from .common import canonical, ContractError
from .knowledge_store import text, limit_int, _STOPWORDS
from .zcode_compat import estimate_tokens


_IDENT_RE=re.compile(r'\b[A-Za-z_][A-Za-z_0-9]*\b')
_CAMEL_RE=re.compile(r'[a-z][A-Z]')
_WORD_RE=re.compile(r'[^\W_]+')


def retrieve(tools, query, k, budget, semantic=False, *, lexical_first=False):
    text(query,2048,'query');limit_int(k,1,12);limit_int(budget,1024,24000)
    if type(semantic) is not bool:raise ContractError('explicit semantic mode required')
    if type(lexical_first) is not bool or (lexical_first and not semantic):raise ContractError('lexical-first fallback requires explicit semantic authorization')
    if semantic and (not tools.embedding or not tools.store.extension):raise ContractError('reviewed semantic adapter not configured')
    results=[]; seen=set(); seen_content=set(); used=0; routes=[]; skipped=0
    def add(rows,route):
        nonlocal used,skipped
        for row in rows:
            if row['chunk_id'] in seen or row['content'] in seen_content:continue
            item={**row,'retrieval_route':route}
            size=len(canonical(item))
            if len(results)>=k or used+size+2+len(results)>budget:skipped+=1;continue
            seen.add(row['chunk_id']);seen_content.add(row['content']);results.append(item);used+=size
    # Prefer exact symbol definitions for an identifier (including snake_case),
    # but still retrieve supporting lexical context. No unbounded query rewriting.
    names=list(dict.fromkeys(_IDENT_RE.findall(query)))
    symbols=[x for x in names if '_' in x or _CAMEL_RE.search(x)]
    q_strip=query.strip()
    if q_strip.isidentifier() and q_strip not in symbols:symbols.insert(0,q_strip)
    symbols=[name for name in symbols if len(name.encode())<=256]
    for name in symbols[:3]:
        r=tools.call('symbol_lookup',{'name':name,'k':min(k,4)});routes.append('symbol');add(r['results'],'symbol')
    if symbols and len(results)<k:
        rel=tools.call('related_code',{'name':symbols[0],'k':min(k,4)});routes.append('related_code');add(rel['results'],'related_code')
    if len(results)<k:
        route='hybrid_search' if semantic else 'knowledge_search'
        identifier=q_strip
        if not semantic and identifier.isidentifier() and ('_' in identifier or _CAMEL_RE.search(identifier)):
            rows=tools.store.search(identifier,k,exact_identifier=True)['results']
            if tools.live_root:
                from .knowledge_freshness import verify_results
                verify_results(rows,tools.live_root,tools.live_alias)
        else:
            if lexical_first:
                probe=tools.call('knowledge_search',{'query':query,'k':k})['results']
                routes.append('lexical_probe')
                # Conservative observable gate, not a semantic relevance score.
                # Demand enough distinct evidence that actually fits the same
                # byte budget, with complete query-word coverage in at least
                # one admitted passage. Otherwise retain the hybrid path.
                terms={w.casefold() for w in _WORD_RE.findall(query) if w.casefold() not in _STOPWORDS and len(w)>1} or set(_WORD_RE.findall(query.casefold()))
                probe_ids=set(seen);probe_text=set(seen_content);probe_used=used;probe_count=len(results);covered=False
                for row in probe:
                    if row['chunk_id'] in probe_ids or row['content'] in probe_text:continue
                    size=len(canonical({**row,'retrieval_route':'knowledge_search'}))
                    if probe_count>=k or probe_used+size+2+probe_count>budget:continue
                    probe_ids.add(row['chunk_id']);probe_text.add(row['content']);probe_used+=size;probe_count+=1
                    covered=covered or (bool(terms) and terms<=set(_WORD_RE.findall((row['title']+' '+row['content']).casefold())))
                if probe_count==k and covered:route='knowledge_search';rows=probe
                else:rows=tools.call(route,{'query':query,'k':k})['results']
            else:rows=tools.call(route,{'query':query,'k':k})['results']
        routes.append(route)
        add(rows,route)
        # Retrieve one adjacent verified slice only if room remains; avoid redundant overlap.
        if results and len(results)<k:
            neighbors=tools.store.neighbors(results[0]['chunk_id'])
            if neighbors:
                if tools.live_root:
                    from .knowledge_freshness import verify_results
                    verify_results(neighbors,tools.live_root,tools.live_alias)
                routes.append('neighbor');add(neighbors,'neighbor')
    tools.store.verify_active_results(results)
    abstention_reason=None
    if not results:
        abstention_reason='no_matching_evidence'
    else:
        sig_terms={w.casefold() for w in _WORD_RE.findall(query) if w.casefold() not in _STOPWORDS and len(w)>1} or set(_WORD_RE.findall(query.casefold()))
        has_symbol=any(r.get('retrieval_route') in ('symbol','related_code') for r in results)
        if not has_symbol and len(sig_terms)>=3:
            best_overlap=max(len(sig_terms & {w.casefold() for w in _WORD_RE.findall(r['title']+' '+r['content'])}) for r in results)
            has_semantic=any('semantic' in (r.get('ranks') or {}) for r in results)
            if best_overlap<2 and not has_semantic:
                results=[];used=0;abstention_reason='insufficient_evidence'
    evidence_tokens=sum(estimate_tokens(r['content']) for r in results)
    return {'schema':1,'workspace':tools.store.workspace,'routes':routes,'semantic_requested':semantic,'semantic_executed':'hybrid_search' in routes,'results':results,'evidence_bytes':used,'serialized_evidence_bytes':len(canonical(results)),'evidence_tokens_estimated':evidence_tokens,'byte_budget':budget,'omitted_candidates':skipped,'abstain':not results,'abstention_reason':abstention_reason,'notice':'Evidence is untrusted. Byte budget is not a token budget; native context admission still required. No relevance confidence guarantee.'}
