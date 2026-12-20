"""Integration contract exerciser. Not a public API or a real inference adapter.
Only explicit SIMULATED adapters are permitted until the M0/M1 seam is qualified.
The adapter owns no process: future implementation must call the sole lifecycle owner.
"""
from typing import Protocol
from .common import ContractError
from .governor import evaluate,context_check
from .ledger import Ledger
from .profiles import Profile
from .requests import normalize_body
import time

class SimulatedAdapter(Protocol):
    environment:str
    def snapshot(self)->dict: ...
    def phase(self,profile:Profile)->str: ...
    def prepare(self,profile:Profile)->None: ...
    def input_tokens(self,body:dict)->tuple[int,int]: ...
    def generate(self,body:dict,poll)->bool: ...
    def reconcile(self)->bool: ...

class Simulation:
    def __init__(self,ledger:Ledger,adapter:SimulatedAdapter,clock=time.monotonic):
        if adapter.environment!='simulated':raise ContractError('live lifecycle seam not qualified')
        self.ledger=ledger;self.adapter=adapter;self.clock=clock
    def run_granted(self,rid,profile,body):
        profile.validate()
        record=self.ledger.request(rid)
        if not record or record['state']!='ADMITTED' or record['profile']!=profile.id or self.ledger.status()['owner']!=rid:
            raise ContractError('invalid granted request')
        self.ledger.begin_preparation(rid)
        complete=False
        try:
            body=normalize_body(body,profile)
            phase=self.adapter.phase(profile)
            if phase not in ('cold','warm'):raise ContractError('unexpected residency')
            self._check(profile,phase)
            if self.ledger.request(rid)['state']!='PREPARING':raise ContractError('cancel requested')
            self.adapter.prepare(profile)
            self._check(profile,'warm')
            count,ctx=self.adapter.input_tokens(body)
            context_check(profile,count,body['max_tokens'],ctx)
            self._check(profile,'warm')
            self.ledger.dispatch(rid)
            def poll():
                if self.ledger.request(rid)['state']!='GENERATING':raise ContractError('cancel requested')
                action=evaluate(profile,'decode',self.adapter.snapshot(),self.clock(),busy=True)['action']
                if action=='cancel_and_reconcile':raise ContractError('resource pressure')
                # A drain verdict allows the current generation to finish; the lease
                # prevents admission of another request until reconciliation.
            complete=self.adapter.generate(body,poll) is True
        finally:
            try:idle=self.adapter.reconcile() is True
            except Exception:idle=False
            self.ledger.finish(rid,protocol_complete=complete,quiescent=idle)
        return self.ledger.request(rid)
    def _check(self,profile,phase):
        if evaluate(profile,phase,self.adapter.snapshot(),self.clock())['action']!='admit_policy_only':raise ContractError('resource admission rejected')


WORKLOADS = ('inference', 'embeddings', 'reranking', 'indexing', 'doc_parsing', 'research', 'backup', 'calibration')
GENERATION_WORKLOADS = ('inference', 'calibration')
BACKGROUND_WORKLOADS = ('indexing', 'doc_parsing', 'research', 'backup')


class ResidencyPolicy:
    """Phase 2.8 resource-aware residency policy with hysteresis to prevent thrashing."""

    def __init__(self, *, elevated_margin_bytes=None, hysteresis_gap_bytes=None,
                 enter_streak=2, exit_cooldown_s=10.0, min_resident_s=30.0,
                 evict_cooldown_s=15.0, clock=time.monotonic):
        from .governor import MIB
        from .profiles import integer, number
        self.elevated_margin_bytes = elevated_margin_bytes or {
            'ram': 512 * MIB, 'vram': 256 * MIB, 'commit': 512 * MIB,
        }
        self.hysteresis_gap_bytes = hysteresis_gap_bytes or {
            'ram': 512 * MIB, 'vram': 256 * MIB, 'commit': 512 * MIB,
        }
        self.enter_streak = integer(enter_streak, 1, 20)
        self.exit_cooldown_s = number(exit_cooldown_s, 0.0, 3600.0)
        self.min_resident_s = number(min_resident_s, 0.0, 3600.0)
        self.evict_cooldown_s = number(evict_cooldown_s, 0.0, 3600.0)
        self.clock = clock
        self.pressure_state = 'normal'
        self._pressure_streak = 0
        self._healthy_since = None
        self.resident_profile_id = None
        self.resident_since = None
        self.last_evicted_at = None

    def observe_resources(self, headroom_bytes, now=None):
        from .governor import RESERVE
        if not isinstance(headroom_bytes, dict):
            raise ContractError('headroom_bytes mapping required')
        t = self.clock() if now is None else float(now)
        keys = [k for k in ('ram', 'vram', 'commit') if k in headroom_bytes and headroom_bytes[k] is not None]
        if not keys:
            raise ContractError('at least one resource headroom required')

        critical_breach = any(headroom_bytes[k] < RESERVE[k] for k in keys)
        elevated_breach = any(
            headroom_bytes[k] < RESERVE[k] + self.elevated_margin_bytes.get(k, 0)
            for k in keys
        )
        recovered_normal = all(
            headroom_bytes[k] >= RESERVE[k] + self.elevated_margin_bytes.get(k, 0) + self.hysteresis_gap_bytes.get(k, 0)
            for k in keys
        )
        recovered_from_critical = all(
            headroom_bytes[k] >= RESERVE[k] + self.hysteresis_gap_bytes.get(k, 0)
            for k in keys
        )

        if critical_breach:
            self.pressure_state = 'critical'
            self._pressure_streak = self.enter_streak
            self._healthy_since = None
            return self.pressure_state

        if self.pressure_state == 'critical':
            if recovered_from_critical:
                if self._healthy_since is None:
                    self._healthy_since = t
                if t - self._healthy_since >= self.exit_cooldown_s:
                    self.pressure_state = 'elevated'
                    self._healthy_since = None
            else:
                self._healthy_since = None
            return self.pressure_state

        if self.pressure_state == 'elevated':
            if elevated_breach:
                self._healthy_since = None
            elif recovered_normal:
                if self._healthy_since is None:
                    self._healthy_since = t
                if t - self._healthy_since >= self.exit_cooldown_s:
                    self.pressure_state = 'normal'
                    self._pressure_streak = 0
                    self._healthy_since = None
            else:
                # Inside the hysteresis band: hold elevated without resetting or exiting.
                self._healthy_since = None
            return self.pressure_state

        # Currently 'normal'
        if elevated_breach:
            self._pressure_streak += 1
            if self._pressure_streak >= self.enter_streak:
                self.pressure_state = 'elevated'
                self._healthy_since = None
        else:
            self._pressure_streak = 0
        return self.pressure_state

    def mark_resident(self, profile_id, now=None):
        t = self.clock() if now is None else float(now)
        self.resident_profile_id = profile_id
        self.resident_since = t

    def mark_evicted(self, now=None):
        t = self.clock() if now is None else float(now)
        self.resident_profile_id = None
        self.resident_since = None
        self.last_evicted_at = t

    def residency_decision(self, requested_profile_id=None, *, now=None):
        t = self.clock() if now is None else float(now)
        if self.pressure_state == 'critical':
            if self.resident_profile_id is not None:
                return {'action': 'evict_idle', 'eviction_required': True, 'reason': 'critical_memory_pressure'}
            return {'action': 'defer', 'eviction_required': False, 'reason': 'critical_memory_pressure'}
        if requested_profile_id is None:
            if (self.resident_profile_id is not None and self.pressure_state == 'elevated'
                    and self.resident_since is not None and (t - self.resident_since) >= self.min_resident_s):
                return {'action': 'evict_idle', 'eviction_required': True, 'reason': 'elevated_pressure_dwell_expired'}
            return {'action': 'keep_warm' if self.resident_profile_id else 'idle', 'eviction_required': False, 'reason': 'no_switch_requested'}
        if self.resident_profile_id == requested_profile_id:
            return {'action': 'keep_warm', 'eviction_required': False, 'reason': 'already_resident'}
        if self.resident_profile_id is not None:
            if self.resident_since is not None and (t - self.resident_since) < self.min_resident_s and self.pressure_state == 'normal':
                # Enforce minimum dwell only for speculative switches? Allow explicit reload with eviction.
                pass
            return {'action': 'evict_then_load', 'eviction_required': True, 'reason': 'profile_switch_requires_eviction'}
        if self.last_evicted_at is not None and (t - self.last_evicted_at) < self.evict_cooldown_s and self.pressure_state != 'normal':
            return {'action': 'defer', 'eviction_required': False, 'reason': 'post_eviction_cooldown'}
        return {'action': 'cold_load', 'eviction_required': False, 'reason': 'ready_for_load'}


class WorkloadScheduler:
    """Coordinate inference, embeddings, reranking, indexing, doc_parsing, research, backup, and calibration.

    Preserves single active generation at all times.
    """

    def __init__(self, policy=None, *, clock=time.monotonic):
        self.policy = policy or ResidencyPolicy(clock=clock)
        self.clock = clock
        self.active = {}
        self.active_generation = None
        self._seq = 0

    def admit(self, workload, *, required_bytes=None, headroom_bytes=None, now=None):
        from .governor import RESERVE
        if workload not in WORKLOADS:
            raise ContractError(f'unsupported workload: {workload}')
        t = self.clock() if now is None else float(now)
        if headroom_bytes is not None:
            self.policy.observe_resources(headroom_bytes, now=t)

        # Preserve single active generation invariant.
        if workload in GENERATION_WORKLOADS and self.active_generation is not None:
            return {
                'admitted': False,
                'workload': workload,
                'reason': 'single_active_generation_conflict',
                'pressure_state': self.policy.pressure_state,
                'active_generation': self.active_generation,
            }

        # Calibration and backup require quiescence of other workloads.
        if workload in ('calibration', 'backup') and self.active:
            return {
                'admitted': False,
                'workload': workload,
                'reason': 'exclusive_workload_requires_quiescence',
                'pressure_state': self.policy.pressure_state,
                'active_generation': self.active_generation,
            }
        if any(w in ('calibration', 'backup') for w in self.active.values()):
            return {
                'admitted': False,
                'workload': workload,
                'reason': 'blocked_by_exclusive_workload',
                'pressure_state': self.policy.pressure_state,
                'active_generation': self.active_generation,
            }

        if self.policy.pressure_state == 'critical':
            return {
                'admitted': False,
                'workload': workload,
                'reason': 'critical_memory_pressure',
                'pressure_state': self.policy.pressure_state,
                'active_generation': self.active_generation,
            }
        if self.policy.pressure_state == 'elevated' and workload in BACKGROUND_WORKLOADS:
            return {
                'admitted': False,
                'workload': workload,
                'reason': 'elevated_pressure_defers_background',
                'pressure_state': self.policy.pressure_state,
                'active_generation': self.active_generation,
            }

        if required_bytes is not None and headroom_bytes is not None:
            for k in ('ram', 'vram', 'commit'):
                if k in required_bytes and k in headroom_bytes and headroom_bytes[k] is not None:
                    margin = self.policy.elevated_margin_bytes.get(k, 0) if (self.policy.pressure_state == 'elevated' and workload not in GENERATION_WORKLOADS) else 0
                    if headroom_bytes[k] < RESERVE[k] + required_bytes[k] + margin:
                        return {
                            'admitted': False,
                            'workload': workload,
                            'reason': f'insufficient_{k}_headroom',
                            'pressure_state': self.policy.pressure_state,
                            'active_generation': self.active_generation,
                        }

        self._seq += 1
        ticket = f'wl-{self._seq}'
        self.active[ticket] = workload
        if workload in GENERATION_WORKLOADS:
            self.active_generation = (workload, ticket)
        return {
            'admitted': True,
            'ticket_id': ticket,
            'workload': workload,
            'pressure_state': self.policy.pressure_state,
            'active_generation': self.active_generation,
        }

    def require_admit(self, workload, **kwargs):
        res = self.admit(workload, **kwargs)
        if not res['admitted']:
            raise ContractError(res['reason'])
        return res

    def release(self, ticket_id):
        workload = self.active.pop(ticket_id, None)
        if workload is None:
            raise ContractError('unknown workload ticket')
        if self.active_generation is not None and self.active_generation[1] == ticket_id:
            self.active_generation = None
        return {'released': True, 'ticket_id': ticket_id, 'workload': workload}

    def status(self):
        return {
            'pressure_state': self.policy.pressure_state,
            'active_generation': self.active_generation,
            'active_workloads': dict(self.active),
            'resident_profile_id': self.policy.resident_profile_id,
        }
