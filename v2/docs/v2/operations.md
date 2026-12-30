# Pulse 2.0 portable alpha · operator guide

## Five-minute local start

Use Python 3.12 or 3.13 with SQLite on an existing trusted computer. Extract the verified source ZIP into a new directory. From its root in PowerShell use the following commands.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-v2.txt
.venv\Scripts\python -m monitor start
```

On Linux use `.venv/bin/python` for the last two commands. Open [the local dashboard](http://127.0.0.1:8790/). Save the recovery code privately. Register, add a public HTTPS page you control, publish the exact proof and verify. Nothing gets monitored until ownership succeeds. The app checks while the machine and worker are running, even with the browser closed. Ctrl+C stops the local stack. Restart with the same command. No scheduled task, payment, provider login, email or cloud credentials are needed. The machine supplies power, storage, network traffic and uptime. This local server is separate from Pulse Connect on port 8765. Never forward Connect.

Use a direct UTF-8 HTML page on HTTPS 443 without credentials, query, fragment, redirect or IP literal. Prove the entire hostname using the fixed file or TXT record. A project subdirectory on shared hosting is insufficient. Keep the proof published for renewals. Ownership is independent of the release marker. An optional `<meta name="pulse-revision" content="b82f614">` in the final head compared with expected b82f614 verifies a match. Observed a17c093 at HTTP 200 is reachable and stale after grace. See [rules](rules.md), [worker behavior](worker.md) and [API](api.md).

## Data lifecycle and recovery

The directory in PULSE_V2_HOME (default .pulse-v2 under the installation) holds a private secret and v2.sqlite3. Use an absolute owner-only path on persistent local disk, never a shared filesystem. The legacy Windows databases and demo databases are neither migrated nor imported. Keep the previous version and configuration. The following PowerShell example assumes an activated environment. Pick unused destinations.

```powershell
python -m monitor backup ../before-v2.sqlite3
$env:PULSE_V2_HOME = (Join-Path (Get-Location) '.pulse-restored')
python -m monitor restore ../before-v2.sqlite3
python -m monitor migrate
python -m monitor start
```

Stop both processes before upgrades. Rehearse the restore first. The copy uses SQLite backup, integrity and foreign key checks. Existing destinations are refused. A fresh home creates a new secret and invalidates sessions. Protect backups like live data, rotate within seven days and reconcile deleted accounts before restoring access. To upgrade install the new release in another directory, restore to a fresh home, review migrations, run migrate and start. Confirm health, site count and evidence. To roll back stop the new services, switch to the previous build and restore its **pre-upgrade** backup into a third, unused home. Preserve the failed copy privately. Changes since the backup require reconciliation. Never run older code against upgraded data. To exit a provider export private history, migrate the verified backup to an authorized machine and retire old access, DNS and backups only after approval. No vendor API is required.

## Private service profile

For separate supervision run `python -m monitor migrate` once, then `python -m monitor web` and `python -m monitor worker` separately in the same environment. Stop both via the supervisor. Use `python -m monitor once` for one bounded iteration. Use a separate local staff identity created by `python manage.py createsuperuser` to access /operator/. Staff capacity controls do not grant access to other owners' dashboard routes. Never enable an admin interface on the public proxy.

A candidate Compose deployment uses `docker compose -f deploy/v2/compose.yaml up --build -d` and `docker compose -f deploy/v2/compose.yaml down`. The named volume persists. Only the web process publishes a loopback port. Validate in a separate environment before use. Do not use the old demo Compose file for v2. The native HTTPS profile is for an existing, separately authorized reverse proxy. Set PULSE_V2_HTTPS_HOST to one exact DNS name, PULSE_V2_SIGNUPS=no and PULSE_V2_SOURCE to the absolute matching source ZIP alongside its .sha256. Run web and worker privately. Terminate HTTPS at the same-host proxy, supply existing certificate files and review deploy/v2/Caddyfile. Ensure the public cannot reach the upstream, operator routes, legacy service, database or private networks. Set service-level resource limits and log redaction. Do not enable these settings on plain HTTP. No certificate or domain is provisioned here.

## Troubleshooting

- **Missed checks.** Check /health/, worker logs, disk and the oldest due time. Restart the worker and wait for a new slot. Missed slots stay gaps.
- **Proof blocked.** Check exact host, DNS propagation, direct 200 file response, token expiry and safe public DNS answers. Never disable destination checks. Generate a fresh challenge after proof loss.
- **Stale release.** Check the final HTML marker and intended revision, wait through grace, then inspect the artifact and CDN. For a deliberate rollback set the earlier revision and mark rollback.
- **Failed alerts.** In-app alerts remain available. Inspect the delivery log, relay TLS and error class before retrying. Never resend an ambiguous SMTP delivery blindly.
- **Capacity.** Halt checks from the operator panel, close enrollment, inspect headroom, resolve resource pressure and resume. Use the configured UTC daily reset. Do not purchase capacity or bypass limits.

See [capacity](capacity.md) and [verification](verification.md) for actual measurements and unverified profiles.
