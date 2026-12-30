# Capacity and deployment preflight · 29 December 2026

**Decision.** Keep hosted signups closed. No authorized zero-cost always-on host, tested owner staging domain, provider plan, account headroom, isolation boundary, data region, production secrets or rollback access was established. The existing portfolio is static. Its remote HEAD changed since the last handoff. Nothing was pushed, provisioned, connected to a real monitor, or charged. No assumed cloud credit, CI monitor, trial, analytics, billing API or paid fallback.

## Portable defaults

50 slots including unverified reservations, two per account, 100 accounts, 900 s availability, 86,400 s HTML audit, 604,800 s ownership renewal, seven-day rolling history. Manual checks are limited to one per ten minutes per site and 100 per UTC day globally. Operator defaults reserve 30% of 7,500 daily worker operations. At 95% of the remaining 5,250 stop discretionary audits, at 98% close enrollment, at 100% defer work as unknown. Operator halt stops new claims. Account access, export and deletion remain available. Initial challenge requests are additionally limited to 60/hour globally, ten/account/hour and six/host/hour. A sustained attack can consume verification capacity. Enforce TLS proxy and network quotas before any public deployment.

| Weekly synchronized fixture, 50 sites | Observed |
| --- | ---: |
| Scheduled slots served | 33,600 |
| Daily audits / renewals | 350 / 50 |
| Total jobs / remaining | 34,000 / 0 |
| Fetches / alerts captured | 33,950 / 2 |
| Scheduler iterations with due work | 680 |
| SQL read / write statements | 243,879 / 376,552 |
| Rows changed / index count | 215,206 / 42 |
| SQLite before cleanup / peak process RSS | 14,909,440 bytes / 59.57 MiB |
| Wall / CPU time | 498.713 / 421.156 s |
| Queue to fixture fetch p50 / p95 / p99 | 361.53 / 1,039.66 / 1,782.02 ms |
| Expiry pass | 9,803 rows in 0.397 s |

Measured with `python -m tools.v2_benchmark`, Windows, Python 3.13.3, synthetic clock and transport. The SQL totals include cleanup. No external traffic. This models contention when all sites are due together. A standard 4,800 checks + 50 audits + up to 50 renewals + 100 manual + 50 initial jobs uses 5,050 operations, leaving 200 before the stop and 2,450 including reserved capacity. Up to one worker page request at once, eight-second budget, no redirect or retry. 50 sequential timeouts take about 400 seconds. At 1 MiB each, 5,050 full-size bodies alone could transfer nearly 5 GiB per day. Most pages are smaller. Check actual traffic before enrollment.

A two-second idle loop adds up to 43,200 iterations a day and database heartbeat writes. Login/password hashing, dashboard reads, status traffic, exports, abuse, build downloads and mail relay traffic depend on demand. These and real DNS/TLS latency are outside the synchronized benchmark. Backups, WAL growth and private exports require additional storage. Neither disk nor upload bandwidth is metered by the job cap. On a new host measure disk, free space, request volume, queue age and idle transactions with a single invite first. Leave 30% headroom on **each** limiting resource. Do not enable public registration on these measurements alone.

## Optional managed runtime

[Workers limits](https://developers.cloudflare.com/workers/platform/limits/) list 100,000 requests/day and 10 ms CPU on Workers Free. [D1 pricing](https://developers.cloudflare.com/d1/platform/pricing/) lists five million rows read/day, 100,000 rows written/day and 5 GB storage. With 30% reserve those become 70,000 requests, 3.5 million reads, 70,000 writes and 3.5 GB before other account usage. [Cron Triggers](https://developers.cloudflare.com/workers/configuration/cron-triggers/) require a separate scheduled handler. These published ceilings say nothing about the owner's remaining allowance. SQLite statements cannot be equated with D1 billed rows, particularly indexed writes. Local files, pinned sockets, Django password CPU and browser isolation have no verified equivalent here. No second runtime, beta, staging or live canary was started. Reassess only with authorization for the exact account, target, cost, content and rollback. Keep the static launch page and downloads intact.
