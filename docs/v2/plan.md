# Pulse 2.0 implementation record

Base [5e68674](https://github.com/VaishnavPandey2012/pulse/commit/5e6867432d6da85cf870a6574750fb5872669fb7) on main. Work on feat/pulse-v2. Proposed service preview 0.2.0-alpha.1. Keep the Windows 0.1.0-rc.1 distribution and portfolio deployment independent.

## Who this serves

A portfolio owner with an HTTPS page, including a static page outside GitHub, needs to know whether visitors can reach the page and whether the intended release arrived. They need dated evidence to verify a fix without paying for an account.

## Baseline on 29 December 2026

[Unmodified branch run](https://github.com/VaishnavPandey2012/pulse/actions/runs/52567572187) passed five jobs. Each Python 3.12/3.13 and Windows/Linux pairing ran 67 tests. Seven web tests, two static builds, Playwright, container build, type checks, lint and both advisory scans passed. The offline demo returned HTTP 200 with a17c093 instead of b82f614, then resolved after two matches. CLI tests exercise stale (exit 1), missing (3), outage (4) and match (0). The launcher keeps demo.db and pulse.db distinct.

The five base commits identify Vaishnav Pandey. No license file existed. With the owner's delegated choice, this branch applies AGPL-3.0-only to first-party code. [Section 13](https://opensource.org/license/agpl-v3) protects remote users' access to the modified source. [MIT](https://opensource.org/license/mit) would allow closed derivatives with attribution. Existing dependency terms remain in force.

## Delivery and acceptance

1. Build an isolated service using the pinned network transport, marker parser, incident policy, SQLite and local React assets. Require authentication and exact-host proof. Prove two accounts cannot read or mutate one another's data.
2. Check an authorized fixture, record 200 plus stale release separately, capture missing title, verify the correction and reopen on regression. A timeout must preserve previous evidence. Require two independent samples per incident edge and one outbox item per transition.
3. Test the journey at phone and desktop widths, including keyboard navigation, revocable status projection, export and deletion. Run independent worker processes across restarts. Verify a backup and an old-version rollback on copies.
4. Measure a seven-day 50-site fixture and a wall-clock canary. Package matching source and notices. Keep enrollment closed where cost, ownership, isolation, recovery, runner health or quota headroom is uncertain. Never publish the desktop API. Never use CI for recurring probes.

See [architecture and threats](architecture.md) and [capacity](capacity.md).

First feature commit [35b17a2](https://github.com/VaishnavPandey2012/pulse/commit/35b17a222f5ded6e64325c4ef611fc0bcadad209) records the license and deployment decision. The service uses Flask and Waitress with a separate Python environment. Installation of the desktop runtime stays dependency free.
