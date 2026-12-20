"""Bounded Python syntax references; not a semantic call graph or exhaustive code search."""
import ast
from .common import ContractError, canonical
from .knowledge_store import text, limit_int
from .knowledge_syntax import line_offsets, reference_span, definition_span


def references(tools,name,k):
    text(name,256,'symbol');limit_int(k,1,12)
    if not name.isidentifier():raise ContractError('exact Python identifier required')
    store=tools.store
    candidates=store.search(name,12,kind='code',exact_identifier=True)['results']
    ids=list(dict.fromkeys(r['source_id'] for r in candidates if r['locator'].lower().endswith('.py')))[:8]
    out=[];seen=set();used=0;citation_cache={};verified=set()
    with store.connect() as db:
        db.execute('BEGIN')
        for sid in ids:
            source=db.execute('SELECT body FROM sources WHERE workspace=? AND id=? AND active=1',(store.workspace,sid)).fetchone()
            if not source:raise ContractError('source changed during relationship retrieval; retry explicitly')
            body=source['body']
            try:tree=ast.parse(body)
            except (SyntaxError,RecursionError):continue
            hits=set();starts=line_offsets(body)
            def hit(node,kind,span=None):
                a,b=span or reference_span(body,starts,node)
                hits.add((node.lineno,kind,a,b))
            for n in ast.walk(tree):
                if isinstance(n,ast.Call):
                    fn=n.func
                    if (isinstance(fn,ast.Name) and fn.id==name) or (isinstance(fn,ast.Attribute) and fn.attr==name):hit(fn,'syntactic_call')
                elif isinstance(n,ast.ClassDef):
                    if n.name==name:hit(n,'definition',definition_span(body,starts,n))
                    for base in n.bases:
                        if (isinstance(base,ast.Name) and base.id==name) or (isinstance(base,ast.Attribute) and base.attr==name):hit(base,'base_class')
                elif isinstance(n,(ast.FunctionDef,ast.AsyncFunctionDef)) and n.name==name:hit(n,'definition',definition_span(body,starts,n))
                elif isinstance(n,(ast.Import,ast.ImportFrom)):
                    for alias in n.names:
                        if (alias.asname or alias.name.split('.')[-1])==name or alias.name.split('.')[-1]==name:hit(alias,'import')
                elif isinstance(n,ast.Name) and n.id==name:hit(n,'identifier_reference')
                elif isinstance(n,ast.Attribute) and n.attr==name:hit(n,'attribute_reference')
            priority={'syntactic_call':0,'base_class':1,'import':2,'definition':3,'identifier_reference':4,'attribute_reference':5}
            for line,kind,start,end in sorted(hits,key=lambda x:(priority[x[1]],x[0],x[2],x[3]))[:32]:
                r=store._span_row(db,sid,start,end)
                if r is None:continue
                if r['id'] in seen:continue
                if sid not in verified:store._verify_raw(db,r);verified.add(sid)
                item=store._result(r,citation_cache);item['relationship']={'name':name,'kind':kind,'line':line,'resolution':'syntax_only'}
                size=len(canonical(item))
                if used+size>24000:continue
                out.append(item);seen.add(r['id']);used+=size
                if len(out)>=k:break
            if len(out)>=k:break
    return {'schema':1,'workspace':store.workspace,'results':out,'candidate_sources':len(ids),'notice':'Bounded syntax references in lexical candidates; not exhaustive, no verified call graph.'}
