import os
import secrets
from pathlib import Path

from cryptography.fernet import Fernet

BASE_DIR = Path(__file__).resolve().parent.parent
DIST = BASE_DIR / "web" / "dist"
LOCAL = BASE_DIR / ".local"
if os.getenv("RELAY_ENV", "development") not in ("development", "production"):
    raise RuntimeError("Invalid RELAY_ENV")
PRODUCTION = os.getenv("RELAY_ENV", "development") == "production"
DESKTOP_DIR = None
if (
    not PRODUCTION
    and os.getenv("RELAY_DESKTOP_DIR")
    and os.getenv("RELAY_OLLAMA_URL") in {"http://127.0.0.1:11434/v1", "http://127.0.0.1:11435/v1"}
):
    DESKTOP_DIR = Path(os.environ["RELAY_DESKTOP_DIR"])
LITE = (
    bool(DESKTOP_DIR)
    and os.getenv("RELAY_LITE") == "1"
    and os.getenv("RELAY_OLLAMA_URL") == "http://127.0.0.1:11435/v1"
)
DEBUG = False


def secret(name: str) -> str:
    if value := os.getenv(name):
        return value
    if PRODUCTION:
        raise RuntimeError(f"{name} required")
    LOCAL.mkdir(mode=0o700, exist_ok=True)
    path = LOCAL / name
    if not path.exists():
        with path.open("x", encoding="ascii") as f:
            path.chmod(0o600)
            f.write(Fernet.generate_key().decode() if name == "VAULT_KEY" else secrets.token_urlsafe(64))
    return path.read_text(encoding="ascii").strip()


SECRET_KEY = secret("DJANGO_SECRET_KEY")
VAULT = Fernet(secret("VAULT_KEY"))
ALLOWED_HOSTS = os.getenv("ALLOWED_HOSTS", "" if PRODUCTION else "localhost,127.0.0.1,[::1]").split(",")
if PRODUCTION and (not ALLOWED_HOSTS[0] or "*" in ALLOWED_HOSTS):
    raise RuntimeError("Set explicit ALLOWED_HOSTS")
REGISTRATION = os.getenv("ALLOW_REGISTRATION", "0" if PRODUCTION else "1") == "1"
SECURE_SSL_REDIRECT = PRODUCTION
SECURE_HSTS_SECONDS = 31536000 if PRODUCTION else 0
SECURE_HSTS_INCLUDE_SUBDOMAINS = PRODUCTION
SECURE_HSTS_PRELOAD = PRODUCTION and os.getenv("HSTS_PRELOAD") == "1"
if os.getenv("TRUST_TLS_PROXY") == "1":
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = PRODUCTION
SESSION_COOKIE_HTTPONLY = CSRF_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = CSRF_COOKIE_SAMESITE = "Strict"
SESSION_COOKIE_AGE = 43200
SECURE_REFERRER_POLICY = "same-origin"
DATA_UPLOAD_MAX_MEMORY_SIZE = 2_200_000
DATA_UPLOAD_MAX_NUMBER_FILES = 1
DATA_UPLOAD_MAX_NUMBER_FIELDS = 20
CSRF_FAILURE_VIEW = "agent.api.csrf_error"
ROOT_URLCONF = "relay.urls"
INSTALLED_APPS = [
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "agent",
]
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation." + validator}
    for validator in (
        "UserAttributeSimilarityValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]
TIME_ZONE = "UTC"
USE_TZ = True
APPEND_SLASH = False
DATABASES: dict = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.getenv("SQLITE_PATH", str(LOCAL / "relay.sqlite3")),
        "OPTIONS": {
            "transaction_mode": "IMMEDIATE",
            "timeout": 10,
            "init_command": "PRAGMA journal_mode=WAL;",
        },
    }
}
if os.getenv("PGHOST"):
    if not PRODUCTION:
        # Browsers share cookies across ports. Keep the two native workspaces independent.
        SESSION_COOKIE_NAME = "relay_pg_session"
        CSRF_COOKIE_NAME = "relay_pg_csrf"
    DATABASES["default"] = {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": os.environ["PGDATABASE"],
        "USER": os.environ["PGUSER"],
        "PASSWORD": os.environ["PGPASSWORD"],
        "HOST": os.environ["PGHOST"],
        "PORT": os.getenv("PGPORT", "5432"),
        "OPTIONS": {"pool": {"min_size": 1, "max_size": 15, "timeout": 10}},
    }
elif PRODUCTION:
    raise RuntimeError("Configure PostgreSQL for production")
else:
    LOCAL.mkdir(mode=0o700, exist_ok=True)

# Do not emit request bodies, credentials, paths or third-party exception text.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "console": {"class": "logging.StreamHandler"},
        "null": {"class": "logging.NullHandler"},
    },
    "root": {"handlers": ["null"]},
    "loggers": {
        "relay": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "django": {"handlers": ["null"], "propagate": False},
        "django.server": {"handlers": ["null"], "propagate": False},
    },
}
