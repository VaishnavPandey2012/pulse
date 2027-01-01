"""Separate from the trusted Windows workspace. All private records descend from an owner."""

from django.contrib.auth.models import User
from django.db import models as m
from django.utils.timezone import now


def optional_time(**kwargs):
    return m.DateTimeField(null=True, **kwargs)


class Recovery(m.Model):
    owner = m.OneToOneField(User, on_delete=m.CASCADE)
    digest = m.CharField(max_length=256)


class Throttle(m.Model):
    key = m.CharField(max_length=64, primary_key=True)
    until = m.DateTimeField(db_index=True)
    count = m.PositiveIntegerField(default=0)


class Site(m.Model):
    owner = m.ForeignKey(User, on_delete=m.CASCADE)
    url = m.CharField(max_length=2048)
    host = m.CharField(max_length=253)
    verified_at = optional_time()
    proof_method = m.CharField(max_length=8)
    proof_token = m.CharField(max_length=80)
    proof_due = optional_time(db_index=True)
    proof_expires = optional_time()
    retry_at = optional_time()
    paused = m.BooleanField(default=False)
    created_at = m.DateTimeField(default=now)
    expected = m.CharField(max_length=64, default="")
    grace_until = optional_time()
    exclusions = m.JSONField(default=list)
    next_due = optional_time(db_index=True)
    next_audit = optional_time(db_index=True)
    last_manual = optional_time()
    generation = m.PositiveIntegerField(default=1)
    public_name = m.CharField(max_length=64, default="My service")
    public_key = m.CharField(max_length=64, unique=True, null=True)
    streaks = m.JSONField(default=dict)
    options = m.JSONField(default=dict)
    signals = m.JSONField(default=dict)
    baseline = m.BinaryField(default=bytes, blank=True)
    capture = m.BinaryField(default=bytes, blank=True)

    class Meta:
        constraints = [m.UniqueConstraint(fields=["owner", "url"], name="owner_url")]


class Maintenance(m.Model):
    site = m.ForeignKey(Site, on_delete=m.CASCADE)
    start = m.DateTimeField()
    end = m.DateTimeField()

    class Meta:
        indexes = [m.Index(fields=["site", "start", "end"])]


class Window(m.Model):
    site = m.ForeignKey(Site, on_delete=m.CASCADE)
    start = m.DateTimeField()
    end = optional_time()
    seconds = m.PositiveIntegerField()


class Job(m.Model):
    site = m.ForeignKey(Site, on_delete=m.CASCADE)
    kind = m.CharField(max_length=12)
    slot = m.DateTimeField()
    generation = m.PositiveIntegerField()
    lease_until = optional_time()
    attempts = m.PositiveSmallIntegerField(default=0)
    done_at = optional_time()
    error = m.CharField(max_length=128, default="")

    class Meta:
        constraints = [m.UniqueConstraint(fields=["site", "kind", "slot"], name="job_slot")]
        indexes = [m.Index(fields=["done_at", "slot", "lease_until"])]


class Observation(m.Model):
    site = m.ForeignKey(Site, on_delete=m.CASCADE)
    job = m.OneToOneField(Job, null=True, on_delete=m.SET_NULL)
    at = m.DateTimeField(default=now)
    status = m.PositiveIntegerField(null=True)
    ms = m.PositiveIntegerField(null=True)
    verdict = m.CharField(max_length=16)
    revision = m.CharField(max_length=64, default="")
    expected = m.CharField(max_length=64, default="")
    freshness = m.CharField(max_length=16)
    error = m.CharField(max_length=128, default="")
    scheduled = m.BooleanField(default=False)
    runner = m.CharField(max_length=64, default="local")

    class Meta:
        indexes = [m.Index(fields=["site", "-at"]), m.Index(fields=["site", "scheduled", "at"])]


class Incident(m.Model):
    site = m.ForeignKey(Site, on_delete=m.CASCADE)
    kind = m.CharField(max_length=16)
    opened_at = m.DateTimeField(default=now)
    closed_at = optional_time()
    shared = m.BooleanField(default=False)

    class Meta:
        constraints = [
            m.UniqueConstraint(
                fields=["site", "kind"], condition=m.Q(closed_at__isnull=True), name="single_open"
            )
        ]


class Alert(m.Model):
    site = m.ForeignKey(Site, on_delete=m.CASCADE)
    incident = m.ForeignKey(Incident, on_delete=m.CASCADE)
    event = m.CharField(max_length=16)
    created_at = m.DateTimeField(default=now)
    delivered_at = optional_time()
    next_at = optional_time()
    log = m.JSONField(default=list)
    attempts = m.PositiveSmallIntegerField(default=0)
    error = m.CharField(max_length=128, default="")

    class Meta:
        constraints = [m.UniqueConstraint(fields=["incident", "event"], name="single_alert")]


class Audit(m.Model):
    site = m.ForeignKey(Site, on_delete=m.CASCADE)
    at = m.DateTimeField(default=now)
    version = m.CharField(max_length=64)
    results = m.JSONField(default=dict)
    kind = m.CharField(max_length=12, default="light")

    class Meta:
        indexes = [m.Index(fields=["site", "-at"])]


class Finding(m.Model):
    site = m.ForeignKey(Site, on_delete=m.CASCADE)
    rule = m.CharField(max_length=32)
    state = m.CharField(max_length=20)
    before = m.JSONField(default=dict)
    after = m.JSONField(default=dict)
    first_at = m.DateTimeField(default=now)
    updated_at = m.DateTimeField(default=now)

    class Meta:
        constraints = [m.UniqueConstraint(fields=["site", "rule"], name="site_rule")]


class Runtime(m.Model):
    heartbeat = optional_time()
    warning = m.CharField(max_length=256, default="")
    warning_at = optional_time()
    halted = m.BooleanField(default=False)
    day = m.DateField(null=True)
    manuals = m.PositiveIntegerField(default=0)
    checks = m.PositiveIntegerField(default=0)
    check_day = m.DateField(null=True)
    cleaned_at = optional_time()
