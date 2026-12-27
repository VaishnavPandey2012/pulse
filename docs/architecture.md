# How Pulse makes a decision

```text
owner browser ── same-origin API ──┐
                                   ▼
2 s scheduler ── 4 check slots ── read approved config + generation
                                   │
                     GitHub deployment / manual target
                                   │
                      bounded DNS → pinned HTTP(S) GET
                                   │
                      parse evidence → pure policy
                                   │
                SQLite transaction ─┬─ observation + next due
                                    ├─ incident + timeline
                                    └─ outbox → local capture / opt-in SMTP
```

## Decisions and verification

| Decision | Reason and alternative considered | How to test |
|---|---|---|
| Python standard library, one process | The empty Windows workspace had Python 3.13 and a GNU Rust installation without a configured native linker on PATH. Python makes the offline checker independent of compiler, package installs and services. Reassess Rust/Tokio if profiling shows capacity limits or a single executable becomes important. | Run the headless demo without a virtual environment. Run the controlled benchmark. |
| SQLite WAL with one short write lock | Transactional incident and alert edges survive restarts. A database server or external queue adds setup and operational cost for a single owner. | Run the restart, backup and rollback tests. |
| React, TypeScript and Vite assets served by Python | One origin and locally bundled fonts. A static-only dashboard cannot keep running checks when the tab closes. | Close the tab, request health, reopen history. Build the isolated static variant separately. |
| Exact HTML marker, bounded fallback modes | The standalone file may update while a cached page lags. A string check can match comments. | Review [probe behavior](probes.md) and run the stale simulation. |
| UTC, explicit unknown states and thresholds | Attributing monitor downtime to the site distorts uptime. Single-sample alerts can amplify propagation noise. | Stop the worker and inspect stale state in the test suite. Simulate missing evidence during recovery. |
| Owner host approval and pinned connections | A URL string check alone does not validate where DNS and redirects lead. | Run `python -m unittest tests.test_probe`. |

## Data model and transitions

The migration sequence in `pulse/migrations` uses SQLite user_version. Monitors store validated configuration, source watermarks, streaks and next check. Deployments record accepted targets. Checks store a sanitized result and missed intervals. Incidents own timeline events. Notifications own attempts. Metadata stores preferences and a heartbeat. Foreign keys cascade on monitor deletion. One partial unique index limits open incidents per monitor and another constraint permits one outbox record per transition.

A worker checks no more than four sites concurrently. Completion wakes the scheduler to refill free slots. No second run starts for the same monitor. Network calls occur outside the database transaction for live checks. The result is discarded if the configuration generation changed. Repeated GitHub deployment IDs cannot restart grace. Older deployment IDs cannot replace a newer target. A new successful deployment resets streaks, retains an existing open incident and records the new target. A manual rollback works by setting the previously published revision as the expected target.

The result combines three separate observations. Transport records up, down or unknown. Deployment state records manual, success, pending, failed or unknown. Verification compares the served evidence against the last confirmed target. A missing marker or unavailable source does not count as a success or site failure. Pending and unverified samples break consecutive streaks. HTTP failures remain actionable during propagation. Two bad observations of either kind open one incident. Two verified observations close it. A fresh GitHub failure may coexist with a healthy page serving the last successful SHA.

## A debugging story with a regression test

An early stamping helper replaced matches across the entire HTML document. A script containing a literal copy of the marker could be rewritten, and malformed documents without a head could pass. A controlled reproduction exposed it before the pilot. The corrected helper uses parsed tag positions to edit one explicit head, refuses ambiguous documents and parses the result again. Run `python -m unittest tests.test_cli.CliTests.test_stamp_build_output_and_rollback` to replay the script, rollback and malformed-head cases. This was a development defect, never a production incident.

A second race was found in review. An old worker could discard a result correctly but move the new configuration’s next check into the future in the error handler. Fallback now compares both generation and original due time. The regression test edits the target during a scheduled check.
