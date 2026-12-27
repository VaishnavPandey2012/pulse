# Running and recovering Pulse

## Install on a trusted computer

Use Python 3.12 or 3.13 with SQLite. Local verification used Python 3.13.3 on Windows 11. A fresh source checkout also needs Node.js and npm for the first web build. Node 20.18.0 was tested locally. CI targets Node 22. No Python runtime packages are required. Do not install an unrelated package named pulse.

- For an extracted candidate ZIP, compare the file hash with the supplied SHA256SUMS before extracting. In PowerShell, run `Get-FileHash -Algorithm SHA256 .\pulse-0.1.0-rc.1.zip`. On Linux use `sha256sum -c SHA256SUMS` from its directory. A checksum detects damage. Verify the origin separately.
- Run from the extracted project root. On Windows use `py -3.13` in place of `python` if needed. Use `npm.cmd` if PowerShell blocks npm.ps1.
- Run `python -m pulse demo --headless` for a disposable smoke test. Then `python -m pulse demo` loads the persistent simulation. On first run from source this runs npm ci and the locked web build when the assets are missing. To rebuild manually use `npm --prefix web ci` then `npm --prefix web run build`.
- The ordinary owner service uses `python -m pulse serve`. It starts empty in .pulse/pulse.db. The separate demo database is .pulse/demo.db. Use `--db PATH` for another file, `--port 8766` for another local port and `--no-browser` for terminal-only startup. One service holds a lock for each database.
- After a host has been approved for recurring checks, repeat `--allow-host example.org` for each authorized hostname on startup. Include approved redirect destinations. An absent allowlist blocks live probing even with existing records. Do not point demo mode at a live database. An empty allowlist still permits the isolated simulation.

For GitHub deployments give a repository and the exact environment. If needed, inject PULSE_GITHUB_TOKEN with read-only Deployments access scoped to that repository through the server environment. The dashboard never requests this credential. Recheck access before assuming that a deployment is stale. See [source and probe limitations](probes.md).

## Schedule and availability

The worker records a heartbeat roughly every two seconds. The dashboard normally polls every ten seconds. A heartbeat older than 15 seconds, a missed deadline beyond the tolerance, a failed UI refresh or missing current evidence yields unknown status. A paused monitor has no next check. Resume schedules an immediate observation. The browser can be closed. Sleep, process failure, a stopped container or shutdown stops all checks and email. There is no independent alarm for Pulse’s own failure.

By default a check is due 300 seconds after the previous observation completes. Grace is 600 seconds from deployment for content mismatches. Two consecutive bad observations open one incident. Two consecutive verified observations resolve it. For regular sampling expect roughly 10–20 minutes from publication to a stale-content alert depending on timing and alignment, and 5–10 minutes for a sustained outage or recovery. Timeouts, queues and missed observations add delay. Two immediate manual checks can also advance a streak. The defaults use an eight-second HTTP budget with one bounded retry. Source lookup has a separate budget.

Sampled uptime is **100 × up observations / (up + down observations)** with no value when there are no known samples. This includes manual observations and successful HTTP responses with stale content. Unknown results, paused time and missed checks are excluded. Gaps count full intervals elapsed after a missed due time. Late collection records those gaps on the next sample. Gaps are approximate, especially across interval changes. The result is sample-based and cannot prove continuous availability.

## Delivery and privacy

In-app notices are always recorded. Choose **Capture locally** to save RFC email files under the database directory’s mail folder. This local capture sink exercises the outbox without a network listener. To use real mail after approval, set PULSE_ENABLE_SMTP=yes and all five PULSE_SMTP_* environment values from [.env.example](../.env.example), restart and explicitly choose SMTP. Pulse uses verified implicit TLS on port 465 and one configured recipient. Demo events never go to SMTP. No live SMTP test has been performed.

The outbox serializes delivery per monitor. Definite failures retry after 60 and 120 seconds up to three attempts. Ambiguous interruptions are marked uncertain for review. A mail server accepting a message does not guarantee inbox receipt. Changing the delivery channel cancels queued old-channel attempts. An in-progress message may still arrive. Inspect Notifications or the attempts table in an export.

The database contains URLs without queries, public assertions, observations, audit summaries, deployment IDs and notification metadata. Restrict file access to the owner. No telemetry is enabled. Keep tokens and any sensitive text out of URLs, names, HTML markers and assertions. Raw history defaults to 30 days, configurable from 1 to 365. Hourly cleanup runs at startup and during service operation. Expired observations, deployments, closed incidents, old delivery records and associated captures are removed. Active incidents and their opening event remain. Current configuration, the latest audit, outstanding messages and state required to continue monitoring can remain longer. Confirmed deletion removes the monitor and its local children. Separate backups, exports and delivered mail must be managed independently.

## Backup, export, upgrade, rollback

Stop Pulse with Ctrl+C. Keep backups and exports in an owner-only directory outside the checkout. The following examples use the ordinary workspace. Use `--db .pulse/demo.db` for the simulation instead. File destinations must be new. The CLI refuses to overwrite existing files.

```sh
python -m pulse backup ../pulse-before.db --db .pulse/pulse.db
python -m pulse export ../pulse-observations.json --db .pulse/pulse.db
python -m pulse restore ../pulse-before.db --db .pulse/restored.db
python -m pulse cleanup --db .pulse/restored.db
```

Backup uses SQLite’s backup API and an integrity check. Export creates private JSON table data, including serialized config and observation fields. Restore only trusted backups. Do not copy a running WAL database directly. On upgrade keep the previous application directory and verified backup. Build the candidate separately and restore to a new path. Startup applies numbered SQL migrations in order. An unsupported newer schema is refused. Check history and an isolated demo, review the host allowlist and pending deliveries before resuming live checks. On failure stop the candidate, use the previous build with a fresh restore of the pre-upgrade backup and verify the prior incident and heartbeat. Keep the failed copy for private investigation. Do not run old code against migrated data. Changes after the backup may need manual reconciliation.

## Docker Compose and removal

```sh
docker compose up --build
docker compose down
```

Compose is provided for local review. It has not been executed on the development machine, which lacks Docker. The example publishes only 127.0.0.1:8765, serves simulation data and retains /data in a named volume. Trust the local Docker network. Keep the host mapping private. The container deliberately binds its internal interface so the loopback mapping works. Check the health endpoint after startup. To use a separately approved real workspace, supply the command list `[serve, --no-browser, --db, /data/pulse.db, --allow-host, example.org]` with the actual approved host.

To uninstall, stop the service, export any history you want to keep and remove only your extracted Pulse directory, its virtual environment and the chosen database and capture folders. A normal Compose down leaves the volume intact. Delete the specific Pulse volume only after verifying the backup and its exact identity. No startup task, cloud account or background service is installed by Pulse.
