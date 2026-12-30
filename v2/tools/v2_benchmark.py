"""Exercise the actual scheduler and SQLite on a disposable installation, without network access."""

import argparse
import json
import os
import tempfile
import time
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from tools.benchmark import peak_mib, percentiles


def run(folder: Path, days: int, size: int) -> dict:
    import django
    from django.conf import settings
    from django.core.management import call_command
    from django.db import connection, connections

    if settings.configured:
        raise RuntimeError("Run this benchmark in its own process.")
    os.environ.update(
        DJANGO_SETTINGS_MODULE="monitor.settings",
        PULSE_V2_HOME=str(folder),
        PULSE_V2_SMTP="off",
        PULSE_V2_INTERVAL="900",
        PULSE_V2_AUDIT_INTERVAL="86400",
        PULSE_V2_RETENTION_DAYS="7",
        PULSE_V2_CHECK_CAP="7500",
        PULSE_V2_AUDITS="yes",
    )
    django.setup()
    from django.contrib.auth.models import User

    from monitor import metrics, network, worker
    from monitor.models import Alert, Audit, Job, Observation, Site, Window

    if Path(connection.settings_dict["NAME"]).resolve().parent != folder.resolve():
        raise RuntimeError("Refusing to use a non-temporary database.")
    call_command("migrate", verbosity=0)
    users = [User.objects.create(username=f"fixture-{i}") for i in range((size + 1) // 2)]
    start = datetime(2026, 1, 1, tzinfo=UTC)
    step, day = timedelta(seconds=900), timedelta(days=1)
    sites = []
    for n in range(size):
        site = Site.objects.create(
            owner=users[n // 2],
            host=f"fixture-{n}.invalid",
            url=f"https://fixture-{n}.invalid/",
            verified_at=start,
            next_due=start,
            next_audit=start + 2 * step,
            proof_due=start + 8 * step,
            proof_method="file",
            proof_token="test-only",
            expected="fixture",
        )
        Window.objects.create(site=site, start=start, seconds=900)
        sites.append(site)
    counters = Counter()
    delays: list[float] = []
    doc = "<html><head><title>Test garden</title></head><body>Test only</body></html>"
    page = network.Sample(
        status=200,
        verdict="up",
        revision="fixture",
        size=len(doc),
        ms=100,
        html=doc,
        compression="identity",
    )

    def observe(execute, sql, params, many, context):
        op = sql.split()[0].upper()
        result = execute(sql, params, many, context)
        if op == "SELECT":
            counters["read_statements"] += 1
        if op in {"INSERT", "UPDATE", "DELETE"}:
            counters["write_statements"] += 1
            counters["rows_changed"] += max(context["cursor"].rowcount, 0)
        return result

    def fetch(url: str):
        delays.append((time.perf_counter() - arrived) * 1000)
        if url == sites[0].url and slot in (10, 11):
            return network.Sample(status=503, ms=125, error="HTTP error", verdict="down")
        return page

    def verify(*args):
        counters["proof_checks"] += 1
        return True

    # Exercise a worst-case synchronized batch. Load never leaves the fixture boundary.
    cpu, started = time.process_time(), time.perf_counter()
    try:
        with (
            patch.object(network, "fetch", fetch),
            patch.object(network, "verify", verify),
            connection.execute_wrapper(observe),
        ):
            for slot in range(days * 96):
                now = start + slot * step
                arrived = time.perf_counter()
                # 50 checks and, on some slots, up to 50 audits or proof renewals.
                for _ in range(3):
                    counters["ticks"] += 1
                    consumed = worker.tick(now, limit=50)
                    counters["jobs"] += consumed
                    if consumed < 50 and slot != 8:
                        break
                    if (
                        not Job.objects.filter(done_at=None).exists()
                        and not Site.objects.filter(next_due__lte=now).exists()
                    ):
                        break
                if (slot + 1) % 96 == 0:
                    print(
                        f"Day {(slot + 1) // 96}: {counters['jobs']} jobs, {time.perf_counter() - started:.1f}s",
                        flush=True,
                    )
        elapsed, cpu_used = time.perf_counter() - started, time.process_time() - cpu
        counts = {
            "scheduled": Observation.objects.filter(scheduled=True).count(),
            "audits": Audit.objects.count(),
            "alerts": Alert.objects.filter(delivered_at__isnull=False).count(),
            "fetches": len(delays),
            "pending": Job.objects.filter(done_at=None).count(),
        }
        expected = size * days * 96
        if counts != {
            "scheduled": expected,
            "audits": size * days,
            "alerts": 2,
            "fetches": expected + size * days,
            "pending": 0,
        }:
            raise AssertionError(counts)
        sites[0].refresh_from_db()
        stats = metrics.summary(sites[0], now)
        if stats["coverage"] != 100:
            raise AssertionError(stats)
        with connection.cursor() as cursor:
            cursor.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            cursor.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='index'")
            indexes = cursor.fetchone()[0]
        disk = Path(connection.settings_dict["NAME"]).stat().st_size
        clean = time.perf_counter()
        deleted = 0
        with connection.execute_wrapper(observe):
            while True:
                batch = worker.cleanup(start + 8 * day)
                deleted += batch
                if not batch:
                    break
        return {
            "fixture_days": days,
            "sites": size,
            **counts,
            **counters,
            "wall_s": round(elapsed, 3),
            "cpu_s": round(cpu_used, 3),
            "queue_to_fetch_ms": percentiles(delays),
            "db_bytes_before_cleanup": disk,
            "indexes": indexes,
            "rows_purged": deleted,
            "cleanup_s": round(time.perf_counter() - clean, 3),
            "peak_rss_mib": round(peak_mib(), 2),
        }
    finally:
        connections.close_all()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--days", type=int, default=7, choices=range(1, 8))
    parser.add_argument("--sites", type=int, default=50, choices=range(1, 51))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="pulse-v2-benchmark-") as temp:
        print(json.dumps(run(Path(temp), args.days, args.sites), indent=2))
