"""Resident-model-aware resource governor for external Ollama inference.

Unlike ``alie.governor.RESERVE`` (which hardcodes 1024 MiB VRAM for managed
llama-swap deployments), this module accepts resident-model headroom such as
Ollama ``16k-q8`` (~830 MiB free VRAM on a 4 GiB GTX 1650).
"""
from __future__ import annotations

import asyncio
import atexit
from collections import deque
from contextlib import asynccontextmanager
from dataclasses import dataclass
from pathlib import Path
import threading
import time
from typing import Any, AsyncIterator, Callable

import psutil

from ..hardware import MIB, snapshot as hardware_snapshot, windows_commit


class AdmissionRejected(RuntimeError):
    """Raised when a request cannot be admitted under current policy/pressure."""

    def __init__(
        self,
        reason: str,
        *,
        pressure: str = 'critical',
        snapshot: dict[str, Any] | None = None,
    ) -> None:
        self.reason = reason
        self.pressure = pressure
        self.snapshot = snapshot or {}
        super().__init__(f'admission rejected: {reason} (pressure={pressure})')


@dataclass(frozen=True)
class AdmissionLease:
    """Lease token yielded by ``ResourceGovernor.acquire``."""

    request_id: str | None
    pressure: str
    waited_ms: float
    acquired_monotonic: float
    snapshot: dict[str, Any]


_NVML_LOCK = threading.Lock()
_NVML_MOD: Any = None
_NVML_HANDLES: list[Any] = []
_NVML_INITIALIZED = False


def _shutdown_nvml() -> None:
    global _NVML_MOD, _NVML_HANDLES, _NVML_INITIALIZED
    with _NVML_LOCK:
        mod = _NVML_MOD
        _NVML_MOD = None
        _NVML_HANDLES = []
        if _NVML_INITIALIZED and mod is not None:
            try:
                mod.nvmlShutdown()
            except Exception:
                pass
        _NVML_INITIALIZED = False


atexit.register(_shutdown_nvml)


def _probe_nvml() -> dict[str, Any]:
    """Query GPU memory and temperature via a persistent NVML session (~0.1 ms warm vs ~17 ms init/shutdown)."""
    global _NVML_MOD, _NVML_HANDLES, _NVML_INITIALIZED
    import pynvml

    for attempt in range(2):
        with _NVML_LOCK:
            if not _NVML_INITIALIZED:
                pynvml.nvmlInit()
                _NVML_MOD = pynvml
                _NVML_INITIALIZED = True
                _NVML_HANDLES = [
                    pynvml.nvmlDeviceGetHandleByIndex(i)
                    for i in range(pynvml.nvmlDeviceGetCount())
                ]
            handles = list(_NVML_HANDLES)
        try:
            gpus = []
            for handle in handles:
                memory = pynvml.nvmlDeviceGetMemoryInfo(handle)
                try:
                    temp = pynvml.nvmlDeviceGetTemperature(handle, pynvml.NVML_TEMPERATURE_GPU)
                except pynvml.NVMLError:
                    temp = None
                gpus.append({
                    "vram_total": memory.total,
                    "vram_free": memory.free,
                    "temperature_c": temp,
                })
            vm = psutil.virtual_memory()
            return {
                "ram_total": vm.total,
                "ram_available": vm.available,
                "commit_available": windows_commit(),
                "gpus": gpus,
                "backend": "cuda" if gpus else "cpu",
                "probe_errors": [],
                "measured_unix": time.time(),
            }
        except pynvml.NVMLError:
            _shutdown_nvml()
            if attempt == 1:
                raise
    raise RuntimeError("NVML probe retry exhausted")


def _default_probe(path: Path) -> dict[str, Any]:
    """Read host RAM/commit and GPU telemetry via persistent NVML with fallback."""
    try:
        return _probe_nvml()
    except Exception:
        try:
            return hardware_snapshot(path)
        except Exception as exc:
            vm = psutil.virtual_memory()
            return {
                'ram_total': vm.total,
                'ram_available': vm.available,
                'commit_available': windows_commit(),
                'gpus': [],
                'backend': 'cpu',
                'probe_errors': [f'{type(exc).__name__}: {exc}'],
                'measured_unix': time.time(),
            }


def _to_mib(val: Any) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, (int, float)):
        return round(float(val) / MIB, 2)
    return None


def _num(val: Any) -> float | None:
    if isinstance(val, bool) or val is None:
        return None
    if isinstance(val, (int, float)):
        return round(float(val), 2)
    return None


class ResourceGovernor:
    """Single-flight async admission controller with soft/critical pressure & breaker."""

    def __init__(
        self,
        *,
        max_concurrent: int = 1,
        max_queue: int = 8,
        queue_timeout_s: float = 30.0,
        soft_vram_free_mib: float = 512.0,
        critical_vram_free_mib: float = 256.0,
        soft_ram_free_mib: float = 3072.0,
        critical_ram_free_mib: float = 2048.0,
        soft_temp_c: float | None = 82.0,
        critical_temp_c: float | None = 90.0,
        breaker_failure_threshold: int = 3,
        breaker_open_s: float = 30.0,
        probe_fn: Callable[[], dict[str, Any]] | None = None,
        probe_path: Path | None = None,
        window_size: int = 128,
    ) -> None:
        if max_concurrent < 1:
            raise ValueError('max_concurrent must be >= 1')
        if max_queue < 0:
            raise ValueError('max_queue must be >= 0')
        if queue_timeout_s <= 0:
            raise ValueError('queue_timeout_s must be > 0')
        if critical_vram_free_mib > soft_vram_free_mib:
            raise ValueError('critical_vram_free_mib must be <= soft_vram_free_mib')
        if critical_ram_free_mib > soft_ram_free_mib:
            raise ValueError('critical_ram_free_mib must be <= soft_ram_free_mib')

        self.max_concurrent = max_concurrent
        self.max_queue = max_queue
        self.queue_timeout_s = float(queue_timeout_s)
        self.soft_vram_free_mib = float(soft_vram_free_mib)
        self.critical_vram_free_mib = float(critical_vram_free_mib)
        self.soft_ram_free_mib = float(soft_ram_free_mib)
        self.critical_ram_free_mib = float(critical_ram_free_mib)
        self.soft_temp_c = float(soft_temp_c) if soft_temp_c is not None else None
        self.critical_temp_c = float(critical_temp_c) if critical_temp_c is not None else None
        self.breaker_failure_threshold = max(1, int(breaker_failure_threshold))
        self.breaker_open_s = float(breaker_open_s)

        self._probe_path = probe_path or Path.cwd()
        self._probe_fn = probe_fn or (lambda: _default_probe(self._probe_path))

        self._semaphore = asyncio.Semaphore(max_concurrent)
        self._active = 0
        self._queued = 0

        self._breaker_failures = 0
        self._breaker_open_until = 0.0

        self._accepted = 0
        self._completed = 0
        self._rejections: dict[str, int] = {
            'queue_full': 0,
            'queue_timeout': 0,
            'critical_vram': 0,
            'critical_ram': 0,
            'critical_temp': 0,
            'circuit_open': 0,
        }
        self._wait_samples_ms: deque[float] = deque(maxlen=max(1, window_size))
        self._hold_samples_ms: deque[float] = deque(maxlen=max(1, window_size))
        self._last_snapshot: dict[str, Any] | None = None

    def is_circuit_open(self) -> bool:
        return time.monotonic() < self._breaker_open_until

    def record_success(self) -> None:
        self._breaker_failures = 0
        self._breaker_open_until = 0.0

    def record_failure(self) -> None:
        self._breaker_failures += 1
        if self._breaker_failures >= self.breaker_failure_threshold:
            self._breaker_open_until = time.monotonic() + self.breaker_open_s

    def _normalize_probe(self, raw: dict[str, Any]) -> dict[str, Any]:
        # Accept either alie.hardware.snapshot() layout or flat *_mib mock dicts.
        ram_free_mib = _num(raw.get('ram_free_mib'))
        if ram_free_mib is None:
            ram_free_mib = _to_mib(raw.get('ram_available'))
        ram_total_mib = _num(raw.get('ram_total_mib'))
        if ram_total_mib is None:
            ram_total_mib = _to_mib(raw.get('ram_total'))
        commit_free_mib = _num(raw.get('commit_free_mib'))
        if commit_free_mib is None:
            commit_free_mib = _to_mib(raw.get('commit_available'))

        vram_free_mib = _num(raw.get('vram_free_mib'))
        vram_total_mib = _num(raw.get('vram_total_mib'))
        gpu_temp_c = _num(raw.get('gpu_temp_c'))

        gpus = raw.get('gpus')
        if isinstance(gpus, list) and gpus:
            first = gpus[0] if isinstance(gpus[0], dict) else {}
            if vram_free_mib is None:
                vram_free_mib = _to_mib(first.get('vram_free'))
            if vram_total_mib is None:
                vram_total_mib = _to_mib(first.get('vram_total'))
            if gpu_temp_c is None:
                gpu_temp_c = _num(first.get('temperature_c'))

        pressure, reasons = self._classify_pressure(
            vram_free_mib=vram_free_mib,
            ram_free_mib=ram_free_mib,
            gpu_temp_c=gpu_temp_c,
        )
        snap = {
            'ram_free_mib': ram_free_mib,
            'ram_total_mib': ram_total_mib,
            'commit_free_mib': commit_free_mib,
            'vram_free_mib': vram_free_mib,
            'vram_total_mib': vram_total_mib,
            'gpu_temp_c': gpu_temp_c,
            'backend': raw.get('backend', 'cuda' if vram_total_mib is not None else 'cpu'),
            'pressure': pressure,
            'pressure_reasons': reasons,
            'probe_errors': list(raw.get('probe_errors') or []),
            'measured_unix': raw.get('measured_unix', time.time()),
        }
        self._last_snapshot = snap
        return snap

    def _classify_pressure(
        self,
        *,
        vram_free_mib: float | None,
        ram_free_mib: float | None,
        gpu_temp_c: float | None,
    ) -> tuple[str, list[str]]:
        critical_reasons: list[str] = []
        soft_reasons: list[str] = []

        if vram_free_mib is not None:
            if vram_free_mib < self.critical_vram_free_mib:
                critical_reasons.append('critical_vram')
            elif vram_free_mib < self.soft_vram_free_mib:
                soft_reasons.append('soft_vram')

        if ram_free_mib is not None:
            if ram_free_mib < self.critical_ram_free_mib:
                critical_reasons.append('critical_ram')
            elif ram_free_mib < self.soft_ram_free_mib:
                soft_reasons.append('soft_ram')

        if gpu_temp_c is not None:
            if self.critical_temp_c is not None and gpu_temp_c >= self.critical_temp_c:
                critical_reasons.append('critical_temp')
            elif self.soft_temp_c is not None and gpu_temp_c >= self.soft_temp_c:
                soft_reasons.append('soft_temp')

        if critical_reasons:
            return 'critical', critical_reasons + soft_reasons
        if soft_reasons:
            return 'soft', soft_reasons
        return 'normal', []

    def snapshot(self) -> dict[str, Any]:
        """Take a fresh resource snapshot and classify pressure."""
        try:
            raw = self._probe_fn()
        except Exception as exc:
            raw = {'probe_errors': [f'{type(exc).__name__}: {exc}'], 'measured_unix': time.time()}
        if not isinstance(raw, dict):
            raw = {'probe_errors': ['invalid probe result'], 'measured_unix': time.time()}
        return self._normalize_probe(raw)

    def _reject(self, reason: str, snap: dict[str, Any] | None = None) -> AdmissionRejected:
        self._rejections[reason] = self._rejections.get(reason, 0) + 1
        pressure = (snap or {}).get('pressure', 'critical')
        return AdmissionRejected(reason, pressure=pressure, snapshot=snap)

    def _check_admission_health(self, snap: dict[str, Any]) -> None:
        if self.is_circuit_open():
            raise self._reject('circuit_open', snap)
        reasons = snap.get('pressure_reasons') or []
        if 'critical_vram' in reasons:
            raise self._reject('critical_vram', snap)
        if 'critical_ram' in reasons:
            raise self._reject('critical_ram', snap)
        if 'critical_temp' in reasons:
            raise self._reject('critical_temp', snap)

    def allow_optional_retrieval(self, snap: dict[str, Any] | None = None) -> bool:
        """Return False under soft/critical pressure or open circuit breaker."""
        if self.is_circuit_open():
            return False
        current = snap if snap is not None else self.snapshot()
        return current.get('pressure') == 'normal'

    @asynccontextmanager
    async def acquire(self, request_id: str | None = None) -> AsyncIterator[AdmissionLease]:
        """Acquire a single-flight inference lease with bounded queue and timeout."""
        if self.is_circuit_open():
            raise self._reject('circuit_open', self._last_snapshot)

        if self._semaphore.locked() and self._queued >= self.max_queue:
            raise self._reject('queue_full', self._last_snapshot)

        # Reserve a queue slot synchronously before awaiting so contention cannot
        # overshoot max_queue under concurrent tasks.
        entered_wait = time.monotonic()
        waiting = False
        acquired = False
        if self._semaphore.locked():
            self._queued += 1
            waiting = True

        try:
            try:
                async with asyncio.timeout(self.queue_timeout_s):
                    await self._semaphore.acquire()
                acquired = True
            except asyncio.TimeoutError:
                raise self._reject('queue_timeout', self._last_snapshot) from None
        finally:
            if waiting:
                self._queued = max(0, self._queued - 1)

        waited_ms = round((time.monotonic() - entered_wait) * 1000.0, 2)
        self._active += 1
        try:
            snap = await asyncio.to_thread(self.snapshot)
            self._check_admission_health(snap)
            self._accepted += 1
            self._wait_samples_ms.append(waited_ms)
            lease_start = time.monotonic()
            lease = AdmissionLease(
                request_id=request_id,
                pressure=snap['pressure'],
                waited_ms=waited_ms,
                acquired_monotonic=lease_start,
                snapshot=snap,
            )
            try:
                yield lease
            finally:
                hold_ms = round((time.monotonic() - lease_start) * 1000.0, 2)
                self._hold_samples_ms.append(hold_ms)
                self._completed += 1
        finally:
            self._active = max(0, self._active - 1)
            if acquired:
                self._semaphore.release()

    def stats(self) -> dict[str, Any]:
        """Return rolling concurrency, pressure, rejection, and latency stats."""
        last_snap = self._last_snapshot
        pressure = last_snap.get('pressure', 'unknown') if last_snap else 'unknown'
        avg_wait = round(sum(self._wait_samples_ms) / len(self._wait_samples_ms), 2) if self._wait_samples_ms else 0.0
        avg_hold = round(sum(self._hold_samples_ms) / len(self._hold_samples_ms), 2) if self._hold_samples_ms else 0.0
        return {
            'active': self._active,
            'queued': self._queued,
            'max_concurrent': self.max_concurrent,
            'max_queue': self.max_queue,
            'queue_timeout_s': self.queue_timeout_s,
            'accepted': self._accepted,
            'completed': self._completed,
            'rejected_total': sum(self._rejections.values()),
            'rejections': dict(self._rejections),
            'circuit_open': self.is_circuit_open(),
            'circuit_failures': self._breaker_failures,
            'pressure': pressure,
            'pressure_reason': (last_snap['pressure_reasons'][0].split('_', 1)[-1]
                                if last_snap and last_snap.get('pressure_reasons') else pressure),
            'pressure_reasons': list(last_snap.get('pressure_reasons', [])) if last_snap else [],
            'allow_optional_retrieval': (not self.is_circuit_open()) and pressure == 'normal',
            'last_wait_ms': self._wait_samples_ms[-1] if self._wait_samples_ms else 0.0,
            'avg_wait_ms': avg_wait,
            'max_wait_ms': max(self._wait_samples_ms) if self._wait_samples_ms else 0.0,
            'last_hold_ms': self._hold_samples_ms[-1] if self._hold_samples_ms else 0.0,
            'avg_hold_ms': avg_hold,
            'thresholds': {
                'soft_vram_free_mib': self.soft_vram_free_mib,
                'critical_vram_free_mib': self.critical_vram_free_mib,
                'soft_ram_free_mib': self.soft_ram_free_mib,
                'critical_ram_free_mib': self.critical_ram_free_mib,
                'soft_temp_c': self.soft_temp_c,
                'critical_temp_c': self.critical_temp_c,
            },
        }
