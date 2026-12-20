"""Immutable profile/evidence validation. Local operator inputs, not remote API data."""
from __future__ import annotations
from dataclasses import dataclass
import math
from .common import ContractError, digest, require_sha

RESOURCES = ('ram', 'vram', 'commit', 'wddm')
PHASES = ('cold', 'warm', 'decode')
ALIASES = ('local-worker', 'local-architect')

def integer(value, low=0, high=2**63-1):
    if type(value) is not int or not low <= value <= high:
        raise ContractError('invalid integer')
    return value

def number(value, low=0, high=1e12):
    if type(value) not in (float,int) or not low <= value <= high or not math.isfinite(value):
        raise ContractError('invalid numeric measurement')
    return float(value)

def exact(obj, fields):
    if not isinstance(obj,dict) or set(obj)!=set(fields):
        raise ContractError('unexpected or missing record fields')

def budget(obj):
    exact(obj, RESOURCES)
    return {k:integer(obj[k]) for k in RESOURCES}

@dataclass(frozen=True)
class Profile:
    id: str
    alias: str
    context: int
    output: int
    host_hash: str
    record: dict

    @classmethod
    def parse(cls, data):
        exact(data, ('schema','alias','model_hash','runtime_hash','host_hash','config_hash','context','output','peaks'))
        if type(data['schema']) is not int or data['schema']!=1 or data['alias'] not in ALIASES:
            raise ContractError('unsupported execution profile')
        for key in ('model_hash','runtime_hash','host_hash','config_hash'):require_sha(data[key])
        ctx=integer(data['context'],1024,32768)
        from .hardware_profiles import CONTEXTS,LIGHT_CONTEXTS,LEGACY_CONTEXTS,light_hash
        is_light=data['model_hash']==light_hash()
        allowed=LIGHT_CONTEXTS if is_light else LEGACY_CONTEXTS
        if ctx not in CONTEXTS or ctx not in allowed or (is_light and data['alias']!='local-worker'):raise ContractError('unsupported lab context tier')
        max_out=1024 if (is_light and ctx>=8192) else (512 if is_light else 4096)
        output=integer(data['output'],1,min(max_out,ctx-1))
        exact(data['peaks'],PHASES)
        for phase in PHASES:budget(data['peaks'][phase])
        # Round-trip canonical JSON to detach from mutable caller input.
        from .common import strict_json,canonical
        copy=strict_json(canonical(data))
        return cls(digest(copy),copy['alias'],ctx,output,copy['host_hash'],copy)

    def validate(self):
        parsed=Profile.parse(self.record)
        if parsed.id!=self.id or (self.alias,self.context,self.output,self.host_hash)!=(parsed.alias,parsed.context,parsed.output,parsed.host_hash):
            raise ContractError('profile mutated or inconsistent')

    def peak(self,phase):
        if phase not in PHASES:raise ContractError('unknown phase')
        self.validate()
        return budget(self.record['peaks'][phase])

GATES=('source_build','artifact_integrity','containment','route_isolation','token_parity','cancellation','resource_monitoring','coding_correctness')

def assess(profile:Profile, report:dict):
    """Evaluate recorded qualification evidence. Never confers runtime permission."""
    exact(report, ('schema','profile_id','fixture_hash','environment','gates','prompts','tool_trials','tool_valid','task_trials','task_passed','ooms','ttft_p95_s','decode_tps','task_wall_s','peak_ram','peak_vram','evidence_hash'))
    if type(report['schema']) is not int or report['schema']!=1 or report['profile_id']!=profile.id:raise ContractError('evidence profile mismatch')
    profile.peak('cold')
    for k in ('fixture_hash','evidence_hash'):require_sha(report[k])
    if report['environment'] not in ('simulated','physical_windows_rtx3060'):raise ContractError('unknown evidence environment')
    exact(report['gates'],GATES)
    if any(type(v) is not bool for v in report['gates'].values()):raise ContractError('invalid gate evidence')
    prompts=integer(report['prompts']); trials=integer(report['tool_trials']); valid=integer(report['tool_valid'],0,trials)
    tasks=integer(report['task_trials']); passed=integer(report['task_passed'],0,tasks)
    ooms=integer(report['ooms']); tps=number(report['decode_tps']); ttft=number(report['ttft_p95_s']); wall=number(report['task_wall_s']); ram=integer(report['peak_ram'],1); vram=integer(report['peak_vram'],1)
    reasons=[f'gate:{k}' for k in GATES if not report['gates'][k]]
    if prompts<30:reasons.append('prompt coverage')
    if trials<100 or valid*100<98*trials:reasons.append('tool reliability')
    if tasks<12 or passed<tasks:reasons.append('coding tasks')
    if ooms:reasons.append('OOM observed')
    if tps<15:reasons.append('provisional decode target')
    if not wall or not ttft:reasons.append('missing timing evidence')
    if profile.alias=='local-architect':reasons.append('M3 architect advantage gate not implemented')
    from .hardware_profiles import light_hash
    if profile.record['model_hash']==light_hash():reasons.append('low-VRAM physical acceptance policy pending')
    if report['environment']!='physical_windows_rtx3060':reasons.append('simulated evidence')
    return {'schema':1,'profile_id':profile.id,'report_hash':digest(report),'fixture_hash':report['fixture_hash'],
            'environment':report['environment'],'gate_pass':not reasons,'reasons':reasons,
            'production_approved':False,'operator_review_required':True,
            'metrics':{'tasks':passed,'task_trials':tasks,'tool_valid':valid,'tool_trials':trials,'ttft_p95_s':ttft,'decode_tps':tps,'task_wall_s':wall,'peak_ram':ram,'peak_vram':vram}}

def rank(candidates):
    """Compare only like-for-like profiles on the same host, model, fixture and task coverage.
    All results remain advisory; no automatic promotion or model download.
    """
    if not candidates:raise ContractError('no candidates')
    comparable=set(); rows=[]
    for p,r in candidates:
        a=assess(p,r); comparable.add((p.host_hash,p.alias,p.record['model_hash'],p.context,p.output,r['fixture_hash'],r['environment'],r['task_trials'],r['tool_trials'],r['prompts']))
        rows.append(a)
    if len(comparable)!=1:raise ContractError('non-comparable benchmark evidence')
    rows.sort(key=lambda a:(not a['gate_pass'], -a['metrics']['tasks'], -a['metrics']['tool_valid'],a['metrics']['task_wall_s'],a['metrics']['peak_ram'],a['metrics']['peak_vram'],a['metrics']['ttft_p95_s'],-a['metrics']['decode_tps'],a['profile_id']))
    return {'schema':1,'ranking':rows,'recommended_profile':next((r['profile_id'] for r in rows if r['gate_pass']),None),'production_approved':False}
