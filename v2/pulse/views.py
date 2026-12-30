"""Read models. The public response uses an independent, minimal allowlist."""

import json
import sqlite3

from .decision import Record, age, utc
from .service import Service
from .worker import smtp_ready


def daily(db: sqlite3.Connection, mid: int) -> list[Record]:
    """Owner-only calendar rollups across retained checks, including sparse days."""
    rows = db.execute(
        """
        SELECT date(at,'localtime') AS day, count(*) AS checks,
            sum(reach='up') AS up, sum(reach IN ('up','down')) AS known,
            sum(gaps) AS gaps,
            round(avg(CASE WHEN json_extract(data,'$.status') IS NOT NULL
                THEN json_extract(data,'$.latency_ms') END)) AS latency,
            sum(json_extract(data,'$.verdict')='verified') AS verified,
            sum(json_extract(data,'$.verdict')='mismatch') AS mismatches,
            sum(json_extract(data,'$.verdict')='unverified') AS unverified
        FROM checks WHERE monitor_id=? GROUP BY day ORDER BY day DESC
    """,
        (mid,),
    )
    result = {row["day"]: dict(row, opened=0, resolved=0) for row in rows}
    for column, key in (("opened_at", "opened"), ("closed_at", "resolved")):
        for day, count in db.execute(
            f"SELECT date({column},'localtime'),count(*) FROM incidents "
            f"WHERE monitor_id=? AND {column} IS NOT NULL GROUP BY 1",
            (mid,),
        ):
            if day in result:
                result[day][key] = count
    return list(result.values())


def snapshot(service: Service, public: bool = False, now: str | None = None) -> Record:
    store, at = service.store, now or utc()
    with store.transaction() as db:
        beat = store.value("heartbeat")
        stopped = not beat or age(at, beat) > 15 or age(at, beat) < -5
        monitors, sites = [], []
        for row in db.execute("SELECT id FROM monitors ORDER BY id DESC"):
            m = store.get(row[0])
            mid = m["id"]
            if public and (not m["public"] or m["demo"]):
                continue
            m["stale"] = (
                not m["demo"]
                and not m["paused"]
                and (
                    stopped or not m["last_check"] or (m["next_check"] and age(at, m["next_check"]) > 15)
                )
            )
            checks = [
                dict(json.loads(c["data"]), id=c["id"])
                for c in db.execute(
                    "SELECT id,data FROM checks WHERE monitor_id=? ORDER BY id DESC LIMIT 60", (mid,)
                )
            ]
            latest = checks[0] if checks and m["last_check"] else None
            incidents = [
                dict(i)
                for i in db.execute(
                    "SELECT id,opened_at,closed_at,reason FROM incidents WHERE monitor_id=? ORDER BY id DESC LIMIT 50",
                    (mid,),
                )
            ]
            if public:
                status = (
                    "paused"
                    if m["paused"]
                    else "unknown"
                    if m["stale"] or not latest
                    else latest["verdict"]
                )
                if status == "verified" and incidents and not incidents[0]["closed_at"]:
                    status = "recovering"
                sites.append(
                    dict(
                        name=m["name"],
                        status=status,
                        incidents=[
                            dict(opened_at=i["opened_at"], closed_at=i["closed_at"], summary=i["reason"])
                            for i in incidents
                        ],
                    )
                )
                continue
            for incident in incidents:
                incident["events"] = [
                    dict(e)
                    for e in db.execute(
                        "SELECT at,message FROM events WHERE incident_id=? ORDER BY id DESC LIMIT 100",
                        (incident["id"],),
                    )
                ]
            up, known, gaps = db.execute(
                """SELECT sum(reach='up'),sum(reach IN ('up','down')),sum(gaps)
                FROM checks WHERE monitor_id=?""",
                (mid,),
            ).fetchone()
            missed = max(0, int(age(at, m["next_check"]) // m["interval_s"])) if m["next_check"] else 0
            m.update(
                daily=daily(db, mid),
                latest=latest,
                checks=checks,
                incidents=incidents,
                uptime=round(100 * up / known, 2) if known else None,
                gaps=(gaps or 0) + missed,
                deployments=[
                    dict(d)
                    for d in db.execute(
                        "SELECT revision,at,state FROM deployments WHERE monitor_id=? ORDER BY id DESC LIMIT 50",
                        (mid,),
                    )
                ],
            )
            for key in ("generation", "bad", "good", "source_id"):
                m.pop(key, None)
            monitors.append(m)
        if public:
            return {"sites": sites}
        notices = [
            dict(n)
            for n in db.execute("""SELECT id,monitor_id,at,kind,state,attempts,detail,channel
                FROM notifications ORDER BY id DESC LIMIT 100""")
        ]
        last = max((m["last_check"] for m in monitors if m["last_check"]), default=None)
        upcoming = min((m["next_check"] for m in monitors if m["next_check"]), default=None)
        return dict(
            monitors=monitors,
            worker=dict(heartbeat=beat or None, stale=stopped, last_check=last, next_check=upcoming),
            settings=dict(
                email=store.value("email", "off"),
                smtp_ready=smtp_ready(),
                hosts=service.hosts,
                desktop=service.desktop_hosts is not None,
                retention_days=int(store.value("retention_days", "30")),
            ),
            notifications=notices,
            demo=any(m["demo"] for m in monitors),
        )
