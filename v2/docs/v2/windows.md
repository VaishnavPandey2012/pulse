# Portable Windows application

For the current Pulse 2.1 desktop release, read [Monitoring and desktop packages](monitoring.md). The new binary is Pulse-2.1-Windows-x64.exe. Use the Node and lab preparation steps there before building. The older package below is retained for rollback.

Use **Pulse-2.0-Windows-x64.exe** from the private alpha bundle. Compare its SHA-256 with its own .exe.sha256 file. This build is unsigned. A matching checksum establishes file integrity, not publisher trust. Never disable Windows security to run it. The public Windows Connect preview and original demo-first release are different artifacts.

Double-click to open Pulse. The small controller starts a loopback-only service, an independent scheduler and a browser tab. Choose **Create account** on first use and save the recovery code. No system Python, Node, GitHub login, paid account or terminal is needed. **Open dashboard** reopens the tab. Closing the tab leaves the worker running. **Stop and quit** closes the service and worker. The database and secret live under %LOCALAPPDATA%\Pulse2, separate from the original %LOCALAPPDATA%\Pulse directory.

Only add sites you control. Verify a file or TXT record for the exact host. Until verified, Pulse cannot check the page. Local status links only work on the same machine. The controller disables external binding and mail delivery. Use the source link in the footer for the matching release code. See [operation and recovery](operations.md).

Before upgrading close Pulse and privately back up the entire Pulse2 folder to a new location. Preserve the previous binary. On rollback close the newer application, keep its state in a separate folder and restore the earlier verified snapshot to an empty Pulse2 directory. Start the old binary only against its matching data. Check the site history and heartbeat. Do not merge data from Pulse Connect.

## Build and verify

Build on Windows x64 with Python 3.13 and Tk. Install the pinned packaging environment from deploy/v2/windows.txt in a fresh virtual environment. Prepare the verified source ZIP and its adjacent SHA-256 file from a clean commit in a development environment with requirements-v2.txt and requirements-dev.txt. A matching ZIP accompanies each private build.

```powershell
python -m tools.v2_package
python -m tools.v2_windows_build --source <matching-source.zip>
python -m tools.v2_windows_smoke dist/Pulse-2.0-Windows-x64.exe --source <matching-source.zip>
Get-FileHash dist/Pulse-2.0-Windows-x64.exe -Algorithm SHA256
```

Substitute the actual source archive path. Build outputs may differ across machines, so always test the exact executable distributed. The builder refuses to overwrite a previous release. Use a separate output folder for subsequent builds. The smoke test uses disposable data and suppresses the actual desktop browser launch. It checks the source contents, registration, restart, login, local assets, health and shutdown. It does not establish Authenticode trust or test Explorer interactively.
