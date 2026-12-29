"""Small, read-only GitHub Deployments client. No remote URLs are followed."""

from __future__ import annotations

import http.client
import json
import re
import threading
import time
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode

from . import probe

_ORIGIN = "https://api.github.com"
_LIMIT = 5
_LOCK = threading.Lock()
_RESUME = 0.0
_STATES = {
    "success": "success",
    "error": "failed",
    "failure": "failed",
    "inactive": "unknown",
    "pending": "pending",
    "in_progress": "pending",
    "queued": "pending",
}


class _Unavailable(Exception):
    pass


def validate(repo: str, environment: str) -> None:
    if (
        not isinstance(repo, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]{0,38}/[A-Za-z0-9_.-]{1,100}", repo)
        or repo.split("/")[1] in (".", "..")
        or not isinstance(environment, str)
        or not environment.strip()
        or len(environment) > 255
        or not environment.isprintable()
    ):
        raise ValueError("Specify owner/repository and the exact deployment environment.")


def _get(
    path: str, query: dict[str, str | int], token: str | None, deadline: float, *, collection: str = ""
) -> list[dict[str, Any]]:
    global _RESUME
    limit = "GitHub rate limit reached. Waiting before the next lookup."
    with _LOCK:
        if time.monotonic() < _RESUME:
            raise _Unavailable(limit)
    headers = {
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2026-03-10",
    }
    if token:
        if not re.fullmatch(r"[!-~]{1,1024}", token):
            raise _Unavailable("Check the GitHub credential format.")
        headers["Authorization"] = f"Bearer {token}"
    response = probe._request(f"{_ORIGIN}{path}?{urlencode(query)}", deadline, extra=headers)
    fields = response.headers
    if response.status == 429 or (
        response.status == 403
        and ("retry-after" in fields or fields.get("x-ratelimit-remaining") == "0")
    ):
        delay = 60.0
        if fields.get("retry-after", "").isdigit():
            delay = max(delay, float(fields["retry-after"]))
        if fields.get("x-ratelimit-reset", "").isdigit():
            delay = max(delay, float(fields["x-ratelimit-reset"]) - time.time())
        with _LOCK:
            _RESUME = time.monotonic() + min(delay, 86_400)
        raise _Unavailable(limit)
    if response.status in (401, 403, 404):
        raise _Unavailable(
            "Check repository access, Deployments read permission and Actions read for Pages IDs."
        )
    if response.status != 200 or response.incomplete:
        raise _Unavailable("GitHub data unavailable. Retry the lookup later.")
    rows = json.loads(response.body)
    if collection:
        if not isinstance(rows, dict) or not isinstance(rows.get(collection), list):
            raise ValueError
        items = rows[collection]
        if type(rows.get("total_count")) is not int or rows["total_count"] < len(items):
            raise ValueError
        if collection == "jobs" and rows["total_count"] != len(items):
            raise _Unavailable("The workflow has too many jobs to verify safely.")
        rows = items
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError
    return rows


def _order(row: dict[str, Any]) -> tuple[datetime, int]:
    created = datetime.fromisoformat(row["created_at"])
    identifier = row["id"]
    if created.tzinfo is None or type(identifier) is not int or not 0 < identifier < 2**63:
        raise ValueError
    return created.astimezone(UTC), identifier


WORKFLOW = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.-]{0,99}\.ya?ml")
PAGES_ID = re.compile(r"pages-[1-9][0-9]{0,18}-[1-9][0-9]{0,18}")


def _positive(value: Any) -> int:
    if type(value) is not int or not 0 < value < 2**63:
        raise ValueError
    return value


def _pages_id(
    repo: str, workflow: str, sha: str, status: dict[str, Any], token: str | None, deadline: float
) -> str:
    """Resolve a successful deployment to its build job without reading the monitored URL."""
    base = f"/repos/{repo}/actions"
    # Never forward credentials to a URL from an API payload.
    link = status.get("log_url") or ""
    pattern = rf"https://github\.com/{re.escape(repo)}/actions/runs/([1-9][0-9]{{0,18}})(?:/job/([1-9][0-9]{{0,18}}))?/?"
    ref = re.fullmatch(pattern, link, re.ASCII | re.IGNORECASE)
    if link and not ref:
        raise _Unavailable("Cannot link this deployment to a GitHub Actions run.")
    runs = _get(
        f"{base}/workflows/{workflow}/runs",
        {"head_sha": sha, "status": "success", "per_page": 10},
        token,
        deadline,
        collection="workflow_runs",
    )
    when = _order(status)[0]
    candidates = []
    for run in runs:
        if (
            run.get("head_sha") != sha
            or run.get("conclusion") != "success"
            or run.get("status") != "completed"
            or run.get("path") != f".github/workflows/{workflow}"
            or run.get("repository", {}).get("full_name", "").lower() != repo.lower()
        ):
            continue
        if ref:
            if _positive(run["id"]) != int(ref[1]):
                continue
        else:
            # A repeated scheduled build can publish the same commit. Require
            # a unique run and a deploy job spanning this deployment status.
            start = _order(run)[0]
            end = datetime.fromisoformat(run["updated_at"])
            if not start <= when <= end:
                continue
        candidates.append(run)
    if len(candidates) != 1:
        raise _Unavailable(
            "Cannot identify a single successful Pages run. Check the workflow and retry."
        )
    run = candidates[0]
    rid = _positive(run["id"])
    number = _positive(run["run_number"])
    last = _positive(run["run_attempt"])
    for attempt in range(last, max(0, last - 3), -1):
        jobs = _get(
            f"{base}/runs/{rid}/attempts/{attempt}/jobs",
            {"per_page": 30},
            token,
            deadline,
            collection="jobs",
        )
        if any(
            job["run_id"] != rid or job["head_sha"] != sha or job.get("run_attempt", attempt) != attempt
            for job in jobs
        ):
            raise ValueError
        if attempt == last:
            (deploy,) = [job for job in jobs if job["name"] == "deploy"]
            if deploy["conclusion"] != "success" or (ref and ref[2] and deploy["id"] != int(ref[2])):
                raise ValueError
            if (
                not datetime.fromisoformat(deploy["started_at"])
                <= when
                <= datetime.fromisoformat(deploy["completed_at"])
            ):
                raise _Unavailable("The deployment time does not match the deploy job.")
            deploy_start = datetime.fromisoformat(deploy["started_at"])
        builds = [job for job in jobs if job["name"] == "build"]
        if not builds:
            continue
        (build,) = builds
        if (
            build["conclusion"] != "success"
            or datetime.fromisoformat(build["completed_at"]) > deploy_start
        ):
            raise ValueError
        return f"pages-{number}-{attempt}"
    raise _Unavailable("No successful build job found in the last three attempts.")


def latest(
    repo: str, environment: str, token: str | None = None, *, pages_workflow: str = ""
) -> dict[str, Any]:
    """Report latest attempt and separately identify the last active success."""
    unknown = {"state": "unknown", "revision": None, "deployed_at": None, "id": 0}
    try:
        validate(repo, environment)
        if pages_workflow and not WORKFLOW.fullmatch(pages_workflow):
            raise ValueError
    except (TypeError, ValueError):
        return {**unknown, "detail": "Invalid repository or environment."}
    try:
        deadline = time.monotonic() + (24 if pages_workflow else 12)
        base = f"/repos/{repo}/deployments"
        rows = _get(base, {"environment": environment, "per_page": 20}, token, deadline)
        matching = [d for d in rows if d.get("environment") == environment]
        state = ""
        seen: set[int] = set()
        for deployment in sorted(matching, key=_order, reverse=True):
            identifier = deployment["id"]
            path = f"{base}/{identifier}"
            if deployment["url"].lower() != (_ORIGIN + path).lower():
                raise ValueError
            if identifier in seen:
                continue
            if len(seen) == _LIMIT:
                break
            seen.add(identifier)
            statuses = _get(f"{path}/statuses", {"per_page": 20}, token, deadline)
            current = max(statuses, key=_order) if statuses else None
            if current and current.get("environment") not in (None, "", environment):
                raise ValueError
            if (
                current
                and current.get("deployment_url", _ORIGIN + path).lower() != (_ORIGIN + path).lower()
            ):
                raise ValueError
            attempt = _STATES[current["state"]] if current else "pending"
            if not state:
                state = attempt
            if current and attempt == "success":
                revision = deployment["sha"]
                if not re.fullmatch(r"[a-fA-F0-9]{40}(?:[a-fA-F0-9]{24})?", revision):
                    raise ValueError
                if pages_workflow:
                    revision = _pages_id(repo, pages_workflow, revision, current, token, deadline)
                instant = _order(current)[0].isoformat().replace("+00:00", "Z")
                return {
                    "state": state,
                    "revision": revision,
                    "deployed_at": instant,
                    "id": identifier,
                    "detail": "Latest successful deployment."
                    if state == "success"
                    else "Latest attempt has no confirmed success. Comparing the last successful revision.",
                }
        return {
            **unknown,
            "state": state or "unknown",
            "detail": "No active success in recent deployments.",
        }
    except _Unavailable as exc:
        return {**unknown, "detail": str(exc)}
    except (
        OSError,
        http.client.HTTPException,
        ValueError,
        TypeError,
        LookupError,
        AttributeError,
        OverflowError,
        RecursionError,
    ):
        # Credentials, remote diagnostics and potentially private paths never
        # cross the boundary to the dashboard, logs or database.
        return {
            **unknown,
            "detail": "Unable to confirm GitHub data. Check connectivity and configuration.",
        }
