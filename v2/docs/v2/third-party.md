# Software and asset notices

The portable service uses Python and SQLite. The exact runtime set, including required transitive dependencies for Python 3.12/3.13, is pinned in requirements-v2.txt. The source builder reads the installed distribution metadata, checks versions, dependencies and reviewed notice hashes, and includes the notices in THIRD_PARTY.txt. Install dependencies separately. No wheels or browser binaries are bundled.

| Component | Declared license |
| --- | --- |
| Django, asgiref, idna, sqlparse | BSD-3-Clause |
| dnspython | ISC |
| tzdata | Apache-2.0, see bundled IANA notice |
| Waitress | ZPL-2.1 |
| WhiteNoise | MIT |
| Inter and IBM Plex Mono | SIL OFL 1.1, unmodified Latin WOFF2 and both OFL files under monitor/static |

Run `python -m tools.v2_package` from a clean Git tree in an environment with both requirements files installed. The local build requires packaging through pip-audit. Verify the archive using `python -m tools.v2_package --verify PATH`. The test-only axe-core package uses MPL-2.0 and its own npm lockfile. The development environment, optional container base image, system TLS trust store, Chromium and the external Lighthouse producer are installed separately. See their respective notices. No dashboard requests fetch remote fonts or scripts. This review checks installed notices and dependency metadata, not all optional extras or system packages.

First-party Pulse 2.0 source uses AGPL-3.0-only. Preserve LICENSE, NOTICE, third-party attribution and a prominent offer of the matching source to network users of modified deployments.
