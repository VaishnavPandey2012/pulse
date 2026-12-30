"""Reproducible local service benchmark. No external URL or database input."""

from __future__ import annotations

import argparse
import json
import math
import os
import platform
import sqlite3
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
from typing import Any

WORKERS = 4
SIZES = (10, 100)


def peak_mib() -> float:
    """Process high-water resident memory, including the interpreter."""
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes

        class ProcessMemoryCounters(ctypes.Structure):
            _fields_ = [
                ("cb", wintypes.DWORD),
                ("PageFaultCount", wintypes.DWORD),
                ("PeakWorkingSetSize", ctypes.c_size_t),
                ("WorkingSetSize", ctypes.c_size_t),
                ("QuotaPeakPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPagedPoolUsage", ctypes.c_size_t),
                ("QuotaPeakNonPagedPoolUsage", ctypes.c_size_t),
                ("QuotaNonPagedPoolUsage", ctypes.c_size_t),
                ("PagefileUsage", ctypes.c_size_t),
                ("PeakPagefileUsage", ctypes.c_size_t),
            ]

        kernel = ctypes.WinDLL("kernel32", use_last_error=True)
        psapi = ctypes.WinDLL("psapi", use_last_error=True)
        kernel.GetCurrentProcess.restype = wintypes.HANDLE
        counters = ProcessMemoryCounters()
        counters.cb = ctypes.sizeof(counters)
        read = psapi.GetProcessMemoryInfo
        read.argtypes = [wintypes.HANDLE, ctypes.POINTER(ProcessMemoryCounters), wintypes.DWORD]
        read.restype = wintypes.BOOL
        if not read(kernel.GetCurrentProcess(), ctypes.byref(counters), counters.cb):
            raise ctypes.WinError(ctypes.get_last_error())
        return float(counters.PeakWorkingSetSize) / 2**20

    import resource

    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (2**20 if sys.platform == "darwin" else 1024)


def percentiles(samples: list[float]) -> dict[str, float]:
    ordered = sorted(samples)
    return {f"p{p}": round(ordered[math.ceil(p * len(ordered) / 100) - 1], 2) for p in (50, 95, 99)}


def benchmark(size: int, rounds: int) -> dict[str, Any]:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from pulse.decision import offset, utc
    from pulse.service import Service
    from pulse.store import Store

    with (
        tempfile.TemporaryDirectory(prefix="pulse-bench-") as work,
        closing(Store(Path(work) / "local.sqlite")) as store,
    ):
        service = Service(store, [])
        start = utc()
        monitors = [service.create({}, simulation=True, at=start) for _ in range(size)]
        instants = [offset(start, i * 300) for i in range(1, rounds + 1)]
        planned = {(mid, at) for mid in monitors for at in instants}
        durations: list[float] = []
        queue_inclusive: list[float] = []

        def one(mid: int, at: str, tick: float) -> tuple[float, float]:
            before = time.perf_counter()
            row = service.run(mid, at=at)
            after = time.perf_counter()
            if row["status"] != 200 or row["observed"] != "a17c093":
                raise RuntimeError("Unexpected fixture result.")
            return (after - before) * 1000, (after - tick) * 1000

        with ThreadPoolExecutor(max_workers=WORKERS) as pool:
            began = time.perf_counter()
            for at in instants:
                tick = time.perf_counter()
                batch = [pool.submit(one, mid, at, tick) for mid in monitors]
                for item in batch:
                    elapsed, queued = item.result()
                    durations.append(elapsed)
                    queue_inclusive.append(queued)
            seconds = time.perf_counter() - began

        rows = list(store.db.execute("SELECT monitor_id, at FROM checks"))
        completed = {(r[0], r[1]) for r in rows}
        incidents = store.db.execute("SELECT count(*) FROM incidents").fetchone()[0]
        result = {
            "monitors": size,
            "rounds": rounds,
            "workers": WORKERS,
            "seconds": round(seconds, 4),
            "checks_per_second": round(len(rows) / seconds, 2),
            "service_ms": percentiles(durations),
            "including_queue_ms": percentiles(queue_inclusive),
            "peak_rss_mib": round(peak_mib(), 2),
            "persisted": len(rows),
            "missed": len(planned - completed),
            "duplicates": len(rows) - len(completed),
            "unexpected": len(completed - planned),
            "incidents": incidents,
        }
        if completed != planned or len(rows) != len(completed) or incidents != size:
            raise RuntimeError(f"Persistence or incident check failed. {result}")
        return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--case", type=int, choices=SIZES, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if not 3 <= args.rounds <= 100:
        parser.error("Use 3–100 rounds for the controlled incident sequence.")
    if args.case:
        print(json.dumps(benchmark(args.case, args.rounds)))
        return
    # A fresh process per size prevents high-water RSS carrying over between runs.
    data = {
        "platform": platform.platform(),
        "processor": platform.processor(),
        "logical_cpus": os.cpu_count(),
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "runs": [
            json.loads(
                subprocess.check_output(
                    [
                        sys.executable,
                        str(Path(__file__).resolve()),
                        "--case",
                        str(size),
                        "--rounds",
                        str(args.rounds),
                    ],
                    text=True,
                )
            )
            for size in SIZES
        ],
    }
    print(json.dumps(data, indent=2))


if __name__ == "__main__":
    main()
