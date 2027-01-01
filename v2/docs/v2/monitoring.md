# Pulse 2.1 desktop alpha

Download the package for your computer from the [release](https://github.com/VaishnavPandey2012/pulse/releases/tag/v0.2.1-alpha.1). Compare its SHA-256 with the adjacent checksum. These builds have no verified publisher signature or notarization. Keep platform protections enabled.

- Windows x64 uses a portable EXE. Quit Pulse 2.0 before starting the new application. Existing Pulse2 accounts stay local. The first upgrade takes a separate database backup before migration.
- Linux x64 uses a tar.gz built on Ubuntu 24.04. Extract the folder and launch the Pulse executable in a desktop session. Keep the accompanying files in place.
- macOS on Apple silicon uses a ZIP. Extract the application and open Pulse. If Gatekeeper blocks it, review the source and your organization’s policy before proceeding.

Create a local account, retain the recovery code and verify a public HTTPS hostname you control. Select **Monitoring** on the site page. Keep Pulse running on an awake computer. Data lives in the Pulse2 folder under Windows Local App Data, macOS Application Support or the Linux user data directory. Back up the whole folder privately with the app closed. Never open the newer schema in the old app. To roll back, close the new app, set aside its folder, restore the older copy and launch the previous build.

## Choose checks

- TLS expiry uses the certificate from the verified HTTPS connection. Fewer than 30 days remaining opens an incident. A TLS validation failure is reported separately from the remaining lifetime.
- GitHub follows successful deployments from one public repository and environment. Choose the commit length used by your HTML pulse-revision tag. The comparison waits ten minutes from deployment. A failed lookup leaves the last confirmed target in place. Public GitHub API limits apply. Changing the source clears the prior target.
- DNS compares the current set of public A and AAAA addresses with the first observed set. A CDN rotation can cause an expected change. Review the addresses and accept the new baseline if appropriate.
- API monitoring checks one read-only same-host GET path without credentials, query or fragment. Choose a 2xx status and optionally a dot-separated JSON field and public scalar value. Keep sensitive values out of these fields. Refused, truncated or blocked checks stay inconclusive.
- Daily HTML audits include metadata, headings, JSON-LD syntax and structure, document language, labels and alternative text. These are limited source checks. They cannot certify compliance or search eligibility.
- Optional resource audits alternate between links and assets, checking up to 12 distinct same-host public URLs within a time and byte budget. Only 404 and 410 count as missing. Numbers refer to links or asset references in source order. Redirects, queries, external hosts and scripts that generate links are outside this check.
- The browser lab requires an installed Chrome, Edge or Chromium. It uses a fresh profile and intercepts requests to replay the approved HTML with supported CSS, images and fonts. A restrictive content policy blocks page scripts. A deny-all proxy blocks other network requests. Lighthouse produces mobile performance, SEO and accessibility scores. These scores describe the replay, not live traffic. The visual comparison uses a fixed 1200 × 768 viewport. A pixel counts when a color channel changes by more than 32. A 2% change opens an incident. Review the two private screenshots before accepting a baseline.
- Availability and release incidents use two consecutive scheduled failures and recoveries. The new checks use individual conclusive samples. Maintenance windows use UTC, exclude scheduled checks from coverage and end automatically. Ownership checks still run. Check now is rate-limited.

## Manage alerts and sharing

Turn on desktop pop-ups in the controller, or enter a Discord webhook or Telegram bot token and numeric chat ID. Only use destinations you control. The private channel file is local plaintext. Protect your profile and backups. Uncheck the channel and save to remove it. Each channel receives one attempt per transition. Review the per-channel delivery log in Notifications. Delivery acceptance does not guarantee that a person read the message.

The weekly report is a downloadable HTML document spanning the preceding seven days. Open it locally or use the browser’s print dialog to save a PDF. It is private.

Preview a service name and opt in under Status page to expose a narrow status view and SVG badge. Hosted instances can use the generated README Markdown. A portable desktop instance listens only on loopback. For public static hosting, download the status ZIP and put its files on a host you control. Update the two relative links in README.md to the hosted addresses. A snapshot is dated and does not update itself. Revoking the live URL cannot remove exported copies. Never expose the owner dashboard to publish a badge.

## Build from the matching source

Install the pinned Python environment and use Node 22.24.0 for the lab. Run `npm ci --ignore-scripts` in tools/lab. The lab includes the Node license and installed package notices. On Windows install node-win-x64@22.24.0 with npm in .pulse-lab-runtime using --ignore-scripts. The builder checks its SHA-256. Follow [Windows packaging](windows.md) and use a fresh output directory. In the public source snapshot, the Linux and macOS builder is `python -m tools.v2_desktop_build`. The packaged service self-test uses only temporary local data. Run the Windows EXE with --lab-test to verify the isolated browser engine with synthetic data.
