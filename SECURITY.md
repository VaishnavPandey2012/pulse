# Pulse security policy

Run Pulse on a trusted single-owner machine. All local processes are in the trust boundary. Do not expose the API to a LAN, a tunnel or the public Internet. The Docker network also needs to be trusted. Never share your database, environment, mail captures or raw exports in public.

Please keep security reports private. Use GitHub’s private reporting option if available. Otherwise, open an issue requesting a private contact method without including technical details, logs or personal information. In private, include version, operating system and a minimal reproduction using synthetic data. Do not test on third-party systems.

The browser gets a per-process HttpOnly, SameSite=Strict cookie on the root document. Mutations require the exact loopback origin, session and custom header. Host validation, resource caps and CSP reduce misuse. This grants access to anyone able to reach that trusted local port. The status view has a separate output allowlist. No remote identity system or HTTPS termination is provided.

Before any remote deployment, implement authenticated owner-only roles, independent public routing, HTTPS with Secure cookies, session rotation/revocation, login throttling and access-control tests. Use network egress controls in depth. Keep application secrets in the server environment. Review [probe limits](docs/probes.md) before approving hosts. Treat exported public paths and assertions as sensitive operational data.
