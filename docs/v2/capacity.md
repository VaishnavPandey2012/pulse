# Capacity preflight • 2026-12-29 UTC

No approved always-on host, shared resource ledger or authenticated free hosting plan has been established. No provisioning. Hosted site allowance is **zero** until verified. An existing device consumes electricity, disk and bandwidth and must stay online. A local deployment has no cloud service bill. Existing static hosting does not run a Python worker.

## Optional target evaluation

[Workers limits](https://developers.cloudflare.com/workers/platform/limits/) list 100,000 requests/day and 10 ms CPU per free invocation. [Cron](https://developers.cloudflare.com/workers/configuration/cron-triggers/) invokes scheduled handlers. [D1](https://developers.cloudflare.com/d1/platform/pricing/) lists 5 million rows read and 100,000 rows written per day and 5 GB total storage. These advertised limits do not establish actual account headroom. Reserve at least 30% before subtracting shared demand. A ceiling of 70,000 requests, 3.5 million reads, 70,000 writes and 3.5 GB is still subject to per-invocation and per-database limits. No verified equivalent to the pinned transport, local WAL, browser isolation or runtime has been demonstrated on Workers. No second implementation or paid fallback.

## Starting envelope

At 50 active sites and 15 minutes, 96 slots/site/day yield 4,800 samples/day or 33,600/week. Budget 50 daily page analyses, ownership renewals, first checks, bounded manual requests and failures separately. Count redirects and retries as fetches. One-minute Cron would add 1,440 invocations/day. CPU, wall time, open sockets, queue age, proof traffic, dashboard polling, authentication, exports, status views, builds, alerts, index updates, cleanup and backups compete for resources. SQLite changes are not D1 row charges.

Subtract measured peak shared consumption from 70% of every hard allowance before dividing by measured marginal cost per site. Round down and take the minimum, including CPU, egress, connections, storage and write headroom. Unknown inputs close public admission. Disable discretionary audits, close enrollment and defer new slots in that order. Maintain access to account deletion, export and health. Deferred slots cannot prove availability.
