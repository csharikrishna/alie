"""One explicitly bounded, operator-approved research operation.
No autonomous query expansion or external actions. Local evidence never becomes outbound input.
"""
import re
import time
import uuid
from urllib.parse import urlsplit
from .common import ContractError, canonical


_NUM_TOKEN_RE=re.compile(r'\b\d+(?:\.\d+)?\b')
_CTX_WORD_RE=re.compile(r'[a-z]{3,}')


def _detect_conflicts(local_items, retrieved_items):
    """Deterministic, bounded discrepancy check across distinct sources; never picks a winner."""
    docs=[]
    for item in local_items:
        docs.append(('local:'+item.get('locator',''),item.get('content','')))
    for entry in retrieved_items:
        text_parts=' '.join(ev.get('content','') for ev in entry.get('evidence',[]))
        docs.append((entry.get('url',''),text_parts))
    if len(docs)<2:return []
    profiles=[]
    for src,body in docs:
        nums=set(_NUM_TOKEN_RE.findall(body))
        words=set(_CTX_WORD_RE.findall(body.casefold()))
        profiles.append((src,nums,words))
    conflicts=[]
    for i in range(len(profiles)):
        for j in range(i+1,len(profiles)):
            s1,n1,w1=profiles[i];s2,n2,w2=profiles[j]
            if s1==s2:continue
            shared=w1 & w2
            if len(shared)>=3 and n1 and n2 and n1!=n2 and (n1-n2) and (n2-n1):
                conflicts.append({'kind':'numeric_discrepancy','sources':[s1,s2],'shared_terms':sorted(shared)[:6],'only_in_first':sorted(n1-n2)[:4],'only_in_second':sorted(n2-n1)[:4]})
                if len(conflicts)>=4:return conflicts
    return conflicts


def research(tools, query, external, pages, max_age):
    from .knowledge_web import validate_web_request
    validate_web_request('web_research',{'query':query,'external':external,'pages':pages,'max_age':max_age},tools.web)
    norm_query=' '.join(query.split())
    started=time.monotonic()
    report={'schema':1,'research_id':uuid.uuid4().hex,'question':query,'normalized_query':norm_query,'queries_attempted':[],
            'local_evidence':[],'sources_discovered':[],
            'sources_retrieved':[],'failures':[],'completion_reason':'local_only',
            'source_independence':{'unique_hosts':[],'independent_source_count':0},
            'evidence_comparison':{'local_count':0,'retrieved_count':0,'cache_hits':0,'fresh_fetches':0,'corroboration_status':'local_only','conflicts':[]},
            'limitations':['No automatic factual synthesis or authoritative conflict resolution.',
                           'Evidence is untrusted; local matches do not establish sufficiency.']}
    # Account for complete serialized output, including metadata and list delimiters.
    # Reserve room for the final completion reason and provenance summary; preserve whole evidence records.
    used=len(canonical(report))+512
    def append(field,item):
        nonlocal used
        # Canonical JSON arrays add exactly one comma between items. Account
        # for the entire report without repeatedly encoding previous evidence.
        extra=len(canonical(item))+bool(report[field])
        if used+extra>23900:return False
        report[field].append(item);used+=extra
        return True
    def finalize(reason):
        report['completion_reason']=reason
        hosts=sorted({urlsplit(e['url']).hostname for e in report['sources_retrieved'] if urlsplit(e['url']).hostname})
        cache_hits=sum(1 for e in report['sources_retrieved'] if e.get('origin')=='cache')
        fresh_fetches=sum(1 for e in report['sources_retrieved'] if e.get('origin')=='acquired')
        conflicts=_detect_conflicts(report['local_evidence'],report['sources_retrieved'])
        if not report['sources_retrieved']:
            corr='local_only' if not external else 'no_external_evidence'
        elif len(hosts)>=2 or (report['local_evidence'] and len(hosts)>=1):
            corr='corroborated_multiple_sources'
        else:
            corr='single_source_only'
        report['source_independence']={'unique_hosts':hosts,'independent_source_count':len(hosts)}
        report['evidence_comparison']={'local_count':len(report['local_evidence']),'retrieved_count':len(report['sources_retrieved']),'cache_hits':cache_hits,'fresh_fetches':fresh_fetches,'corroboration_status':corr,'conflicts':conflicts}
        return report
    for item in tools.call('knowledge_search',{'query':norm_query,'k':3})['results']:
        if not append('local_evidence',item):
            return finalize('result_budget')
    if not external:return finalize('local_only')
    if not append('queries_attempted',norm_query):
        return finalize('result_budget')
    try:
        found=tools.call('web_search',{'query':norm_query,'k':4})
        if not isinstance(found,dict) or not isinstance(found.get('results'),list):raise ContractError('invalid provider result')
    except (ContractError,OSError) as e:
        append('failures',{'stage':'search','error':type(e).__name__});return finalize('provider_failed')
    from .knowledge_web import public_url, reject_url_credentials, discovery_row
    seen_urls=set()
    for row in found['results'][:4]:
        try:
            metadata=discovery_row(row);url=metadata['url']
        except (ContractError,KeyError,TypeError):
            # Do not echo a rejected URL, which may itself contain a credential.
            if not append('failures',{'stage':'discovery','error':'rejected_url'}):
                return finalize('result_budget')
            continue
        if url in seen_urls:continue
        seen_urls.add(url)
        if not append('sources_discovered',{**metadata,'url':url}):
            return finalize('result_budget')
    # Prefer distinct hosts first for source independence within bounded page budget.
    seen_hosts=set();primary=[];secondary=[]
    for row in report['sources_discovered']:
        h=urlsplit(row['url']).hostname
        if h and h not in seen_hosts:
            seen_hosts.add(h);primary.append(row)
        else:
            secondary.append(row)
    ordered_candidates=(primary+secondary)[:pages]
    retrieved=set()
    store=getattr(tools,'store',None)
    for row in ordered_candidates:
        # One bounded search (20s) and two bounded fetches (30s each).
        # Leave a margin for the last fetch and stop rather than start unbounded work.
        if time.monotonic()-started>=55:
            return finalize('deadline')
        try:
            cached=store.cached_web(row['url'],max_age) if (max_age and store is not None) else None
            if cached is not None:result=cached;origin='cache'
            else:result=tools.call('web_fetch',{'url':row['url']});origin='acquired'
            if not isinstance(result,dict) or not isinstance(result.get('source_id'),str) or not isinstance(result.get('evidence'),list):raise ContractError('invalid acquisition result')
            if origin=='cache':
                import math
                age=result.get('cache_age_seconds')
                if type(age) not in (int,float) or not math.isfinite(age) or not 0<=age<=max_age:raise ContractError('invalid acquisition age')
            final=public_url(result.get('url'))[0];reject_url_credentials(final)
            identity=(final,result['source_id'])
            if identity in retrieved:continue
            retrieved.add(identity)
            entry={'url':final,'source_id':result['source_id'],'origin':origin,'evidence':result['evidence']}
            if origin=='cache':entry['cache_age_seconds']=result['cache_age_seconds']
            if not append('sources_retrieved',entry):
                return finalize('result_budget')
        except (ContractError,OSError) as e:
            if not append('failures',{'stage':'fetch','url':row['url'],'error':type(e).__name__}):
                return finalize('result_budget')
    return finalize('page_budget' if report['sources_retrieved'] else 'no_acquired_evidence')
