"""Operator-labelled literal preservation checks; never authorize lossy compaction."""
from .agent_store import summary_check,nonempty
from .common import ContractError,canonical,require_sha,digest
from .profiles import exact, integer


def review(plan,source_hash,summary,requirements):
    require_sha(source_hash)
    source=plan['source']
    if source_hash!=plan['source_hash'] or digest(source)!=source_hash:raise ContractError('stale compression review')
    summary_check(summary,source)
    if not isinstance(requirements,list) or not 1<=len(requirements)<=64:raise ContractError('one to 64 labelled preservation requirements required')
    checks=[];seen=set()
    for row in requirements:
        exact(row,('source','literal'));ref=row['source'];literal=nonempty(row['literal'],512)
        if not isinstance(ref,str) or ref not in source or (ref,literal) in seen:raise ContractError('invalid preservation reference')
        seen.add((ref,literal))
        # Compare decoded strings, not JSON escapes or source-ID text.
        def strings(v):
            if isinstance(v,str):yield v
            elif isinstance(v,list):
                for x in v:yield from strings(x)
            elif isinstance(v,dict):
                for x in v.values():yield from strings(x)
        if not any(literal in x for x in strings(source[ref])):raise ContractError('literal not present in labelled original')
        kept=any(ref in r['sources'] and literal in r['text'] for k,rows in summary.items() if k!='omitted' for r in rows)
        checks.append({'source':ref,'literal':literal,'preserved':kept})
    return {'checks':checks,'literal_coverage':sum(x['preserved'] for x in checks)/len(checks),'source_bytes':len(canonical(source)),'summary_bytes':len(canonical(summary)),'semantic_correctness_verified':False,'token_savings_measured':False,'application_authorized':False}


def extractive_proposal(plan,selections):
    """Operator-labelled excerpts; never model-generated claims or auto-approval."""
    source=plan['source'];source_hash=plan['source_hash']
    if digest(source)!=source_hash:raise ContractError('stale compression proposal')
    if not isinstance(selections,list) or not 1<=len(selections)<=32:raise ContractError('one to 32 labelled excerpts required')
    summary={key:[] for key in ('facts','decisions','open_tasks','risks','omitted')};seen=set();cited=set()
    def strings(v):
        if isinstance(v,str):yield v
        elif isinstance(v,list):
            for x in v:yield from strings(x)
        elif isinstance(v,dict):
            for x in v.values():yield from strings(x)
    for item in selections:
        exact(item,('source','literal'));ref=item['source'];literal=nonempty(item['literal'],1024)
        if not isinstance(ref,str) or ref not in source or (ref,literal) in seen:raise ContractError('invalid extractive source selection')
        if not any(literal in value for value in strings(source[ref])):raise ContractError('excerpt not present in original source')
        seen.add((ref,literal));cited.add(ref)
        summary['facts'].append({'text':'Historical excerpt (unverified): '+literal,'sources':[ref]})
    summary['omitted']=[{'source':ref,'reason':'No operator-selected excerpt; original archived evidence retained after reviewed application.'} for ref in source if ref not in cited]
    summary_check(summary,source)
    replacement={'summary':summary,'source_hash':source_hash,'archive_revision':plan['revision']}
    # Conservative: archived_bytes excludes any prior summary, so a reduction
    # here is also a reduction under the existing compact_apply byte contract.
    size=len(canonical(replacement))
    if size>=plan['archived_bytes']:raise ContractError('extractive proposal does not reduce archived context bytes')
    return {'schema':1,'revision':plan['revision'],'keep':plan['keep'],'source_hash':source_hash,'summary':summary,
            'approved':False,'model_calls':0,'replacement_bytes':size,'archived_bytes':plan['archived_bytes'],
            'semantic_correctness_verified':False,'native_tokens_measured':False,
            'notice':'Operator-selected excerpts only; omitted context and semantic fidelity require review. No state changed.'}


_SIGNAL_RE = ('error', 'fail', 'constraint', 'never', 'must', 'require', 'test', 'exit', 'src/', '.py', 'sha256')


def propose_deterministic_compaction(plan, *, max_excerpts=16):
    """Zero-model deterministic extractive compaction proposal preserving provenance.

    Never auto-approves lossy summaries; returns an unapproved proposal with
    exact source-linked excerpts and explicit omitted-source accounting.
    """
    integer(max_excerpts, 1, 32)
    source = plan['source']
    source_hash = plan['source_hash']
    if digest(source) != source_hash:
        raise ContractError('stale compression proposal')
    def _strings(v):
        if isinstance(v, str):
            yield v
        elif isinstance(v, list):
            for x in v:
                yield from _strings(x)
        elif isinstance(v, dict):
            for x in v.values():
                yield from _strings(x)
    selections = []
    for ref in sorted(source):
        if len(selections) >= max_excerpts:
            break
        texts = [t.strip() for t in _strings(source[ref]) if isinstance(t, str) and t.strip()]
        if not texts:
            continue
        chosen = None
        for t in texts:
            for line in t.splitlines():
                s = line.strip()
                if not s:
                    continue
                low = s.casefold()
                if any(k in low for k in _SIGNAL_RE):
                    chosen = s[:160]
                    break
            if chosen:
                break
        if chosen is None:
            first = texts[0].splitlines()[0].strip()
            if first:
                chosen = first[:160]
        if chosen:
            selections.append({'source': ref, 'literal': chosen})
    if not selections:
        raise ContractError('no extractable text in compaction source')
    return extractive_proposal(plan, selections)
