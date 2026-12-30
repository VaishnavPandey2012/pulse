# Scheduled checks and recovery

Run `python -m monitor start` for both local processes. To supervise them separately, use `python -m monitor migrate`, then run `python -m monitor web` and `python -m monitor worker` in separate terminals with the same private `PULSE_V2_HOME`. `python -m monitor once` processes a single bounded batch against that database. Stop with Ctrl+C. Never run this worker against a desktop or demo database. Closing the browser leaves the worker running. Sleep, power loss and a stopped process leave gaps.

## What counts

- Verification creates a first job, an active schedule and an ownership renewal deadline. A site gets a deterministic offset of 1 to 900 seconds by default. The next scheduled due time advances in fixed steps. Pausing closes the active window. Resume opens a new one. Pause sites before changing the interval and resume them after restarting both processes so historical windows retain the correct cadence.
- Due checks and daily audits use distinct job keys. A due ownership renewal blocks other jobs for that site. A failed renewal, including an unavailable proof, revokes the public link and sharing selections, cancels pending work and pauses the site until the owner proves control again. Keep the file or TXT record in place.
- HTTP 2xx is reachable even if an incomplete document cannot prove a revision. Ordinary 4xx and 5xx, TLS failures, timeouts and connection failures count as down. Access restrictions (401, 403, 407 and 451), 429, blocked redirects and ambiguous resolver or runner errors count as unknown for availability. Use the final HTTPS URL. The worker refuses redirects.
- Seven-day observed availability includes scheduled, first, manual and daily GETs. Divide reachable by reachable plus down. Coverage uses only eligible scheduled observations divided by scheduled slots falling in active windows, including missing slots. A manual success cannot fill a gap. Empty denominators show insufficient data. Checks at exactly the seven-day cutoff drop out. A stale heartbeat (60 seconds), deferred work or expired proof yields unknown health.
- Only distinct scheduled slots advance incidents. Reachability and freshness have independent two-failure and two-success streaks. Missing markers, unknown outcomes and gaps break the corresponding streaks. An HTTP 200 serving an old marker is reachable and stale after grace. Stale content during propagation is pending. An intentional rollback sets a new expected target and resets release streaks. Already-open incidents still need two verified recoveries.
- With a 15-minute interval, detection or recovery usually takes 15 to 30 minutes after a sustained change, plus queue delays, missing samples and any remaining release grace. Open and close times are when Pulse had evidence, not exact outage boundaries.
- First, manual and daily HTML checks evaluate the [versioned rules](rules.md). A missing or incomparable sample cannot close a finding. Slowdown uses a fixed three-sample baseline per active monitoring configuration and three recent successful samples. A recheck reevaluates all enabled rules. Raw pages and exception text are discarded.

## Reliability and limits

SQLite IMMEDIATE transactions serialize claims. The worker leases one due job at a time across processes, oldest slot first, in batches of five. Network work runs outside write transactions. A 45-second lease can be reclaimed after a crash. The worker checks lease, attempt, site generation, owner and deletion state before committing. Each job can create only one observation. The worker skips obsolete intervals after downtime. Missed slots remain in the coverage denominator.

The default `PULSE_V2_CHECK_CAP=7500` permits 5,250 job attempts per UTC day after reserving 30%. This counts worker attempts including first checks, renewals, manual jobs and daily audits. It does not measure a provider's CPU, storage or HTTP quotas. Initial user-triggered proof operations, authentication and manual enrollment have separate limits. At 4,988 attempts daily audits are deferred. At 5,145 new enrollment and manual requests pause. At 5,250 further checks wait for UTC midnight. Login, export, deletion and health reporting remain available. A manual operator halt persists until explicitly resumed.

Once an hour, cleanup removes expired samples, completed jobs, audits, closed incidents, delivered or exhausted alerts, resolved findings and closed active windows in batches of up to 1,000 rows per category. Large backlogs may require multiple passes. Open incidents, unresolved findings, fixed timing baselines, pending messages and active configuration remain until resolved or deleted. Manage private backups and exports separately.

## Alerts

A unique opening or recovery alert is recorded with the incident change and is visible in the app immediately. By default delivery records an in-app acknowledgement without network access. Optional operator-only mail requires explicit local configuration. Set `PULSE_V2_SMTP=yes` and supply `PULSE_V2_SMTP_HOST`, `PULSE_V2_SMTP_FROM`, `PULSE_V2_SMTP_TO`, `PULSE_V2_SMTP_USER` and `PULSE_V2_SMTP_PASSWORD` through the worker's private environment. Use only an already authorized, no-cost relay. No account can choose a recipient or relay. There is no implied per-user email delivery.

The worker validates the public hostname, pins the resolved peer and verifies implicit TLS on port 465. Messages contain only an incident number, time and transition. Delivery retries definite errors after 60 and 120 seconds, in site order. After three failed attempts check relay settings. Interrupted delivery is marked uncertain and never blindly repeated. Check receipt before manual follow-up. Relay acceptance does not prove inbox delivery.

## Reproduce locally

```sh
python manage.py test monitor.worker_tests
python -m tools.v2_benchmark --days 1 --sites 1
python -m tools.v2_benchmark
```

The benchmark creates a disposable database, migrates it, provisions synthetic sites and replaces only the network functions. It runs real queue, policy, audit, delivery and cleanup code. Default load synchronizes 50 sites in each 15-minute slot, with daily audits, one ownership renewal per site and a controlled outage and recovery. Times measure local execution, with no simulated WAN wait. SQL counters count statements and changed rows, including cleanup. They do not estimate rows scanned or provider billing. The weekly run uses due-time ticks only, so idle polling and normal dashboard traffic need separate accounting in the [capacity worksheet](capacity.md).
