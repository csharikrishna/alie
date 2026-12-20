"""Evaluate actual retrieval on operator-labelled cases, without fabricating relevance labels."""
import math
import time
import statistics
from .common import ContractError, digest
from .profiles import exact
from .knowledge_store import limit_int, text
from .zcode_compat import estimate_tokens


def _citation_valid(item):
    if not isinstance(item,dict):return False
    for f in ('chunk_id','source_id','locator','content','content_hash'):
        if not isinstance(item.get(f),str) or not item[f]:return False
    ls,le=item.get('line_start'),item.get('line_end')
    cs,ce=item.get('char_start'),item.get('char_end')
    if type(ls) is not int or type(le) is not int or not 1<=ls<=le:return False
    if type(cs) is not int or type(ce) is not int or not 0<=cs<ce:return False
    return True


def evaluate(tools,cases,modes,k):
    k=limit_int(k,1,12)
    allowed={'knowledge_search','hybrid_search','reranked_search','adaptive_search','adaptive_lexical_first'}
    if not isinstance(modes,list) or not 1<=len(modes)<=4 or any(m not in allowed for m in modes) or len(set(modes))!=len(modes):raise ContractError('invalid evaluation modes')
    if not isinstance(cases,list) or not 1<=len(cases)<=256:raise ContractError('evaluation case limit')
    seen=set()
    for c in cases:
        exact(c,('id','query','relevant_locators'))
        text(c['id'],128,'case id');text(c['query'],2048,'query')
        if c['id'] in seen:raise ContractError('duplicate evaluation case')
        seen.add(c['id']);labels=c['relevant_locators']
        if not isinstance(labels,list) or not 0<=len(labels)<=30:raise ContractError('explicit relevance label list required')
        for label in labels:text(label,4096,'relevant locator')
        if len(set(labels))!=len(labels):raise ContractError('duplicate relevance label')
    report={}
    for mode in modes:
        rows=[]
        embed_before=getattr(tools,'embedding_calls',0)
        for c in cases:
            route='adaptive_search' if mode=='adaptive_lexical_first' else mode
            options={'budget':24000,'semantic':True,'lexical_first':True} if mode=='adaptive_lexical_first' else ({'budget':24000,'semantic':False} if mode=='adaptive_search' else {})
            start=time.perf_counter();r=tools.call(route,{'query':c['query'],'k':k,**options});elapsed=time.perf_counter()-start
            if mode=='hybrid_search' and not r['semantic_candidates']:raise ContractError('semantic evaluation has no indexed candidate vectors')
            if mode=='reranked_search' and r['results'] and not r.get('reranked'):raise ContractError('reranker not executed')
            labels=set(c['relevant_locators']);used=set();gains=[]
            for item in r['results']:
                loc=item['locator'];gains.append(int(loc in labels and loc not in used));used.add(loc)
            citation_ok=all(_citation_valid(item) for item in r['results'])
            if citation_ok and r['results']:
                try:tools.store.verify_active_results(r['results'])
                except ContractError:citation_ok=False
            ev_tokens=sum(estimate_tokens(item.get('content','')) for item in r['results'])
            dcg=sum(g/math.log2(i+2) for i,g in enumerate(gains));ideal=sum(1/math.log2(i+2) for i in range(min(k,len(labels))))
            rows.append({'id':c['id'],'precision':sum(gains)/k if labels else None,'recall':sum(gains)/len(labels) if labels else None,'reciprocal_rank':next((1/(i+1) for i,g in enumerate(gains) if g),0) if labels else None,'ndcg':dcg/ideal if labels else None,'abstention_correct':not r['results'] if not labels else None,'citation_correct':citation_ok,'evidence_tokens':ev_tokens,'seconds':elapsed,'retrieved':[{'locator':i['locator'],'chunk_id':i['chunk_id']} for i in r['results']]})
            if mode=='adaptive_lexical_first':rows[-1]['semantic_executed']=r['semantic_executed']
        embed_calls=getattr(tools,'embedding_calls',0)-embed_before
        positive=[r for r in rows if r['recall'] is not None]
        negative=[r for r in rows if r['abstention_correct'] is not None]
        mean=lambda field:statistics.mean(r[field] for r in positive) if positive else None
        latencies=sorted(r['seconds'] for r in rows)
        p95_idx=min(len(latencies)-1,max(0,math.ceil(0.95*len(latencies))-1))
        report[mode]={'precision_at_k':mean('precision'),'recall_at_k':mean('recall'),'mrr_at_k':mean('reciprocal_rank'),'ndcg_at_k':mean('ndcg'),'positive_case_count':len(positive),'negative_case_count':len(negative),'abstention_accuracy':statistics.mean(int(r['abstention_correct']) for r in negative) if negative else None,'citation_correctness':statistics.mean(int(r['citation_correct']) for r in rows),'embedding_calls':embed_calls,'native_evidence_tokens':sum(r['evidence_tokens'] for r in rows),'mean_evidence_tokens':statistics.mean(r['evidence_tokens'] for r in rows),'median_seconds':statistics.median(latencies),'mean_seconds':statistics.mean(latencies),'p95_seconds':latencies[p95_idx],'cases':rows}
        if mode=='adaptive_lexical_first':report[mode]['semantic_calls']=sum(row['semantic_executed'] for row in rows)
    return {'suite_sha256':digest(cases),'k':k,'workspace':tools.store.workspace,'modes':report,'notice':'Operator labels; measures retrieval only. No model-reasoning or production approval.'}
