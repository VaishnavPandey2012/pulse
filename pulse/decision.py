"""Pure verdict and incident policy. All timestamps are UTC."""

from datetime import UTC, datetime, timedelta
from typing import Any

Record = dict[str, Any]


def utc() -> str:
    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def offset(at: str, seconds: float) -> str:
    return (
        (datetime.fromisoformat(at) + timedelta(seconds=seconds))
        .isoformat(timespec="milliseconds")
        .replace("+00:00", "Z")
    )


def age(at: str, earlier: str) -> float:
    return (datetime.fromisoformat(at) - datetime.fromisoformat(earlier)).total_seconds()


def decide(m: Record, result: Record, at: str, opened: bool) -> tuple[Record, int, int, str | None]:
    """Return annotated observation, consecutive bad/good counts and optional edge."""
    check = dict(result, checked_at=at, expected=m["expected"])
    bad, good = m["bad"], m["good"]
    edge = None
    if result["reachability"] != "down":
        if m["repo"] and (m["source_state"] == "unknown" or not m["expected"]):
            check.update(
                verdict="unverified",
                action="Check GitHub deployment access and retry. The target is unknown.",
            )
        elif result["verdict"] == "mismatch" and age(at, m["deployed_at"]) < m["grace_s"]:
            check.update(
                verdict="pending",
                action="Allow propagation until the grace period ends, then check again.",
            )
    if check["verdict"] in ("mismatch", "unreachable"):
        bad, good = bad + 1, 0
        if not opened and bad >= m["failures"]:
            edge = "opened"
    elif check["verdict"] == "verified":
        bad, good = 0, good + 1
        if opened and good >= m["recoveries"]:
            edge = "resolved"
    else:
        bad, good = 0, 0
    return check, bad, good, edge
