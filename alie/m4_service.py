"""Two aliases, one lease and one upstream lifecycle owner. LAB ONLY."""
import asyncio
from .common import ContractError, digest
from .lab_service import LabService
from .profiles import Profile


def plan_id(profiles):
    if set(profiles) != {'local-worker', 'local-architect'}:
        raise ContractError('dual lab requires exactly worker and architect')
    for alias,p in profiles.items():
        if not isinstance(p,Profile) or p.alias != alias:raise ContractError('profile alias mismatch')
        p.validate()
    if len({p.host_hash for p in profiles.values()})!=1:raise ContractError('host mismatch')
    if len({p.record['model_hash'] for p in profiles.values()})!=2:raise ContractError('distinct models required')
    return digest({'schema':1,'profiles':{k:v.id for k,v in profiles.items()},'mode':'dual-lab'})


class DualLabService(LabService):
    def __init__(self,profiles,ledger,runtime,watchdog,abort,prove_empty,deadline=300,prove_resident=None,bind_runtime=None,resource_gate=None):
        pid=plan_id(profiles)
        if len({p.record['runtime_hash'] for p in profiles.values()})!=1 and bind_runtime is None:raise ContractError('mixed runtime plan requires executable binding proof')
        super().__init__(profiles['local-worker'],ledger,runtime,watchdog,abort,deadline,resource_gate=resource_gate)
        self.profiles=dict(profiles);self.plan_id=pid;self.prove_empty=prove_empty
        self.switches=0;self.prove_resident=prove_resident;self.bind_runtime=bind_runtime
    async def confirm_resident(self,profile):
        if self.prove_resident is not None and not await asyncio.to_thread(self.prove_resident):
            raise ContractError('exclusive runtime residency unproven')
    async def prepare_residency(self,profile):
        if self.warm and self.resident==profile.alias:
            await asyncio.wait_for(self.runtime.idle(profile.alias),10)
            await self.confirm_resident(profile)
            await self.watchdog.check(profile.peak('warm'))
            return
        previous=self.resident
        if previous is not None:
            await asyncio.wait_for(self.runtime.idle(previous),10)
            await self.runtime.unload(previous)
        # ACK, a closed port or reported idle alone is not enough. The process
        # tree must contain only the swap manager and no inference listener.
        until=asyncio.get_running_loop().time()+15
        while not await asyncio.to_thread(self.prove_empty):
            if asyncio.get_running_loop().time()>=until:raise ContractError('model eviction not proven')
            await asyncio.sleep(.1)
        self.warm=False;self.resident=None
        if self.bind_runtime is not None and not await asyncio.to_thread(self.bind_runtime,profile.alias):
            raise ContractError('runtime executable binding unproven')
        await self.watchdog.check(profile.peak('cold'))
        if previous is not None:self.switches+=1
