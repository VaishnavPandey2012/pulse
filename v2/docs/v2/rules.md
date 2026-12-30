# What each observation proves

Pulse 2.0 checks the **exact public HTTPS page** approved by its owner. A path on a shared service does not establish control of the hostname. For example, a project at `username.github.io/project/` needs control of the verification file at the root of `username.github.io` or the corresponding DNS name. A separate custom domain can be easier. Apex, www and other subdomains each require their own proof.

Use the challenge shown for that account and host. Choose a TXT record at `_pulse.<host>` or put only the token in `https://<host>/.well-known/pulse-verification.txt`. Leave the proof in place for scheduled revalidation. A DNS check asks the configured recursive resolver for an absolute TXT name. The file check requires HTTP 200, a complete body of at most 512 bytes and an exact match after trimming outer whitespace. No proof request follows redirects. A blocked, missing or unverifiable proof cannot authorize a check.

## Transport and observation

Use port 443 and a hostname. Internationalized names normalize to IDNA ASCII. Paths use ASCII or percent-encoded UTF-8. Credentials, queries, fragments, IP literals, ambiguous escapes and dot segments are rejected. Use the final HTTPS address. A redirect, including a same-origin redirect, ends the check without visiting the next URL. A changed destination needs a separate approval. Pulse never follows page links or loads page scripts, fonts, frames or images. There is no optional crawl.

Each sample has one GET with an eight-second network budget, no application retries, the [original pinned transport](../probes.md), and eight simultaneous outbound slots per process. The transport checks every resolved address, verifies the connected peer and TLS hostname, requests identity encoding and caps the body at 1 MiB. Latency measures elapsed time from starting the check through the bounded response, including local pacing and DNS. It does not measure browser rendering. The encoding describes that one response, so an identity response says nothing about support for compression on other requests.

| Observation | Availability treatment |
| --- | --- |
| HTTP 2xx | Up even if the revision is stale or unavailable |
| 401, 403, 407, 451 | Access denied, excluded |
| 429 | Rate limited, excluded |
| Other 4xx, 5xx, timeout, refused connection, TLS or HTTP protocol failure | Down from this runner |
| Redirect, safety block, ambiguous local network or resolver failure, unavailable runner | Unknown, excluded |

Only a single valid active `<meta name="pulse-revision" content="b82f614">` can establish an observed revision. Missing, malformed or duplicate markers cannot verify a release. An unset expected revision leaves freshness unverified. A deliberate rollback should set the expected revision to the known rollback identifier and begin a new grace window.

## Lightweight rule catalog, version 1.0

The first check, daily audit and manual **Verify fix** action use the same rules when auditing is enabled. Rules read complete UTF-8 HTTP 200 HTML or XHTML only. A timeout, partial body, unsupported encoding, invalid text or failed request cannot close a finding. Each stored result includes the rule ID, version, priority, confidence, impact, repair and retest guidance. P1 comes first. Excluded rules are omitted. Exclude intentional choices such as a non-public search listing or a CSS image layout that already reserves space.

| ID | Priority | Evidence that opens a finding | Suggested repair |
| --- | --- | --- | --- |
| `title` | P1 | No nonempty title in the page head | Add a concise descriptive title in the head |
| `noindex` | P1 | A robots meta or X-Robots-Tag directive contains noindex or none | Remove the directive only if the page should be indexed |
| `description` | P2 | No nonempty meta description | Summarize the page in a description tag |
| `viewport` | P2 | No nonempty viewport meta | Set device width and an initial scale of one |
| `canonical` | P2 | Two distinct nonempty canonical href strings | Keep one intended target. Relative and absolute spellings may be equivalent, so inspect both |
| `slowdown` | P2 | Three recent comparable GETs each exceed the baseline by both 200 ms and 50% | Check cache and server behavior, then collect three more samples |
| `size` | P3 | Complete document exceeds 256 KiB | Check large inline assets and unused markup |
| `dimensions` | P3 | An image with src or srcset lacks positive integer width or height | Supply dimensions or reserve space in CSS |

Timing uses the median of the first three successful comparable GETs as the fixed baseline. At least six samples are required. All three recent samples must return within tolerance to resolve a slowdown. A mixed group stays inconclusive. A response delay alone cannot identify a cause. The remaining rules check source markup and make no ranking or user-experience guarantees.

For example, a page without a title yields “No nonempty title in the page head”. Add `<title>Winter portfolio</title>` to the deployed head and select **Verify fix**. A successful retest stores “Title: Winter portfolio” and resolves the finding. Removing it reopens that same rule. Sensitive-looking or long titles are withheld and raw HTML is never retained. Keep secrets and personal information out of titles.

## User-supplied Lighthouse lab reports

Browser jobs are disabled. This installation has no proven disposable non-root Chromium sandbox with restricted subresource egress and hard resource limits. Neither a web handler nor the worker launches a browser. The local command below **validates an existing report**. It cannot collect one. Use only reports from an independently isolated [Lighthouse](https://github.com/GoogleChrome/lighthouse) environment authorized for the same page. No audit service, API key or outbound submission is required.

```sh
python -m monitor.evidence https://portfolio.example/work/ lighthouse.json --output reduced.json
```

The offline command accepts up to 16 MiB, prints the supported fields and creates a new reduced file without overwriting anything. Import the reduced file privately on the verified site's dashboard. Uploads are limited to 2,000,000 bytes. Report URLs must match the exact page, including all reported final URLs. JSON must be UTF-8 with unique keys. The importer validates the timestamp, Lighthouse version, device, throttling method and metric ranges. It discards traces, screenshots, page content, raw user-agent text and network logs. Treat the original report and the reduced file, which still contains the page URL, as private.

Lab results include the supplied device profile and measurement time, available browser version, throttling method, performance score out of 100, largest contentful paint (ms), cumulative layout shift (unitless) and total blocking time (ms). Missing metrics are unavailable. Imported evidence is untrusted and cannot verify ownership, determine availability or resolve a finding. Lab data cannot establish real-user INP, traffic or search rank.

Run the offline evidence suite with `python -m unittest monitor.evidence_tests tests.test_probe` from the environment with the Pulse 2.0 requirements installed.
