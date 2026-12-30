"""Small, read-only GitHub Deployments client. No remote URLs are followed."""

from __future__ import annotations

import http.client
import json
import re
import threading
import time
from datetime import UTC, datetime
from typing import Any
from urllib.parse import urlencode, urlsplit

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
    path: str, query: dict[str, str | int], token: str | None, deadline: float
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
        raise _Unavailable("Check the repository name and GitHub Deployments read permission.")
    if response.status != 200 or response.incomplete:
        raise _Unavailable("GitHub data unavailable. Retry the lookup later.")
    rows = json.loads(response.body)
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise ValueError
    return rows


def _order(row: dict[str, Any]) -> tuple[datetime, int]:
    created = datetime.fromisoformat(row["created_at"])
    identifier = row["id"]
    if created.tzinfo is None or type(identifier) is not int or not 0 < identifier < 2**63:
        raise ValueError
    return created.astimezone(UTC), identifier


def discover(repo: str, environment: str, token: str | None = None) -> dict[str, str]:
    """Return a proposed destination for review. Never follow data from GitHub."""
    validate(repo, environment)
    hints: list[str] = []
    result = latest(repo, environment, token, hints=hints)
    if not result["revision"]:
        raise ValueError(result["detail"])
    return {"url": hints[0] if hints else "", "revision": result["revision"]}


def latest(
    repo: str, environment: str, token: str | None = None, *, hints: list[str] | None = None
) -> dict[str, Any]:
    """Report latest attempt and separately identify the last active success."""
    unknown = {"state": "unknown", "revision": None, "deployed_at": None, "id": 0}
    try:
        validate(repo, environment)
    except (TypeError, ValueError):
        return {**unknown, "detail": "Invalid repository or environment."}
    try:
        deadline = time.monotonic() + 12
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
                instant = _order(current)[0].isoformat().replace("+00:00", "Z")
                url = current.get("environment_url")
                if hints is not None and isinstance(url, str) and url.startswith("https://"):
                    try:
                        probe.validate_url(url, [urlsplit(url).hostname or ""])
                    except ValueError:
                        pass
                    else:
                        hints.append(url)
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
