# What a Pulse check proves

A successful HTTP request can return an old page. Read the deployment source, reachability and content verdict separately. Pulse observes one response from the machine where it runs. A different region, browser cache or service worker can still see another build.

## Reproduce a mismatch and a rollback offline

These commands use an isolated HTTP response over a private socket pair. The fixture name never authorizes a network destination. The URL `https://demo.invalid/portfolio/` is a label. No website or public DNS lookup is needed.

```sh
python -m pulse check --fixture stale --json
python -m pulse check --fixture stale --expected a17c093 --json
python -m pulse check --fixture missing --json
python -m pulse check --fixture outage --json
```

| Simulated case | HTTP | Expected | Observed | Verdict | Exit |
| --- | --- | --- | --- | --- | ---: |
| Stale page | 200 | b82f614 | a17c093 | mismatch | 1 |
| Intentional rollback to A | 200 | a17c093 | a17c093 | verified | 0 |
| Marker absent | 200 | b82f614 | unknown | unverified | 3 |
| Outage | 503 | b82f614 | unknown | unreachable | 4 |

These four CLI results were reproduced on 27 December 2026. The other fixture choices are `match`, `malformed` and `timeout`. A one-shot check reports the immediate comparison. A stored monitor can remain pending through propagation.

## Choose the evidence

| Mode | Target and interpretation |
| --- | --- |
| `marker` | Put exactly one `<meta name="pulse-revision" content="b82f614">` in the final page head. Pulse compares the parsed value exactly. Use a full public commit SHA for GitHub integration. A missing, malformed or duplicate marker is unverified. |
| `file` | Point directly at a UTF-8 plain-text file containing one identifier. Pulse trims outer whitespace. Success establishes the version of that file alone. |
| `text` | Check for a case-sensitive substring in decoded source. Scripts, comments and hidden text can also match. The observed revision stays empty. |
| `health` | Check HTTP 2xx status. The observed revision stays empty. Useful for API health endpoints. |

Identifiers use 1–64 ASCII letters, digits, periods, underscores or hyphens and begin with a letter or digit. Pulse rejects several common credential prefixes. Only supply deliberately public identifiers, source text and paths. Never put a credential in an identifier, URL, page title or expected string. HTML and text use UTF-8. JavaScript is never executed. An incorrect or dishonest build stamp can give a false impression of freshness.

## Destination and resource limits

Authorize only public sites you control. Pass `--allow-host` once per approved hostname to `check` or `serve`. Exact hostnames apply to all paths on that host. A shared host may serve sites belonging to other people. Confirm the specific URL and obtain permission before enabling a monitor. Prefer HTTPS. Plain HTTP has no transport authenticity.

- Only ordinary HTTP and HTTPS ports are supported. The URL must contain a DNS name and an ASCII path. Use Punycode and percent-encoded paths when necessary. IP literals, credentials, query strings, fragments, embedded whitespace and ambiguous paths are rejected.
- Every hop validates the URL, resolves the absolute hostname and rejects any non-public answer. The socket connects to a checked numeric IP and verifies its peer. HTTPS verifies the certificate using the original hostname. System proxy settings are ignored. Up to three redirects per attempt may land on approved hosts. HTTPS downgrades are blocked.
- Per process, request slots start at least 500 ms apart per hostname. The default eight-second network budget covers DNS, socket IO, redirects and one retry combined. Settings allow 1–30 seconds and 0–2 retries. Connection failures and HTTP 408, 500, 502, 503 or 504 can retry. A Retry-After response suppresses that retry. Eight outstanding DNS lookups are permitted. An expired OS lookup can finish later without initiating a connection.
- The wire reader caps header reads at 64 KiB, then adds a 1 MiB response budget. The decoded body limit is 1 MiB. Pulse requests identity encoding. It cannot verify content from compressed, partial, oversized or truncated responses. A safety block produces an unknown reachability result. Probe output excludes page bodies, raw headers and exception messages.

Use an egress firewall as a second control on any host with unusual routes to internal networks. DNS controls alone cannot prove ownership or make a publicly routed address safe in every environment.

## Read-only GitHub source

Choose the exact repository and environment configured by the owner, for example `owner/repository` and `github-pages`. Confirm which workflow builds the published artifact. A branch tip, an Actions success and a Pages deployment can describe different revisions. For full commit markers select **GitHub deployment SHA**. For supported run IDs use the Pages option below. For other marker formats or missing deployment records, use a manual target tied to the actual artifact.

Pulse calls only the fixed HTTPS origin `api.github.com` using GET. Public data can be read without a token when GitHub permits it. For restricted data, provide `PULSE_GITHUB_TOKEN` only to the local service process. Limit a fine-grained token to the one required repository and Deployments read access. Requests never follow API redirects or URLs embedded in payloads. Tokens stay out of monitor URLs, responses and SQLite.

The client requests 20 deployments for the configured environment and inspects up to five distinct matching attempts, examining up to 20 statuses each. It sorts the returned records by creation time and ID. A single lookup has a 12-second network budget. Normally a confirmed success costs two API requests. A pending or failed newer attempt may require extra requests to find the last active success. A rollback is a new deployment ID pointing at an older SHA.

If the API denies access, throttles the client, times out or returns inconsistent data, Pulse reports unknown source state. The HTTP check still runs. A rate-limit response starts an in-memory cooldown using the advertised wait where available. The lookup is bounded and cannot reconstruct all historical deployments. Verify the environment manually if no recent active success is available.

### GitHub Pages build IDs

Choose **HTML marker** and **GitHub Pages build ID**. Enter the repository, its environment (usually `github-pages`) and the workflow filename (for example `deploy.yml`). A private repository needs Actions and Deployments **read** access on that repository. Keep the token in the local process environment. Never enter a token in the dashboard.

The supported workflow uses a job named `build` that stamps `pages-<GITHUB_RUN_NUMBER>-<GITHUB_RUN_ATTEMPT>` into the HTML, followed by a job named `deploy` that publishes that artifact. Scheduled builds can reuse a commit. Pulse matches the successful deployment to one completed run for the configured workflow and commit, then checks the deployment job timing. The GitHub log link contributes identifiers only. The client never follows it.

Pulse looks at up to ten successful runs and up to three job attempts with a maximum of 30 jobs per attempt in a 24-second lookup budget. On a deploy-only retry, the build attempt determines the expected marker. Missing permissions, unsupported workflows, conflicting job records and ambiguous runs leave verification unknown. The HTML never supplies the expected ID. Keep a manual source for custom job names or other artifact conventions.

Existing monitors keep their selected source. If a SHA monitor observes a Pages run marker, Pulse asks you to change the source before opening a mismatch incident. Edit the monitor and select the Pages option to enable automatic matching. The build number must come from the same workflow each time.

References — [workflow runs](https://docs.github.com/en/rest/actions/workflow-runs) and [jobs by attempt](https://docs.github.com/en/rest/actions/workflow-jobs).

## Manual audit

An owner can run the audit for an approved monitor through `POST /api/monitors/{id}/audit`. It runs separately from scheduled checks. It uses the same network safeguards, restricts requests to the original origin, follows no redirects and sends up to six serial GETs in 25 seconds. It reads robots.txt first, checks the target page, samples one eligible sitemap and checks up to three distinct same-origin links among the first 100 anchors. Link numbers refer to anchors with a nonempty href.

The audit respects the parsed crawl delay and request rate, waits at least a second between requests and stops on unsupported wildcard policies, ambiguous robots responses or host backoff. It reports certificate expiry with a warning below 30 days, the first 120 normalized title characters when safe, canonical agreement, common indexing directives, response codes and a basic sitemap signature. These are observations. A redirect is recorded as its HTTP status. No URL is submitted to a search engine. There is no ranking prediction or exhaustive link, robots or XML validation.

## Verification and references

```sh
python -m unittest tests.test_probe tests.test_github tests.test_audit
```

Tests use local sockets and controlled API responses. No live GitHub credential or public site was used. Platform references reviewed 27 December 2026 include [GitHub deployments](https://docs.github.com/en/rest/deployments/deployments), [deployment statuses](https://docs.github.com/en/rest/deployments/statuses), [REST versioning](https://docs.github.com/en/rest/about-the-rest-api/api-versions), [rate limits](https://docs.github.com/en/rest/using-the-rest-api/rate-limits-for-the-rest-api), [Python address classification](https://docs.python.org/3.12/library/ipaddress.html) and [robots parsing](https://docs.python.org/3.12/library/urllib.robotparser.html).
