"""Mocked unit tests for alie.edge.governor.ResourceGovernor."""
from __future__ import annotations

import asyncio
import time

import pytest

from alie.edge.governor import AdmissionRejected, ResourceGovernor


def _mock_probe(vram_free_mib=830.0, ram_free_mib=6000.0, gpu_temp_c=65.0):
    def _fn():
        return {
            'vram_free_mib': vram_free_mib,
            'vram_total_mib': 4096.0,
            'ram_free_mib': ram_free_mib,
            'ram_total_mib': 16220.0,
            'commit_free_mib': 16000.0,
            'gpu_temp_c': gpu_temp_c,
            'backend': 'cuda',
            'probe_errors': [],
            'measured_unix': time.time(),
        }
    return _fn


def test_salieri_830_mib_free_vram_is_normal():
    gov = ResourceGovernor(probe_fn=_mock_probe(vram_free_mib=830.0, ram_free_mib=6000.0))
    snap = gov.snapshot()
    assert snap['pressure'] == 'normal'
    assert snap['pressure_reasons'] == []
    assert snap['vram_free_mib'] == 830.0
    assert gov.allow_optional_retrieval(snap) is True


def test_alie_hardware_snapshot_shape_is_normalized():
    mib = 1024 ** 2
    gov = ResourceGovernor(
        probe_fn=lambda: {
            'ram_available': 5000 * mib,
            'ram_total': 16000 * mib,
            'commit_available': 12000 * mib,
            'gpus': [{'vram_free': 830 * mib, 'vram_total': 4096 * mib, 'temperature_c': 68}],
            'backend': 'cuda',
            'probe_errors': [],
            'measured_unix': time.time(),
        }
    )
    snap = gov.snapshot()
    assert snap['pressure'] == 'normal'
    assert snap['vram_free_mib'] == 830.0
    assert snap['ram_free_mib'] == 5000.0
    assert snap['gpu_temp_c'] == 68.0


def test_soft_pressure_disables_optional_retrieval_but_admits():
    async def _run():
        gov = ResourceGovernor(
            soft_vram_free_mib=512.0,
            critical_vram_free_mib=256.0,
            probe_fn=_mock_probe(vram_free_mib=400.0, ram_free_mib=6000.0),
        )
        async with gov.acquire(request_id='r1') as lease:
            assert lease.pressure == 'soft'
            assert gov.allow_optional_retrieval(lease.snapshot) is False
        assert gov.stats()['completed'] == 1

    asyncio.run(_run())


def test_critical_vram_rejects_with_explicit_reason():
    async def _run():
        gov = ResourceGovernor(
            soft_vram_free_mib=512.0,
            critical_vram_free_mib=256.0,
            probe_fn=_mock_probe(vram_free_mib=180.0, ram_free_mib=6000.0),
        )
        with pytest.raises(AdmissionRejected) as exc_info:
            async with gov.acquire(request_id='r-vram'):
                pass
        assert exc_info.value.reason == 'critical_vram'
        assert exc_info.value.pressure == 'critical'
        stats = gov.stats()
        assert stats['active'] == 0
        assert stats['rejections']['critical_vram'] == 1

    asyncio.run(_run())


def test_critical_ram_rejects_with_explicit_reason():
    async def _run():
        gov = ResourceGovernor(
            soft_ram_free_mib=3072.0,
            critical_ram_free_mib=2048.0,
            probe_fn=_mock_probe(vram_free_mib=830.0, ram_free_mib=1024.0),
        )
        with pytest.raises(AdmissionRejected) as exc_info:
            async with gov.acquire(request_id='r-ram'):
                pass
        assert exc_info.value.reason == 'critical_ram'
        assert exc_info.value.pressure == 'critical'
        assert gov.stats()['rejections']['critical_ram'] == 1

    asyncio.run(_run())


def test_single_flight_concurrency_and_queue_full():
    async def _run():
        entered = asyncio.Event()
        release = asyncio.Event()
        queued_entered = asyncio.Event()
        gov = ResourceGovernor(
            max_concurrent=1,
            max_queue=1,
            queue_timeout_s=5.0,
            probe_fn=_mock_probe(),
        )

        async def holder():
            async with gov.acquire(request_id='holder'):
                entered.set()
                await release.wait()

        async def waiter():
            queued_entered.set()
            async with gov.acquire(request_id='waiter'):
                pass

        t1 = asyncio.create_task(holder())
        await entered.wait()
        t2 = asyncio.create_task(waiter())
        await queued_entered.wait()
        await asyncio.sleep(0.02)

        with pytest.raises(AdmissionRejected) as exc_info:
            async with gov.acquire(request_id='overflow'):
                pass
        assert exc_info.value.reason == 'queue_full'

        release.set()
        await asyncio.gather(t1, t2)
        stats = gov.stats()
        assert stats['active'] == 0
        assert stats['queued'] == 0
        assert stats['completed'] == 2
        assert stats['rejections']['queue_full'] == 1

    asyncio.run(_run())


def test_queue_timeout():
    async def _run():
        entered = asyncio.Event()
        release = asyncio.Event()
        gov = ResourceGovernor(
            max_concurrent=1,
            max_queue=4,
            queue_timeout_s=0.05,
            probe_fn=_mock_probe(),
        )

        async def holder():
            async with gov.acquire(request_id='holder'):
                entered.set()
                await release.wait()

        t1 = asyncio.create_task(holder())
        await entered.wait()

        with pytest.raises(AdmissionRejected) as exc_info:
            async with gov.acquire(request_id='late'):
                pass
        assert exc_info.value.reason == 'queue_timeout'

        release.set()
        await t1
        stats = gov.stats()
        assert stats['active'] == 0
        assert stats['queued'] == 0
        assert stats['rejections']['queue_timeout'] == 1

    asyncio.run(_run())


def test_cancellation_cleans_up_active_and_queued_slots():
    async def _run():
        entered = asyncio.Event()
        gov = ResourceGovernor(
            max_concurrent=1,
            max_queue=2,
            queue_timeout_s=5.0,
            probe_fn=_mock_probe(),
        )

        async def holder():
            async with gov.acquire(request_id='holder'):
                entered.set()
                await asyncio.sleep(10)

        t1 = asyncio.create_task(holder())
        await entered.wait()

        t2 = asyncio.create_task(gov.acquire(request_id='waiter').__aenter__())
        await asyncio.sleep(0.02)
        t2.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t2

        t1.cancel()
        with pytest.raises(asyncio.CancelledError):
            await t1

        stats = gov.stats()
        assert stats['active'] == 0
        assert stats['queued'] == 0

        # Subsequent acquire succeeds cleanly.
        async with gov.acquire(request_id='after'):
            pass
        assert gov.stats()['completed'] == 2

    asyncio.run(_run())


def test_circuit_breaker_open_and_close():
    async def _run():
        gov = ResourceGovernor(
            breaker_failure_threshold=2,
            breaker_open_s=0.08,
            probe_fn=_mock_probe(),
        )
        assert gov.is_circuit_open() is False
        gov.record_failure()
        assert gov.is_circuit_open() is False
        gov.record_failure()
        assert gov.is_circuit_open() is True
        assert gov.allow_optional_retrieval() is False

        with pytest.raises(AdmissionRejected) as exc_info:
            async with gov.acquire(request_id='blocked'):
                pass
        assert exc_info.value.reason == 'circuit_open'
        assert gov.stats()['rejections']['circuit_open'] == 1

        # Wait for breaker half-open/expire window, then close via success.
        await asyncio.sleep(0.1)
        assert gov.is_circuit_open() is False
        gov.record_success()
        assert gov.stats()['circuit_failures'] == 0

        async with gov.acquire(request_id='recovered'):
            pass
        assert gov.stats()['completed'] == 1

    asyncio.run(_run())
