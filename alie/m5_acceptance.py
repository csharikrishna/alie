"""Release evidence integrity and eligibility report. Never grants production permission."""
from .common import ContractError, digest, require_sha, read_json, safe_relative, sha256_file
from .profiles import exact, integer, number
from .m5_checks import ALIASES, security_evidence_valid, soak_payload

GATES=('pinned_build','windows_containment','wddm_budget','shared_memory','worker_qualification','architect_qualification','switching','cancellation','failure_injection','zcode_remote','zcode_context','repository_comparison','rollback','security_review')


def assess_release(root,record):
    fields=('schema','release_id','plan_id','host_hash','environment','gates','soak')
    if not isinstance(record,dict) or type(record.get('schema')) is not int or record['schema'] not in (1,2):raise ContractError('invalid acceptance schema')
    exact(record,fields if record['schema']==1 else (*fields,'profile'))
    profile=record.get('profile','dual')
    if profile not in ('worker','dual'):raise ContractError('invalid acceptance profile')
    dual=profile=='dual'
    required_gates=GATES if dual else tuple(g for g in GATES if g not in ('architect_qualification','switching'))
    for k in ('release_id','plan_id','host_hash'):require_sha(record[k])
    if record['environment'] not in ('simulated','physical_windows_rtx3060'):raise ContractError('invalid environment')
    exact(record['gates'],required_gates);reasons=[];used=set();used_names=set()
    def evidence(ref):
        exact(ref,('path','sha256'));require_sha(ref['sha256']);p=safe_relative(root,ref['path'])
        name=ref['path'].casefold()
        if p in used or name in used_names or not p.is_file() or p.stat().st_nlink!=1 or p.stat().st_size>64*1024**2 or sha256_file(p)!=ref['sha256']:raise ContractError('invalid or reused evidence file')
        used.add(p);used_names.add(name);return p
    for gate,row in record['gates'].items():
        exact(row,('status','evidence'))
        if row['status'] not in ('passed','failed','pending'):raise ContractError('invalid gate status')
        if row['status']!='passed':reasons.append(gate+':'+row['status'])
        if row['evidence'] is not None:evidence(row['evidence'])
        elif row['status']=='passed':raise ContractError('passed gate requires evidence')
    if record['environment']!='physical_windows_rtx3060':reasons.append('physical evidence required')
    if record['soak'] is None:reasons.append('soak missing')
    else:
        s=read_json(evidence(record['soak']))
        reasons.extend(soak_reasons(s,record['plan_id'],record['host_hash'],dual))
    return {'schema':1,'release_id':record['release_id'],'profile':profile,'record_hash':digest(record),'evidence_files_verified':len(used),'review_eligible':not reasons,'reasons':reasons,'operator_review_required':True,'production_approved':False,'runtime_start_authorized':False,'limitations':['File hashes bind bytes, not measurement authenticity or gate correctness. Independent physical evidence review is mandatory.']}


def soak_reasons(s,plan_id,host_hash,dual,minimum_duration=28800):
    """Validate actual recorded timeline and native accounting; never authenticate measurements."""
    integer(minimum_duration,1,86400)
    if type(dual) is not bool or not isinstance(s,dict):raise ContractError('invalid soak evidence')
    profile='dual' if dual else 'worker'
    required_aliases=ALIASES if dual else (ALIASES[0],)
    reasons=[]
    if s.get('plan_id')!=plan_id or s.get('host_hash')!=host_hash:raise ContractError('soak identity mismatch')
    if type(s.get('schema')) is not int or s.get('schema')!=1 or s.get('mode')!='LAB_ONLY' or s.get('production_approved') is not False:raise ContractError('invalid soak report identity')
    elapsed=number(s.get('elapsed_s'));target=integer(s.get('duration_target_s'),1,86400);interval=integer(s.get('interval_s'),1,300)
    ident=s.get('identity');exact(ident,('instance_id','epoch'));require_sha(ident['instance_id'],32);integer(ident['epoch'],1)
    rows=s.get('rows'); security=s.get('security')
    if not isinstance(rows,list) or not rows or len(rows)>100000:raise ContractError('invalid soak rows')
    if s.get('dual') is not dual:raise ContractError('soak mode does not match acceptance profile')
    aliases=set();last=0;tools=0
    sequence=[(ALIASES[0],False),(ALIASES[0],True)]
    if dual:sequence.extend([(ALIASES[1],False),(ALIASES[1],True),(ALIASES[0],False)])
    for i,r in enumerate(rows):
        if not isinstance(r,dict) or type(r.get('case')) is not int or r.get('case')!=i or r.get('alias') not in required_aliases or type(r.get('tool')) is not bool:raise ContractError('invalid soak sequence')
        start=number(r.get('started_s'));require_sha(r.get('request_hash'))
        payload=soak_payload(r['alias'],r['tool'])
        if r['request_hash']!=digest(payload):raise ContractError('soak request identity mismatch')
        if start<last or start>elapsed:raise ContractError('invalid soak timeline')
        if (r['alias'],r['tool'])!=sequence[i%len(sequence)]:raise ContractError('unexpected soak sequence')
        if start-last>interval+60:reasons.append('soak timeline gap')
        if r.get('passed') is True:
            end=number(r.get('ended_s'))
            if end<start or end>elapsed:raise ContractError('invalid soak end')
            m=r.get('metrics')
            if not isinstance(m,dict) or type(m.get('tool_calls')) is not int or m.get('tool_calls')!=int(r['tool']) or m.get('finish_reason')!=('tool_calls' if r['tool'] else 'stop') or not isinstance(m.get('usage'),dict):reasons.append('invalid soak completion evidence')
            else:
                usage=m['usage']
                try:
                    pt=integer(usage.get('prompt_tokens'),1);ct=integer(usage.get('completion_tokens'),1,payload['max_tokens'])
                    if 'total_tokens' in usage and integer(usage['total_tokens'])!=pt+ct:raise ContractError('usage total mismatch')
                    duration=number(m.get('elapsed_s'),0,330);first=number(m.get('first_payload_s'),0,duration)
                    if duration>end-start+1:raise ContractError('soak measurement exceeds row duration')
                    if not r['tool']:integer(m.get('content_chars'),1)
                except ContractError:reasons.append('invalid soak usage or timing evidence')
            if end-start>330:reasons.append('soak request deadline exceeded')
            last=end;aliases.add(r['alias']);tools+=int(r['tool'])
        else:reasons.append('failed or interrupted soak request');last=start
    if elapsed-last>interval+60:reasons.append('soak trailing gap')
    if (target<minimum_duration or elapsed<target or s.get('completed') is not True or s.get('error_type') is not None or aliases!=set(required_aliases) or tools<2):reasons.append('required '+profile+' soak incomplete')
    if not security_evidence_valid(security):reasons.append('security probe incomplete')
    return reasons
