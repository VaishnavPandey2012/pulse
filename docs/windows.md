# Windows desktop build

For Windows users, [download the portable application](https://github.com/VaishnavPandey2012/pulse/releases/download/v0.1.0-rc.1/Pulse-Windows-x64.exe) and follow the [quick start](../README.md). No administrator access or separate runtime is required. The launcher binds the server to a free loopback port. Use the URL displayed in the launcher if a browser does not open. It always starts with the offline demo. Choose **My sites** to resume your own checks. Only enter hostnames that you manage.

Both databases and the list of approved hostnames stay under `%LOCALAPPDATA%\Pulse`. Close Pulse before copying the folder for a backup. To upgrade, close Pulse and replace the executable. To uninstall, close Pulse and remove the executable. Keep the data folder if you want to preserve history.

## Maintainer build

Use Windows x64, CPython 3.13 with Tk, and Node with npm. Run the production web build first, with the landing-only and canonical variables unset. Use a fresh environment to avoid bundling development packages. The final check requires Playwright and Chrome. The EXE itself needs only a web browser.

~~~powershell
npm --prefix web ci
npm --prefix web run build
py -3.13 -m venv .venv-build
.\.venv-build\Scripts\python -m pip install pyinstaller==6.22.3 pillow==13.0.0
.\.venv-build\Scripts\python -m tools.build_windows
.\.venv-build\Scripts\python -m pip install playwright==1.66.1
.\.venv-build\Scripts\python -m tools.windows_smoke dist/Pulse-Windows-x64.exe
Get-FileHash dist/Pulse-Windows-x64.exe -Algorithm SHA256
~~~

The smoke test copies the binary to a new folder and removes developer tools from the child PATH. It uses disposable databases, exercises the workspace switch, loads the bundled dashboard and verifies incident recovery, missing markers, outages and replay without monitoring any real site. It also checks shutdown. The test suppresses opening a second default browser. The production launcher opens the default browser automatically.

This preview is unsigned. Compare the SHA-256 value with the one on the release page. Never disable Windows security protections to open a download.
