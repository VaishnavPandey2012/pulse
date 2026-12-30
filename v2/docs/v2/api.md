# Pulse 2.0 HTTP contract

Server-rendered HTML, UTF-8. Mutations are form POSTs with a same-origin Django CSRF token. Session cookies are HttpOnly and SameSite Strict. HTTPS mode sets Secure and HSTS. No CORS or token-bearing GET mutations. Successful writes redirect to the current private page or show the recovery code once. Validation errors appear as escaped messages. Anonymous private requests redirect to sign-in. Inaccessible records return 404, failed CSRF 403, excessive authentication attempts 429. Credential forms allow letters, numbers, dots, underscores and hyphens in usernames and require new passwords of 12–256 characters. Passwords and random recovery codes are stored as salted Django hashes.

| Route | Purpose |
| --- | --- |
| GET /health/ | JSON status ok (200) or unknown (503) from worker liveness, pressure and halt state |
| GET /privacy/ and /source/ | Acceptable use, privacy and abuse contact. Source downloads only when the operator supplies a matching ZIP and checksum. |
| GET or POST /register/, /login/, /recover/ | username and password, plus code for recovery. Registration and reset display a fresh one-use code. |
| POST /logout/ | Invalidate current session |
| GET or POST /settings/ | Password confirmation and action rotate, sessions or delete. Rotation replaces recovery code. Sessions revokes all browser sessions. Deletion cascades to every owned site. |
| GET /, /sites/{id}/ | Owner overview, site details, recent checks, findings, notifications and sharing |
| POST /sites/add/ | url, method file or dns and optional expected. Uses one site reservation. |
| POST /sites/{id}/challenge/ or verify/ | Replace an unused proof with method, or verify the current challenge. 30-minute expiry, one minute between attempts. Only the worker fetches a page. |
| POST /sites/{id}/pause/, resume/, remove/ | Stop, resume or permanently delete a site. Changing host requires a separate proof and record. |
| POST /sites/{id}/revision/ | expected, grace (0–86400 seconds), optional rollback=on. Empty target disables comparison. |
| POST /sites/{id}/rules/, recheck/ or import/ | Repeated exclusions fields, queue a manual observation, or multipart report file up to 2,000,000 bytes. Lab imports are separate from fix decisions. |
| GET /sites/{id}/preview/ | Private projection using optional name |
| POST /sites/{id}/publish/, share/ or revoke/ | Service name, availability incident ID in incident, or revoke the entire link and reset selections |
| GET /status/{opaque key}/ | Public HTML containing chosen name, health, latest time, coverage and selected availability incidents only. No-store. |
| GET /export/ or /sites/{id}/export/ | Download private JSON snapshot of account or site without proof values, password hashes, session IDs or public keys |
| GET or POST /operator/ | Staff capacity and health. POST action halt or resume. |

The existing CLI and desktop server retain their separate API. No private GitHub tokens, real SMTP addresses, arbitrary request headers, destination IPs or webhooks can be submitted here.
