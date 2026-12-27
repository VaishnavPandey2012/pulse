# Use Pulse on Windows

[Download Pulse for Windows x64](https://github.com/VaishnavPandey2012/pulse/releases/download/v0.1.0-rc.1/Pulse-Windows-x64.exe) · [Try the web demo](https://vaishnavpandey.dev/pulse/#demo)

## Replay the example

Open **Pulse-Windows-x64.exe** and keep the small Pulse window open. Your browser opens the dashboard. If you close the tab, choose **Open dashboard** to return.

The demo expects `b82f614`, while the page still serves `a17c093` with HTTP 200. Choose **Recover demo site**, then inspect **Incidents**. **Restart demo** lets you retry the grace period. **Missing marker** shows how a reachable page can remain unverified.

## Check a site you control

1. To confirm an exact revision, include a unique build identifier inside the final HTML head on each deployment. For example, `<meta name="pulse-revision" content="b82f614">`. Replace the example with your actual revision. For an unstamped page, choose a text or health check instead. Neither proves the revision.
2. In the Pulse desktop window, enter just the hostname, such as `example.org`. Use a comma between hosts. List only sites you control and include any approved redirect host. Select **My sites**.
3. Choose **Add monitor** in the browser. Enter the complete public URL including its path. Choose **HTML marker** and enter the expected revision, or choose the matching GitHub deployment source.
4. Review the schedule before saving. Inspect the expected and served revisions. Pause or remove the monitor when done.

Pulse keeps history locally and requires the PC to be awake. Close Pulse with **Stop and quit**. To resume after reopening, select **My sites**. [Windows troubleshooting and data storage](../windows.md).
