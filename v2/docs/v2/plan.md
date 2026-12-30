# Pulse 2.0 · portable alpha

29–30 December 2026 · private branch codex/pulse-v2 · base 5b08534fca33aeffe1f7ba00d73e8a907b6b5835 · first plan commit 8e07adf · target 0.2.0-alpha.1. Public main advanced from d0dae3f to 5e68674 during the session. The Windows tag 9c1d590 stays independent. Recorded author Vaishnav Pandey. The owner delegated the license choice. AGPL-3.0-only applies to the first-party v2 source. A modified network service must prominently offer its users the source of its version. MIT would allow private modifications with the notice retained on redistribution. See LICENSE and NOTICE.

A portfolio owner with a static HTTPS page should be able to prove the host, observe an old deployment, repair a missing title, verify the fix on a phone and share only availability. The Windows app, CLI and GitHub adapter still work offline or locally as before. Their trusted single-owner session, allowlist and database cannot serve remote users.

1. Isolate a Django LTS service, migrations, database and secrets. Require CSRF, throttled credentials, revocable sessions and one-use recovery. Test two accounts, last-slot contention and deletion.
2. Reuse the bounded transport and marker parser. Admit exact proof only, queue first work and separate unknown, stale and unavailable. Test lost proof, replay, restart, retention, two failures and two recoveries.
3. Add deterministic page findings and dated before/after evidence. Check missing → fixed → regressed → timeout. Import bounded lab evidence separately. Serve local assets and a revocable status projection.
4. Rehearse migration, restore and rollback, measure fixture capacity, run regression and responsive browser gates. Package a clean tree. Keep the beta closed pending safe compute, verified headroom and authorization.

The schema, proof and audit layer, incident worker and dashboard are implemented. The local fixture passed the first journey on desktop and phone. Browser collection, external deployment, third-party messaging and publication remain outside the verified local profile.

## Decision and trust boundaries

Use Django authentication, migrations, autoescaping and server-rendered forms behind Waitress. This avoids shipping the trusted owner API or requiring Node for a portable install. Reuse the dashboard's type and color system. Persistent local SQLite with IMMEDIATE writers serializes admission and claims. Keep network I/O outside writes. One separately supervised scheduler, no shared database filesystem, hosted browser or secondary edge implementation.

```text
browser → loopback or approved TLS proxy → Waitress → CSRF + Django session
                                               ↓ owner filter
public slug → availability projection ← private SQLite → leased worker
                                                   ↓ exact proof + pinned TLS
                                           verified page → derived evidence
                                                   ↓
                                           incident → durable alerts
```

Protect against cross-account ID substitution, CSRF, brute force, replay of proof, rebinding, redirect escape, untrusted HTML/JSON, duplicate jobs, quota exhaustion and disclosure after revocation. Use scoped lookups, opaque identifiers, rotating codes, global and per-host limits, bounded parsing and a public allowlist. Assume a trusted machine and operator. Local disk theft, compromised DNS or host, other tenants of a shared origin, hostile routes to public addresses and an offline runner remain risks. Restrict egress at the host. No private API proxy, telemetry, live pilot or paid fallback.

See [capacity](capacity.md), [operations](operations.md) and [verification](verification.md) for gates.
