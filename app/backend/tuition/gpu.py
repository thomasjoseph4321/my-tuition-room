from __future__ import annotations

import subprocess
import threading
import time
import uuid
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Callable

from .config import CPU_MODE, GPU_QUEUE_MAX, HOST_RAM_MIN_MIB, VRAM_ADMISSION_MIB


@dataclass
class GpuJob:
    id: str
    kind: str
    created: float = field(default_factory=time.time)
    cancelled: bool = False


class GpuScheduler:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._queue: deque[GpuJob] = deque()
        self._current: GpuJob | None = None
        self.last_error: str | None = None
        self.last_latency_ms: int | None = None
        self.peak_vram_mib: int = 0
        self.telemetry_ok = False

    def snapshot(self) -> dict[str, Any]:
        tel = read_gpu()
        ram = read_host_ram()
        return {
            "current_job": None if not self._current else {"id": self._current.id, "kind": self._current.kind},
            "queue": [{"id": j.id, "kind": j.kind} for j in list(self._queue)],
            "last_error": self.last_error,
            "last_latency_ms": self.last_latency_ms,
            "gpu": tel,
            "host_ram": ram,
            "cpu_mode": CPU_MODE,
            "telemetry_ok": tel.get("ok", False),
            "peak_vram_mib": self.peak_vram_mib,
        }

    def admit(self) -> None:
        tel = read_gpu()
        ram = read_host_ram()
        if ram.get("available_mib") is not None and ram["available_mib"] < HOST_RAM_MIN_MIB:
            raise RuntimeError(
                f"Host RAM pressure: {ram['available_mib']} MiB available, need {HOST_RAM_MIN_MIB} MiB"
            )
        if not CPU_MODE:
            if not tel.get("ok"):
                # Conservative sequential execution; caller still proceeds one job at a time.
                return
            used = int(tel.get("used_mib") or 0)
            self.peak_vram_mib = max(self.peak_vram_mib, used)
            if used > VRAM_ADMISSION_MIB:
                raise RuntimeError(f"VRAM admission refused: {used} MiB used, threshold {VRAM_ADMISSION_MIB}")

    def run(self, kind: str, fn: Callable[[], Any], timeout: float = 180.0) -> Any:
        job = GpuJob(id=str(uuid.uuid4()), kind=kind)
        with self._lock:
            if len(self._queue) >= GPU_QUEUE_MAX:
                raise RuntimeError("GPU queue is full")
            self._queue.append(job)
        deadline = time.time() + timeout
        while True:
            with self._lock:
                if job.cancelled:
                    raise RuntimeError("GPU job cancelled")
                if self._queue and self._queue[0].id == job.id and self._current is None:
                    self._queue.popleft()
                    self._current = job
                    break
            if time.time() > deadline:
                job.cancelled = True
                with self._lock:
                    self._queue = deque(j for j in self._queue if j.id != job.id)
                raise TimeoutError(f"GPU job {kind} timed out in queue")
            time.sleep(0.05)
        started = time.perf_counter()
        try:
            self.admit()
            result = fn()
            self.last_error = None
            return result
        except Exception as exc:
            self.last_error = str(exc)
            raise
        finally:
            self.last_latency_ms = int((time.perf_counter() - started) * 1000)
            with self._lock:
                self._current = None

    def cancel_kind_prefix(self, prefix: str) -> None:
        with self._lock:
            for job in list(self._queue):
                if job.kind.startswith(prefix):
                    job.cancelled = True
            if self._current and self._current.kind.startswith(prefix):
                self._current.cancelled = True


SCHEDULER = GpuScheduler()


def read_gpu() -> dict[str, Any]:
    try:
        out = subprocess.check_output(
            [
                "nvidia-smi",
                "--query-gpu=name,memory.used,memory.total,memory.free,utilization.gpu",
                "--format=csv,noheader,nounits",
            ],
            timeout=3,
            stderr=subprocess.DEVNULL,
        ).decode()
        name, used, total, free, util = [p.strip() for p in out.strip().split(",")]
        return {
            "ok": True,
            "name": name,
            "used_mib": int(float(used)),
            "total_mib": int(float(total)),
            "free_mib": int(float(free)),
            "util": int(float(util)),
        }
    except Exception:
        return {"ok": False, "reason": "GPU telemetry unavailable inside this container"}


def read_host_ram() -> dict[str, Any]:
    # Container view; doctor.ps1 measures Windows RAM separately.
    try:
        meminfo = {}
        with open("/proc/meminfo", encoding="utf-8") as fh:
            for line in fh:
                key, value = line.split(":")
                meminfo[key] = int(value.strip().split()[0]) // 1024
        return {
            "available_mib": meminfo.get("MemAvailable"),
            "total_mib": meminfo.get("MemTotal"),
            "swap_used_mib": (meminfo.get("SwapTotal") or 0) - (meminfo.get("SwapFree") or 0),
        }
    except Exception:
        return {}
