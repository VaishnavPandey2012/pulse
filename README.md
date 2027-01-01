# Pulse 2.1

**[Download the Windows x64 alpha](https://github.com/VaishnavPandey2012/pulse/releases/download/v0.2.1-alpha.1/Pulse-2.1-Windows-x64.exe)** · [Windows checksum](https://github.com/VaishnavPandey2012/pulse/releases/download/v0.2.1-alpha.1/Pulse-2.1-Windows-x64.exe.sha256) · [Desktop releases and source](https://github.com/VaishnavPandey2012/pulse/releases/tag/v0.2.1-alpha.1) · [Website](https://vaishnavpandey.dev/pulse/)

Track a GitHub deployment through to the page your visitors receive. The new Monitoring panel brings TLS expiry, DNS changes, API health and broken resources together. Set desktop, Discord or Telegram alerts and schedule maintenance in UTC.

## Start with 2.1

1. Choose Windows x64, Linux x64 or macOS Apple silicon. Verify the checksum. The desktop packages are unsigned and the Mac build is not notarized. Close older versions and back up your Pulse2 folder before upgrading.
2. Open Pulse. Sign in or create a local account, then add a public HTTPS page you control. Verify its hostname with a file or DNS TXT record.
3. Open **Monitoring** to follow a public GitHub deployment environment or configure checks. Add the pulse-revision meta tag to compare a release. Keep Pulse open and your computer awake.
4. Review the weekly report, share a status page with a README badge, or download a static status snapshot. Live desktop links are local to your computer.

Daily HTML checks cover SEO, JSON-LD and accessibility. The optional browser lab runs Lighthouse and compares screenshots on an isolated replay. It requires Chrome, Chromium or Edge. Scripts and third-party resources are blocked, so lab results can differ from live visits.

[Monitoring guide and limits](v2/docs/v2/monitoring.md) · [Source and verification](v2/docs/v2/verification.md) · [Operations](v2/docs/v2/operations.md) · [License](v2/LICENSE) · [Third-party notices](v2/THIRD_PARTY.txt)

The v2 directory corresponds to version 0.2.1-alpha.1. Its source manifest identifies the tested build revision. Earlier versions are preserved below.

## Previous Windows release · Pulse 2.0

**Is the page up, and is it the version you shipped?** Pulse checks your website from your own computer. It tracks availability and release markers separately, explains what needs fixing, and compares the next check with the evidence it saved.

[**Download for Windows x64**](https://github.com/VaishnavPandey2012/pulse/releases/download/v0.2.0-alpha.1/Pulse-2.0-Windows-x64.exe) · [SHA-256](https://github.com/VaishnavPandey2012/pulse/releases/download/v0.2.0-alpha.1/Pulse-2.0-Windows-x64.exe.sha256) · [Release files](https://github.com/VaishnavPandey2012/pulse/releases/tag/v0.2.0-alpha.1) · [Product page](https://vaishnavpandey.dev/pulse/) · [Try the simulation](https://vaishnavpandey.dev/pulse/#demo)

![Pulse 2.0 showing a reachable page with a stale revision and a missing title, using simulated checks](v2/docs/v2/screenshots/detail-1440.png)

### Start on Windows with 2.0

1. Open **Pulse-2.0-Windows-x64.exe**. This portable alpha is unsigned. Windows may show a publisher warning. Compare the file with the release checksum and verify its origin.
2. Create a local account. Save your one-time recovery code somewhere private.
3. Add the exact public HTTPS page you manage. Verify its hostname using the supplied file or DNS TXT value, then keep the proof published. No GitHub account or payment is required.
4. Review the first check. For release comparisons, add a pulse-revision meta tag to the final HTML head and enter the expected revision. After changing a page, choose **Verify fix** to compare the results.
5. Leave the controller open and the computer awake. **Stop and quit** stops checks. Pulse 2 uses its own local data folder and leaves the original Windows workspace untouched.

[Phone layout](v2/docs/v2/screenshots/detail-390.png) · [Before](v2/docs/v2/screenshots/before-1440.png) · [Verified fix](v2/docs/v2/screenshots/after-1440.png) · [Windows guide](v2/docs/v2/windows.md)

### What runs locally in 2.0

Pulse checks availability every 15 minutes and runs eight lightweight page checks daily by default. History covers seven days. Checks outside the measured period or missed while offline remain gaps. Alerts stay in the app. Imported Lighthouse reports are user supplied. Status links are off until you enable them and remain local in the Windows app.

The portfolio is a static preview. Your own computer supplies the storage, bandwidth and uptime. This release does not include an always-on hosted monitoring service.

### Pulse 2.0 source and verification

The [2.0 source snapshot](https://github.com/VaishnavPandey2012/pulse/tree/v0.2.0-alpha.1/v2) contains the earlier lockfiles, migrations, notices and build tools. Its build identifier refers to the original tested source, independent of the public Git tag.

[Run from source](v2/docs/v2/operations.md) · [Tests](v2/docs/v2/verification.md) · [Audit rules](v2/docs/v2/rules.md) · [API](v2/docs/v2/api.md) · [Safety](v2/docs/v2/plan.md) · [Capacity](v2/docs/v2/capacity.md) · [Contributing](v2/CONTRIBUTING.md)

First-party Pulse 2.0 source is [AGPL-3.0-only](v2/LICENSE). See [scope](v2/NOTICE) and [third-party notices](v2/THIRD_PARTY.txt). The original CLI, Windows and React sources remain at the repository root with their existing terms. For the previous site-first app, [download Pulse Connect](https://vaishnavpandey.dev/downloads/Pulse-Connect-Windows-x64.exe) and its [matching checksum](https://vaishnavpandey.dev/downloads/Pulse-Connect-Windows-x64.exe.sha256).

## Previous Windows release · 0.1.0-rc.1

[**Download Pulse for Windows x64**](https://github.com/VaishnavPandey2012/pulse/releases/download/v0.1.0-rc.1/Pulse-Windows-x64.exe) · [Release notes and SHA-256](https://github.com/VaishnavPandey2012/pulse/releases/tag/v0.1.0-rc.1) · [Try the browser demo](https://vaishnavpandey.dev/pulse/#demo)

1. Download **Pulse-Windows-x64.exe** and double-click it. The app is portable and includes its runtime. This preview is unsigned, so Windows may display a publisher warning. Check the download against the release checksum.
2. The local dashboard opens in your browser. The sample deployment succeeded at **b82f614**, but the page still serves **a17c093** with HTTP 200. Select **Recover demo site** and inspect **Incidents** to see how two matching samples resolve the incident.
3. To check a site you control, enter its exact hostname in the Pulse window, choose **My sites**, then **Add monitor** in the browser. For revision verification, stamp the final HTML with the build identifier. See the [setup guide](docs/launch/setup.md).
4. Leave Pulse open while checking sites. **Stop and quit** shuts down the worker. History stays in `%LOCALAPPDATA%\Pulse`. Offline demo and My sites use separate databases.

[Launch page](https://vaishnavpandey.dev/pulse/) · [Launch film](https://vaishnavpandey.dev/pulse/#overview) · [Build and test the Windows app](docs/windows.md)

![A simulated successful deployment still serving the previous revision](web/public/screenshots/dashboard.png)

[Mobile view](docs/screenshots/dashboard-390.png) · [Recovery history](docs/screenshots/recovery-1440.png) · [Blue launch page](docs/screenshots/landing-1440.png) · [MacBook dashboard tour](docs/screenshots/explore-1440.png)

## Original CLI and desktop guides

- [Install, Docker, export, backup, upgrade, rollback and uninstall](docs/operations.md)
- [GitHub Pages setup](docs/launch/setup.md) and [workflow example](examples/pages.yml)
- [Probe behavior](docs/probes.md), [architecture and decisions](docs/architecture.md), [local API](docs/api.md)
- [Local benchmark](docs/benchmark.md), [release notes](CHANGELOG.md), [development guide](CONTRIBUTING.md) and [security policy](SECURITY.md)
