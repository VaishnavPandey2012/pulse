# Contributing to Pulse

Bug reports with synthetic examples are welcome. Contribute only code you have the right to offer under [AGPL-3.0-only](LICENSE). By submitting a patch you agree to license it on those terms. Credit third-party work, preserve notices and document compatibility. Operators of modified network versions must prominently offer remote users the corresponding source for the running version at no charge. Include build and installation scripts. Never include secrets, databases or private configuration. Reproduce a real deployment question with simulated input and a small regression test. Keep the dashboard usable without SMTP or GitHub. Avoid network requests in tests.

## Local checks

Use Python 3.12 or 3.13 in a virtual environment and Node 22 with npm. Activate the environment before running these commands.

```sh
python -m pip install -r requirements-dev.txt
ruff check pulse tests tools
ruff format --check pulse tests tools
mypy pulse
python -m unittest discover
python -m pulse demo --headless
npm --prefix web ci
npm --prefix web run lint
npm --prefix web test
npm --prefix web run build
npm --prefix web run licenses
npm --prefix web run test:static
npm --prefix web audit
pip-audit -r requirements-dev.txt
python -m playwright install chromium
python -m tools.browser_smoke
python tools/benchmark.py
```

Browser tests run a temporary service and intercept the probe at its transport boundary. They use installed Windows Chrome where available. Use `python -m tools.browser_smoke --screenshots` to intentionally refresh fixture images, then rebuild the UI. Use `npm --prefix web run dev` for watch builds while the Python server serves the compiled UI. Restart after backend changes.

## Ideas for future improvements

1. **Show the grace deadline in local time.** Add the computed deadline to the pending view, alongside an explicit timezone. Cover a non-UTC locale, zero grace and the exact deadline with deterministic tests.
2. **Explain the uptime denominator.** Add an accessible details control showing known and unknown counts for the retained window. Extend the read model with counts. Test two successes, one failure, an unknown sample and a gap without changing the 66.67% result.
3. **Make the latest observation easy to share privately.** Add a button that copies a plain-text verdict, UTC timestamp and HTTP status, excluding the URL, configured text, revisions and logs. Test keyboard activation, denied clipboard permission and the absence of sensitive fields.

Include test output, UX screenshots when appropriate and a note on privacy implications. No change should enable monitoring, telemetry or email by default. See [security reporting](SECURITY.md).
