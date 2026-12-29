# Local API

Use the printed loopback origin. GET / issues a fresh-process owner cookie on a trusted local computer. Dashboard mutations require that cookie, the exact Origin, X-Pulse header and JSON. Requests are limited to 8 KiB, 60 writes per minute per instance, 16 concurrent HTTP sessions and four simultaneous checks. Owner responses contain private operational data. Do not proxy this API onto a network.

The following examples use a local demo server and a private temporary cookie jar. Use curl.exe in PowerShell or curl in a POSIX shell. The POST example simulates recovery.

```sh
curl -fsS -c .pulse/session.cookie http://127.0.0.1:8765/ -o .pulse/home.html
curl -fsS -b .pulse/session.cookie http://127.0.0.1:8765/api/state
curl -fsS -b .pulse/session.cookie -H 'Origin: http://127.0.0.1:8765' -H 'Content-Type: application/json' -H 'X-Pulse: 1' -d '{"step":"recover"}' http://127.0.0.1:8765/api/demo
```

| Method and path | Request and result |
|---|---|
| GET /api/health | 200 and worker running, or 503 and stale after 15 seconds |
| GET /api/public | Opted-in names, verdicts, fixed incident summaries and times. No demo sites, targets, logs, mail or URLs. |
| GET /api/state | Owner monitors, latest 60 checks per target, last 50 deployments and incidents, recent events, worker, settings and last 100 notification records |
| POST /api/demo | step is start, advance, recover, missing, outage or reset. Reset replaces simulation history. |
| POST /api/monitors | Create, immediately attempt a check and schedule. Example below. |
| POST /api/monitors/{id}/edit | Partial monitor configuration. A target change resets streaks. |
| POST /api/monitors/{id}/pause, /resume, /check, /audit | Empty JSON object. Only approved live monitors can run a manual audit. |
| POST /api/monitors/{id}/delete | Requires `{"confirm":true}`. Deletes the monitor and local history. |
| POST /api/settings | Example `{"email":"capture","retention_days":30}`. Email options are off, capture and separately enabled smtp. |

Example create body for an explicitly authorized site. Supply a repository in owner/name form for deployment lookup instead of a manual expected revision.

```json
{
  "name": "Project docs",
  "url": "https://example.org/project/",
  "mode": "marker",
  "expected": "b82f614",
  "repo": "",
  "environment": "github-pages",
  "interval_s": 300,
  "grace_s": 600,
  "timeout_s": 8,
  "retries": 1,
  "failures": 2,
  "recoveries": 2,
  "public": false
}
```

For a GitHub Pages build ID, set `mode` to `marker`, supply `repo` and `environment`, and set `pages_workflow` to a filename such as `deploy.yml`. An empty or omitted workflow on creation preserves SHA matching for GitHub monitors. Set the field back to an empty string when switching away from the Pages source. See [supported workflow conventions](probes.md#github-pages-build-ids).

All successful mutations return the updated state. Errors return an error string and HTTP 400, 403, 404, 413, 429 or 500. Timestamps are UTC ISO 8601. An example of the core check fields follows.

```json
{"status":200,"reachability":"up","verdict":"mismatch","expected":"b82f614","observed":"a17c093","action":"Check the published artifact, target URL and CDN cache."}
```

The TypeScript contract is in [model.ts](../web/src/model.ts). Use the CLI export for full retained history. The session expires on process restart. Reload the dashboard, then repeat the cookie bootstrap if needed.
