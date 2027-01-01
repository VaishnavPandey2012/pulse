# Pulse 2.1 · 0.2.1-alpha.1

The [monitoring guide](monitoring.md) describes the desktop release and its limits. The 2.1 suite adds eleven tests for same-host resource scope and limits, JSON-LD and accessibility checks, release grace, DNS and TLS transitions, API checks, maintenance accounting, private delivery, screenshot baselines, report access and badge revocation. No production monitor or real chat recipient is used. The 14-state template suite passed 56 viewport checks with axe-core. An isolated Chromium comparison detected a deliberate background change and reported a missing image description.

# Pulse 2.0 · 0.2.0-alpha.1

Local release checks on 29–30 December 2026. Windows x64, Python 3.13.3, Django 5.2.20 and SQLite. The legacy CLI, Windows Connect, static demo and published URLs are separate. This branch has no live v2 target. All checks use synthetic data, disposable files and headless browsers.

## Reproduce

In a clean development environment, install both requirements files. Run `npm --prefix tools/axe ci --ignore-scripts` and `python -m playwright install chromium` once. Then `python -m tools.v2_verify` checks migrations, v2 tests, demo, restore, two browser journeys and accessibility. Add `--full` for the 50-site week. The original checkout also supports the checks in CONTRIBUTING.md.

| Suite | Evidence |
| --- | --- |
| Original Python | 61 tests before edits. 62 after adding the misplaced marker regression. Final run 45.064 s. |
| Pulse 2 service | 50 Django, network, rule and worker tests. Includes two tenants, concurrent admission at one remaining slot, concurrent claims, expired lease fencing, wrong and expired proofs, proof loss, single-use recovery, CSRF, rate limits, incident ordering, retention and quota recovery. One run took 8.909 s. |
| Original frontend | 6 tests, lint, production build, license inventory and both static builds passed. The installer found no outstanding advisories. |
| Dependency checks | pip-audit on both pinned requirement sets and npm audit on web and tools/axe returned zero known vulnerabilities. A metadata review cannot establish that software has no vulnerabilities. |
| Tooling | Ruff check and format on monitor, manage.py, pulse, tests and tools. mypy on pulse. Django system checks and no migration drift. |
| Legacy compatibility | Simulated grace → stale → reopened SQLite incident → two matches → resolved → unverified. Stale JSON exit 1 with HTTP 200. Outage 503. Desktop/mobile browser and Connect fixture flows passed. The published Connect EXE passed clean-folder startup, recovery, replay and shutdown with its existing SHA-256. |
| Persistence | Fresh native web and worker started twice. Local health, static files, backup, blocked overwrite, foreign and newer database refusal, restoration to a new path and rollback marker passed. A disposable original-schema backup and restore also passed integrity checking. |
| UI | 13 synthetic states at 360, 390, 768 and 1440 CSS pixels, keyboard skip and focus, horizontal overflow, privacy allowlist, console errors and failed requests. Chrome 159 and axe-core 4.14.1 reported zero issues in 52 checks. This is automated coverage, not a WCAG certification. |
| Capacity | 34,000 jobs, zero pending. [Measurements and limitations](capacity.md). |

## Local evidence, recorded UTC

The browser suite served Django through Waitress and verified the actual signup, CSRF, private dashboard, fixed-path proof, first job, response parsing, incident, retest, publish, independent anonymous session, revoke, export and delete flows. The fixture replaces the final remote socket with a private socket pair. It exercises HTTP framing and HTML parsing without connecting to an outside website. Separate tests check unsafe DNS, peer controls, invalid TLS, blocked redirects, excessive content and timeouts.

In the final 390 px glass UI run the browser closed at 10:39:13.128 on 30 December. Scheduled jobs 3 and 4 recorded stale HTTP 200 observations at 10:39:14.264 and 10:39:18.366. A scheduled HTML audit completed at 10:39:21.453. The missing title at 10:39:08.643 became “Studio garden” at 10:39:26.111. Two verified scheduled samples closed the release incident. Exactly two alert records were delivered in-app. The 1440 px run independently recorded jobs 16 and 17 at 10:38:19.207 and 10:38:23.542. Both tested the response chart with pointer input. The local cadence was accelerated to four seconds and thirteen seconds using the real clock. A full 24-hour production audit cycle remains unobserved.

The first headless signup failed with 403 because a no-referrer policy could send a null Origin. Switching to same-origin preserved cross-origin protection. Playwright also required a separate thread for synchronous database assertions. Both corrected journeys passed. An initial clean checkout timed out during concurrent npm installs and Windows cleanup. The isolated offline npm rerun on edc8295 passed startup, recovery and restart in 65.41 s. All eight legacy preview checksums matched in an isolated folder.

[Desktop](screenshots/detail-1440.png) · [Phone](screenshots/detail-390.png) · [Before](screenshots/before-1440.png) · [After](screenshots/after-1440.png)

## Boundaries

No paid service, provider signup, external monitoring, real SMTP, DNS modification, public deployment or publication. No Docker Engine, Podman or WSL was available locally. Compose and the sample TLS profile need a separate authorized runtime test. The existing machine can run the scheduler only while awake. Browser collection is disabled because full subresource isolation has not been demonstrated. [Lab imports](rules.md) accept validated user-supplied evidence. See [Windows](windows.md) and [operations](operations.md).
