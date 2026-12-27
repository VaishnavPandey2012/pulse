# Pulse browser client

Use Node 22 and npm from a shell in the repository root. The local check also passed on Node 20.18.0. The client and fonts use the same origin as the Python service.

```sh
npm --prefix web ci
npm --prefix web run build
python -m pulse demo
```

After the initial build, browser requests stay local unless the owner chooses an external link. The worker contacts approved sites separately. The dashboard loads at `/` with optional blue dark mode at `/?theme=dark`, the dark launch page at `/welcome` and the read-only status view at `/status`. The status component only requests the sanitized `/api/public` snapshot. No browser token or private service configuration is embedded in the bundle.

For development, run `npm --prefix web run dev` in a second terminal. It rebuilds assets in place. Reload the Python-served page to see changes. This avoids a separate API proxy and keeps owner session and origin checks active.

## Checks

```sh
npm --prefix web run lint
npm --prefix web run typecheck
npm --prefix web test
npm --prefix web run licenses
npm --prefix web audit
npm --prefix web run build
npm --prefix web run test:static
```

Use `npm --prefix web run format` to apply Biome formatting and safe fixes. The Python browser smoke test in [tools/browser_smoke.py](../tools/browser_smoke.py) covers the compiled UI with the real local API. To refresh the screenshot, use `python -m tools.browser_smoke --screenshots` with the browser test dependencies installed, then rebuild before packaging. The bundled screenshot must show only the simulated monitor.

## Static demo

`npm --prefix web run test:static` builds two isolated variants under `web/.static-test/`. Neither variant starts a worker or calls a Pulse API. Preview the non-indexable example with `python -m http.server 8780 --bind 127.0.0.1 --directory web/.static-test/preview`. The second build uses a reserved `.invalid` canonical URL to exercise metadata checks. Neither test directory is a release artifact.

To prepare a separate static artifact, set `VITE_LANDING_ONLY=1` in a clean shell, then run `npm --prefix web run build -- --outDir static-dist`. Without an approved URL it defaults to no indexing. Only after approval, set `VITE_PUBLIC_URL` to the exact canonical HTTPS URL ending in a slash and rebuild. That variant adds canonical and social preview metadata, robots instructions and a one-page sitemap. For subpaths, coordinate any site-wide robots rules with the site owner. Keep [third-party notices](THIRD_PARTY.md) with the bundle.

Use `python -m tools.preview` to serve the static build on loopback. Leave both build variables unset for the local owner dashboard.
