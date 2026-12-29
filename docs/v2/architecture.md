# Decision 1 • Separate trust boundaries

The local application issues an owner session to anyone reaching its root. Its records have no tenants. The new web process has a separate database, authentication, site-scoped reads and worker. No legacy routes, admin UI, token inheritance or implicit imports. Use SQLite on a single persistent local disk. A queue table and short write transactions avoid another service. Revisit this only after measuring contention. The UI has an independent build entry so the static launch page and Windows application remain usable.

```text
browser → same origin → web process → authenticated SQL → SQLite WAL
  │                           ↑                            ↕
  └→ public slug → fixed fields only            scheduler → lease
                                                     │       ↓
 operator → private CLI → backup / capacity          │  DNS / exact host proof
                                                     ↓       ↓
                                              outbox      pinned HTTPS
                                                     ↓       ↓
                                               local log  derived evidence
```

## Threats and limits

| Threat | Boundary and check |
| --- | --- |
| Tenant guessing another ID | Derive identity from an opaque session. Apply ownership before every object read or write. Use foreign keys and test with known IDs. |
| CSRF and credential guessing | Fixed origin, host check, strict cookies, JSON mutations with a required custom header, rate limits, slow password hashes and revocable sessions. Never log recovery material. |
| DNS change and redirects | Accept only exact public HTTPS names. Resolve and validate every answer. Connect to an approved address with original TLS identity. Never forward credentials. Deny internal egress separately at the host firewall. |
| Shared hosting and expired ownership | Require a root file or host TXT record. A tenant controlling just a path cannot authorize a hostname. Pause on proof loss. Discard late results after changes. |
| Hostile pages and imports | Bound time and bytes, reject unsupported encoding, extract a small set of fields, escape as text, enforce CSP. Keep browsers outside the application. |
| Downtime or overlapping workers | Expiring claims, unique slots and conditional completion. Keep monitoring health distinct from target failure. No catch-up burst. |
| Status leakage | Off initially, opaque revocable slug, fixed output fields and no caching. Public labels must be chosen for publication. |
| Lost or stolen disk | Private OS account and file permissions, encrypted storage, short backup rotation. A compromised host remains trusted. Do not distribute data with source. |
| Spend and resource abuse | Local equipment only by default. Enforce admission inside a transaction. Require a measured safe operating envelope before opening enrollment. |
