# Local fixture benchmark

Measured on 27 December 2026 using the Pulse 0.1.0rc1 working tree. The sample describes this computer and this simulation only.

Run from the repository root with Python 3.12 or newer. The benchmark creates temporary databases, makes no external requests and returns JSON.

```sh
python tools/benchmark.py
```

## Measured results

| Monitors | Saved checks | Timed seconds | Checks/s | Peak process RSS | Missed | Duplicate | Incidents |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 10 | 50 | 0.2579 | 193.84 | 27.77 MiB | 0 | 0 | 10 |
| 100 | 500 | 2.9659 | 168.58 | 28.60 MiB | 0 | 0 | 100 |

Each sample uses elapsed wall time on a monotonic clock. Percentiles use nearest rank across individual checks. All latency values are milliseconds.

| Monitors | Measurement | p50 | p95 | p99 |
| ---: | --- | ---: | ---: | ---: |
| 10 | Service call through commit | 18.56 | 25.10 | 28.69 |
| 10 | Round start through commit | 39.38 | 56.06 | 63.81 |
| 100 | Service call through commit | 20.25 | 46.36 | 87.73 |
| 100 | Round start through commit | 319.79 | 633.32 | 750.82 |

When 100 checks arrive together, queueing dominates the tail. At p95, a request took 46.36 ms inside the service and a check completed 633.32 ms after the batch started. A pilot should measure queue delays with real network latency before changing concurrency.

## How to reproduce it

- Windows 11 build 28020, Intel Core i3-1005G1, four logical processors, 7.70 GiB RAM visible to Windows. CPython 3.13.3 and SQLite 3.49.1. The benchmark also has a Linux RSS path, unmeasured here.
- Each monitor count gets a fresh child process and a new on-disk SQLite database in WAL mode. Peak resident memory includes interpreter startup, setup, measurements and validation. On Windows this is the process peak working set.
- The [harness](../tools/benchmark.py) creates simulated monitors and runs five synchronized batches using four threads. All checks use the real service, private sockets with HTTP 200, marker comparison, grace logic, database commit and incident recording. The fixture serves A while the simulated deployment expects B.
- The simulated clock advances five minutes per round. Wall-clock timing starts at the first batch and ends after the fifth completes. Setup, database validation and teardown are outside that interval. Throughput is committed checks divided by timed seconds.
- A missed check is a planned monitor and simulated timestamp absent from SQLite. The script checks the full set and fails on a missing, extra or duplicate observation, unexpected fixture response or incorrect total incident count. Both runs had zero extra observations. Use `--rounds 10` for a longer sample.

This was a single short run on a shared development computer. Small samples make p99 noisy. No live DNS, TLS, CDN, external HTTP, GitHub API, SMTP, browser, scheduler wakeups or network delays were measured. These results cannot establish production capacity, long-term uptime or real scheduling reliability.
