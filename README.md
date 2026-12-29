# Pulse

**Your build passed. Did your site update?**

Pulse compares a deployment revision with the HTML actually served at a URL. It records reachability separately, waits for propagation and keeps a timeline when the two versions disagree. Designed for GitHub Pages portfolios and project documentation.

![Pulse on a MacBook showing a simulated stale deployment](web/public/media/pulse-social.png)

**0.1.0-rc.1** · Built by [Vaishnav Pandey](https://github.com/VaishnavPandey2012)

## Get Pulse for Windows

[**Download Pulse for Windows x64**](https://github.com/VaishnavPandey2012/pulse/releases/download/v0.1.0-rc.1/Pulse-Windows-x64.exe) · [Release notes and SHA-256](https://github.com/VaishnavPandey2012/pulse/releases/tag/v0.1.0-rc.1) · [Try the browser demo](https://vaishnavpandey.dev/pulse/#demo)

1. Download **Pulse-Windows-x64.exe** and double-click it. The app is portable and includes its runtime. This preview is unsigned, so Windows may display a publisher warning. Check the download against the release checksum.
2. The local dashboard opens in your browser. The sample deployment succeeded at **b82f614**, but the page still serves **a17c093** with HTTP 200. Select **Recover demo site** and inspect **Incidents** to see how two matching samples resolve the incident.
3. To check a site you control, enter its exact hostname in the Pulse window, choose **My sites**, then **Add monitor** in the browser. For revision verification, stamp the final HTML with the build identifier. See the [setup guide](docs/launch/setup.md).
4. Leave Pulse open while checking sites. **Stop and quit** shuts down the worker. History stays in `%LOCALAPPDATA%\Pulse`. Offline demo and My sites use separate databases.

[Launch page](https://vaishnavpandey.dev/pulse/) · [28-second film](https://vaishnavpandey.dev/pulse/#overview) · [Build and test the Windows app](docs/windows.md)

![A simulated successful deployment still serving the previous revision](web/public/screenshots/dashboard.png)

[Mobile view](docs/screenshots/dashboard-390.png) · [Recovery history](docs/screenshots/recovery-1440.png) · [Blue launch page](docs/screenshots/landing-1440.png) · [MacBook dashboard tour](docs/screenshots/explore-1440.png)

## Project guides

- [Install, Docker, export, backup, upgrade, rollback and uninstall](docs/operations.md)
- [GitHub Pages setup](docs/launch/setup.md) and [workflow example](examples/pages.yml)
- [Probe behavior](docs/probes.md), [architecture and decisions](docs/architecture.md), [local API](docs/api.md)
- [Local benchmark](docs/benchmark.md), [release notes](CHANGELOG.md), [development guide](CONTRIBUTING.md) and [security policy](SECURITY.md)

## Project status

This is a Windows release candidate for a trusted single-user PC. First-party source in this branch is licensed under [AGPL-3.0-only](LICENSE). See [the service plan](docs/v2/plan.md) for the separate Pulse 2.0 preview. Dependencies retain their [own licenses](web/THIRD_PARTY.md). The screenshots and walkthrough use isolated simulated checks.
