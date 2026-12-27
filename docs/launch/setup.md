# Check a GitHub Pages deployment

Use a local source checkout. Python 3.12 or later runs the command-line demo. The dashboard also uses Node.js and npm for its initial production build. Check the repository [quick start](../../README.md) for supported versions and platform notes. Bare package names called “pulse” belong to other projects.

## 1. See the mismatch offline

Run from the checkout root.

```sh
python -m pulse demo --headless
```

The simulated site reports a successful deployment of `b82f614` and serves `a17c093` with HTTP 200. Identify the expected ID, served ID and next action. After the grace period, repeated stale samples open one incident. Returning the intended revision twice closes it.

For a single offline comparison, try the fixture switch. The intentional mismatch exits with code 1, a match exits with 0 and missing evidence exits with 3.

```sh
python -m pulse check --fixture stale --expected b82f614 --json
python -m pulse check --fixture match --expected b82f614 --json
python -m pulse check --fixture missing --expected b82f614 --json
```

For the interactive version, build once and start the local demo.

```sh
npm --prefix web ci
npm --prefix web run build
python -m pulse demo
```

Visit [the dashboard](http://127.0.0.1:8765/) using the address printed by the process. The first run opens on an active simulated mismatch. Choose **Restart demo** to replay propagation, **Skip grace period**, expand the incident, then **Recover demo site**. Inspect the resolved incident. Try **Missing marker** to see why HTTP 200 alone is insufficient. Use Ctrl+C in the terminal to stop the service.

## 2. Stamp an artifact before publishing

For a site you control, build the page and identify the actual directory your deployment uploads. Use a well-formed UTF-8 HTML document with an explicit head. Make a disposable copy first. The following example modifies that file in place.

```sh
python -m pulse stamp dist/index.html --revision b82f614
```

Inspect the resulting head. It should contain exactly one tag like this.

```html
<meta name="pulse-revision" content="b82f614">
```

Use the full public source SHA in production. The marker and expected value must match exactly. The seven-character illustration will not match a forty-character ID. Never stamp an access token or private data.

The [example workflow](../../examples/pages.yml) also has an optional post-deployment verification job. It runs only when both repository variables are set. PULSE_URL is the full approved URL including its project subpath. PULSE_HOST is the exact host without scheme, port or path. Confirm free runner capacity and operator permission first. A failed verification job does not undo the successful publication. Check the result before deciding whether to roll back.

The default CLI performs a single comparison. The optional `--wait 120` samples a reachable stale or unmarked page about every 30 seconds, with a final observation at the deadline. The last HTTP request can use its own timeout. A match returns immediately. Blocked or unreachable destinations stop after the normal probe policy. The maximum wait is 600 seconds. JSON contains the final verdict and sample count. This CI mode creates no stored incident or recurring worker.

- **Actions build** — adapt [the example workflow](../../examples/pages.yml) in a review branch. Insert the stamp after the final generator step and before uploading the same directory. Use the source revision the job actually checked out. A separate site repository must include the stamping implementation or equivalent build logic.
- **Branch publishing** — confirm the [selected branch and folder](https://docs.github.com/en/pages/getting-started-with-github-pages/configuring-a-publishing-source-for-your-github-pages-site). When committing a prebuilt artifact, stamp a known source ID before the publish commit. Use that ID as the manual expectation. A file cannot reliably embed the SHA of the same commit that will contain it.
- **Project path or custom domain** — verify the exact visitor-facing URL, including a trailing project path such as `/guide/`. Prefer the final HTTPS destination to avoid an unnecessary redirect. Approve every host separately.

## 3. Verify a single page

Only after permission to probe the target, substitute the actual approved host, path and published identifier below. The `example.org` examples describe syntax. No public request is part of the local tutorial.

```sh
python -m pulse check https://example.org/guide/ --expected b82f614 --allow-host example.org --json
```

Read reachability and deployment evidence separately. If the ID differs, inspect the generated artifact and final destination, allow for propagation and check again. If evidence is missing, fix the marker. A blocked destination should prompt review of the URL and host allowlist. Never disable the network boundary to test a local server.

To verify an intentional rollback, select the successful rollback deployment and set the expectation to its artifact’s ID. An older SHA can be the intended one. A failed later deployment alone does not prove downtime.

## 4. Add history only when needed

After approving recurring checks, stop the demo and start the local service with the exact host.

```sh
python -m pulse serve --allow-host example.org
```

1. Open **Add monitor**. Enter a public HTTP(S) URL you control and select **HTML marker**. Use a manual revision first. For GitHub deployments, confirm the owner, repository, environment and matching source ID before choosing that source.
2. Review the interval, timeout, grace window, failure and recovery thresholds. Leave public sharing and outbound delivery off unless separately approved. Save the monitor and inspect the first completed check and worker heartbeat.

The proposed five-minute schedule and two-failure threshold can detect a continuous mismatch around 15–20 minutes after deployment when a ten-minute grace period applies. Exact timing depends on sampling, retries and worker availability. A stopped worker leaves a gap. Pause the monitor before withdrawing permission and remove it if its stored history is no longer needed.

This approach checks the served HTML. Browser-only changes, user-specific responses, scripts and all CDN locations remain outside its evidence. See [probe diagnostics](../probes.md) for common causes.
