# Security policy

Pulse 2.0 is a private, self-hosted alpha. See [trust boundaries](docs/v2/plan.md), [deployment controls](docs/v2/operations.md) and [data handling](monitor/templates/privacy.html). Report vulnerabilities or abuse privately to the operator through the channel that supplied access. Share a sanitized reproduction and time, never a password, recovery code, database, full target URL or proof value. No public vulnerability intake or hosted deployment is active.

## Original local dashboard and Windows build

Run Pulse on a trusted single-owner machine. All local processes are in the trust boundary. Do not expose the API to a LAN, a tunnel or the public Internet. The Docker network also needs to be trusted. Never share your database, environment, mail captures or raw exports in public.

If you find a security issue, keep it private. For this unpublished candidate, contact the maintainer through the private channel that supplied your copy. Include version, operating system, scope and a redacted reproduction with fixtures. Do not test on third-party systems. Public release is blocked until a private reporting channel is confirmed and tested. Once GitHub private vulnerability reporting is enabled, use **Security → Report a vulnerability** on the confirmed repository.

The browser gets a per-process HttpOnly, SameSite=Strict cookie on the root document. Mutations require the exact loopback origin, session and custom header. Host validation, resource caps and CSP reduce misuse. This grants access to anyone able to reach that trusted local port. The status view has a separate output allowlist. No remote identity system or HTTPS termination is provided.

Before any remote deployment, implement authenticated owner-only roles, independent public routing, HTTPS with Secure cookies, session rotation/revocation, login throttling and access-control tests. Use network egress controls in depth. Keep application secrets in the server environment. Review [probe limits](docs/probes.md) before approving hosts. Treat exported public paths and assertions as sensitive operational data.
