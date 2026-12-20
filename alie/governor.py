"""Pure resource policy, including warm and busy checks. No tensor management."""
from __future__ import annotations
from .common import ContractError, require_sha
from .profiles import budget,number,Profile
class ContextOverflow(ContractError):
    """Valid input/output budget exceeds native context."""

MIB=1024**2
RESERVE={'ram':2048*MIB,'vram':1024*MIB,'commit':2048*MIB,'wddm':1024*MIB}

def evaluate(profile:Profile, phase, snapshot, now, busy=False):
    """Host adapter must measure all four *independent* headrooms, including WDDM.
    A synthetic snapshot cannot authorize a real runtime; this is a policy verdict.
    """
    try:
        stamp=number(snapshot['monotonic_s']); now=number(now)
        if not 0<=now-stamp<=2:raise ContractError('stale snapshot')
        if snapshot['host_hash']!=profile.host_hash:raise ContractError('wrong host fingerprint')
        require_sha(snapshot['host_hash'])
        if snapshot['complete'] is not True:raise ContractError('incomplete telemetry')
        headroom=budget(snapshot['headroom_bytes']); peak=profile.peak(phase)
        cpu_only=snapshot.get('cpu_only') is True
        if cpu_only:
            if peak['vram']!=0 or peak['wddm']!=0:
                raise ContractError('GPU profile cannot run in CPU-only mode')
            active_resources=('ram','commit')
        else:
            active_resources=tuple(RESERVE.keys())
        deficit={k:(max(0,RESERVE[k]+(0 if busy else peak[k])-headroom[k]) if k in active_resources else 0) for k in RESERVE}
        if any(deficit.values()):
            critical=busy and any(headroom[k]<RESERVE[k]//2 for k in active_resources)
            return {'action':'cancel_and_reconcile' if critical else ('drain' if busy else 'reject'),'deficit_bytes':deficit,'reason':'resource pressure'}
        return {'action':'continue' if busy else 'admit_policy_only','deficit_bytes':deficit,'reason':'budget within limits',**({'mode':'cpu_only'} if cpu_only else {})}
    except (ContractError,KeyError,TypeError,ValueError):
        return {'action':'cancel_and_reconcile' if busy else 'reject','reason':'invalid or stale mandatory telemetry'}

def context_check(profile:Profile, input_tokens, output_tokens, effective_ctx, overhead=0):
    from .profiles import integer
    profile.validate()
    integer(input_tokens,1); integer(output_tokens,1,profile.output); integer(effective_ctx,1); integer(overhead)
    if input_tokens+output_tokens+overhead>min(profile.context,effective_ctx):raise ContextOverflow('context_length_exceeded')
    return input_tokens+output_tokens+overhead
