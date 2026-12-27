# Pulse

**Your build passed. Did your site update?**

Pulse compares a deployment revision with the HTML actually served at a URL. It records reachability separately, waits for propagation and keeps a timeline when the two versions disagree. Designed for GitHub Pages portfolios and project documentation.

![Pulse on a MacBook showing a simulated stale deployment](web/public/media/pulse-social.png)

**0.1.0-rc.1** · Built by [Vaishnav Pandey](https://github.com/VaishnavPandey2012) · Python 3.12+ · SQLite · React and TypeScript

[Watch the 28-second launch film](https://github.com/VaishnavPandey2012/pulse/raw/refs/heads/main/web/public/media/pulse-launch.mp4) · [See the guided walkthrough](https://github.com/VaishnavPandey2012/pulse/raw/refs/heads/main/web/public/media/pulse-walkthrough.mp4) · [Read the setup guide](docs/launch/setup.md)

Clone the repository and run commands from its root.

~~~sh
git clone https://github.com/VaishnavPandey2012/pulse.git
cd pulse
~~~

## Try the stale deployment

With Python 3.12 or 3.13, run the offline demo. No package installation, cloud account, credentials or external checks are needed.

```sh
python -m pulse demo --headless
```

The simulated deployment succeeds at **b82f614**. HTTP 200 still serves **a17c093**. One incident opens after grace, survives reopening SQLite and resolves after two matches. A missing marker is unverified.

For the interactive dashboard, run the following. A source checkout builds its UI automatically on first use with Node and npm.

```sh
python -m pulse demo
```

Open [the local dashboard](http://127.0.0.1:8765/). Choose **Recover demo site** and view **Incidents**. **Restart demo** replays the grace period. The demo database persists between runs. Use Ctrl+C to stop. Explore [the interactive landing page](http://127.0.0.1:8765/welcome) or [the local status view](http://127.0.0.1:8765/status).

![A simulated successful deployment still serving the previous revision](web/public/screenshots/dashboard.png)

[Mobile view](docs/screenshots/dashboard-390.png) · [Recovery history](docs/screenshots/recovery-1440.png) · [Blue launch page](docs/screenshots/landing-1440.png) · [MacBook dashboard tour](docs/screenshots/explore-1440.png)

## Verify one page

Stamp a public identifier into the **final generated HTML**. On your own approved hostname, after publishing that artifact, compare the exact target including its project path. Replace example.org with your authorized host. These example network commands are for the operator to run after approval.

```sh
python -m pulse stamp dist/index.html --revision b82f614
python -m pulse check https://example.org/project/ --allow-host example.org --expected b82f614 --json
```

Exit codes are 0 verified, 1 mismatch, 2 invalid input or configuration, 3 unverified and 4 unreachable. A one-shot comparison has no grace period. For a CI job, add `--wait 120` to allow a reachable page to propagate before the final result. Stored monitors also support pending. A text match, version file or health check has weaker evidence than a marker in the requested HTML.

For a separate empty owner workspace use `python -m pulse serve`. Adding a live monitor requires restarting with an explicit `--allow-host example.org` for each approved hostname. The owner then chooses **Add monitor**, enters the URL and evidence, reviews the schedule and saves. Monitoring stops while the computer sleeps or the service is stopped. This candidate is for a trusted single-user computer only.

## Project guides

- [Install, Docker, export, backup, upgrade, rollback and uninstall](docs/operations.md)
- [GitHub Pages setup](docs/launch/setup.md) and [workflow example](examples/pages.yml)
- [Probe behavior](docs/probes.md), [architecture and decisions](docs/architecture.md), [local API](docs/api.md)
- [Local benchmark](docs/benchmark.md), [release notes](CHANGELOG.md), [development guide](CONTRIBUTING.md) and [security policy](SECURITY.md)

## Project status

This is a public source preview for local use. No open-source license has been selected yet. Dependencies retain their [own licenses](web/THIRD_PARTY.md). The screenshots and walkthrough use isolated simulated checks.
