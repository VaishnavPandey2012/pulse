"""Safe defaults for a private installation. The desktop application does not import Django."""

import os
import secrets
from pathlib import Path

BASE = Path(__file__).resolve().parent
HOME = Path(os.environ.get("PULSE_V2_HOME", BASE.parent / ".pulse-v2")).resolve()
HOME.mkdir(mode=0o700, parents=True, exist_ok=True)
key_file = HOME / "secret"
if not key_file.exists():
    try:
        with open(os.open(key_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as fp:
            fp.write(secrets.token_urlsafe(64))
    except FileExistsError:
        pass
SECRET_KEY = key_file.read_text().strip()
if len(SECRET_KEY) < 50:
    raise RuntimeError("Invalid application secret")
if os.getenv("PULSE_V2_BUDGET", "0") != "0" or os.getenv("PULSE_V2_PROVIDER", "local") != "local":
    raise RuntimeError("Only a zero-budget local runner is supported.")
HOST = os.getenv("PULSE_V2_HTTPS_HOST", "")
ALLOWED_HOSTS = [HOST] if HOST else ["127.0.0.1", "localhost", "[::1]"]
DEBUG = False
SESSION_COOKIE_NAME = "pulse2_session"
CSRF_COOKIE_NAME = "pulse2_csrf"
CSRF_COOKIE_SECURE = SESSION_COOKIE_SECURE = bool(HOST)
CSRF_COOKIE_SAMESITE = SESSION_COOKIE_SAMESITE = "Strict"
SESSION_COOKIE_AGE = 86400
CSRF_COOKIE_HTTPONLY = SESSION_COOKIE_HTTPONLY = True
SECURE_SSL_REDIRECT = bool(HOST)
SECURE_HSTS_SECONDS = 3600 if HOST else 0
# Browsers can send Origin: null on form POST with no-referrer. Preserve
# same-origin CSRF validation while suppressing cross-origin referrers.
SECURE_REFERRER_POLICY = "same-origin"
LOGIN_URL = "/login/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "monitor",
]
MIDDLEWARE = [
    "monitor.middleware.Headers",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
WHITENOISE_ROOT = None
WHITENOISE_ALLOW_ALL_ORIGINS = False
STATIC_URL = "/static/"
STATIC_ROOT = BASE / "static"
ROOT_URLCONF = "monitor.urls"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "monitor.views.source_context",
            ]
        },
    }
]
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": HOME / "v2.sqlite3",
        "TEST": {"NAME": str(HOME / f"test-{os.getpid()}.sqlite3")},
        "OPTIONS": {
            "timeout": 15,
            "transaction_mode": "IMMEDIATE",
            "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;",
        },
    }
}
TIME_ZONE = "UTC"
USE_TZ = True
DATA_UPLOAD_MAX_MEMORY_SIZE = FILE_UPLOAD_MAX_MEMORY_SIZE = 2097152
DATA_UPLOAD_MAX_NUMBER_FILES = 1
DATA_UPLOAD_MAX_NUMBER_FIELDS = 24
PASSWORD_HASHERS = ["django.contrib.auth.hashers.PBKDF2PasswordHasher"]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation." + name}
    for name in (
        "CommonPasswordValidator",
        "NumericPasswordValidator",
        "UserAttributeSimilarityValidator",
    )
]
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"null": {"class": "logging.NullHandler"}},
    "loggers": {
        "django.request": {"handlers": ["null"], "propagate": False},
        "django.security": {"handlers": ["null"], "propagate": False},
    },
}


def limit(name, default):
    value = int(os.getenv("PULSE_V2_" + name, default))
    if value < 1:
        raise RuntimeError(f"{name} must be positive")
    return value


INTERVAL = limit("INTERVAL", 900)
AUDIT_INTERVAL = limit("AUDIT_INTERVAL", 86400)
PROOF_INTERVAL = limit("PROOF_INTERVAL", 604800)
RETENTION_DAYS = limit("RETENTION_DAYS", 7)
MANUAL_CAP = limit("MANUAL_CAP", 100)
CHECK_CAP = limit("CHECK_CAP", 7500)
SITE_LIMIT = limit("SITE_LIMIT", 2)
CAPACITY = limit("CAPACITY", 50)
ACCOUNT_CAP = limit("ACCOUNT_CAP", 100)
AUDITS_ENABLED = os.getenv("PULSE_V2_AUDITS", "yes") == "yes"
REGISTRATION = os.getenv("PULSE_V2_SIGNUPS", "no" if HOST else "yes") == "yes"
