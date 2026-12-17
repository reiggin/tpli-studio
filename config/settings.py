"""Django settings for TPLI Studio, the project portal for The Plumb Line Interiors.

All deploy-specific values come from environment variables.
See .env.example for the full list.
"""
import os
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent.parent


def env_bool(name, default=False):
    return os.environ.get(name, str(default)).lower() in ("1", "true", "yes", "on")


DEBUG = env_bool("DJANGO_DEBUG", False)

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if DEBUG:
        SECRET_KEY = "dev-only-insecure-key"
    else:
        raise RuntimeError("Set DJANGO_SECRET_KEY in the environment.")

ALLOWED_HOSTS = [h.strip() for h in os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [o.strip() for o in os.environ.get("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "whitenoise.runserver_nostatic",
    "django.contrib.staticfiles",
    "studio",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "studio.sso.CloudflareAccessMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "studio.middleware.SessionTimeoutMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "studio.context.nav",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Database: Postgres when DATABASE_URL is set, SQLite otherwise (local dev and tests).
_db_url = os.environ.get("DATABASE_URL", "")
if _db_url.startswith("postgres"):
    u = urlparse(_db_url)
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": u.path.lstrip("/"),
            "USER": u.username,
            "PASSWORD": u.password,
            "HOST": u.hostname,
            "PORT": u.port or 5432,
        }
    }
else:
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "America/New_York"
USE_I18N = False
# One date format everywhere: MM/DD/YYYY.
FORMAT_MODULE_PATH = ["config.formats"]
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}
if DEBUG:
    STORAGES["staticfiles"] = {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

PASSWORD_RESET_TIMEOUT = 60 * 60 * 24 * 7  # invite links last 7 days
STUDIO_BASE_URL = os.environ.get("STUDIO_BASE_URL", "https://tplistudio.com").rstrip("/")
LOGIN_URL = "login"
LOGIN_REDIRECT_URL = "today"
LOGOUT_REDIRECT_URL = "login"

# Cloudflare Access sign-in. See studio/sso.py. Off unless both values are set.
CF_ACCESS_TEAM_DOMAIN = os.environ.get("CF_ACCESS_TEAM_DOMAIN", "").strip().lower()
CF_ACCESS_AUDS = [a.strip() for a in os.environ.get("CF_ACCESS_AUD", "").split(",") if a.strip()]
if CF_ACCESS_TEAM_DOMAIN and CF_ACCESS_AUDS:
    # Signing out of the portal must also sign out of Cloudflare. Otherwise the next page signs the person back in.
    LOGOUT_REDIRECT_URL = f"https://{CF_ACCESS_TEAM_DOMAIN}/cdn-cgi/access/logout"

# Security. Cloudflare Tunnel ends TLS at the edge, so trust its forwarded header.
if not DEBUG:
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
    SESSION_COOKIE_SECURE = env_bool("DJANGO_SECURE_COOKIES", True)
    CSRF_COOKIE_SECURE = env_bool("DJANGO_SECURE_COOKIES", True)
    SECURE_CONTENT_TYPE_NOSNIFF = True
    SECURE_HSTS_SECONDS = 60 * 60 * 24 * 365
    SECURE_HSTS_INCLUDE_SUBDOMAINS = False
CSRF_COOKIE_HTTPONLY = True  # the page sends the token in a header and in forms, not from the cookie
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"

# Sign-in time limits for the password login. Idle: signed out after this many minutes with no activity.
# Hard limit: signed out after this many hours, even if active.
SESSION_COOKIE_AGE = int(os.environ.get("STUDIO_IDLE_TIMEOUT_MINUTES", "480")) * 60
SESSION_SAVE_EVERY_REQUEST = True
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
STUDIO_SESSION_MAX_SECONDS = int(float(os.environ.get("STUDIO_SESSION_MAX_HOURS", "12")) * 3600)

FIRM_NAME = "The Plumb Line Interiors"

# Outgoing email for newsletters and announcements. Any SMTP service works (Amazon SES, Postmark, Brevo, Mailgun...).
# With no EMAIL_HOST, nothing can be sent; during development messages print to the console instead.
EMAIL_HOST = os.environ.get("EMAIL_HOST", "").strip()
EMAIL_PORT = int(os.environ.get("EMAIL_PORT", "587"))
EMAIL_HOST_USER = os.environ.get("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = os.environ.get("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", EMAIL_PORT == 587)
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL", EMAIL_PORT == 465)
EMAIL_TIMEOUT = 30
DEFAULT_FROM_EMAIL = os.environ.get("DEFAULT_FROM_EMAIL", "").strip()
if EMAIL_HOST:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
elif DEBUG:
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"
else:
    EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
# Most SMTP services cap how fast you may send. Stay under yours.
EMAIL_RATE_PER_MINUTE = max(1, int(os.environ.get("EMAIL_RATE_PER_MINUTE", "60")))
EMAIL_CONFIGURED = bool(EMAIL_HOST and DEFAULT_FROM_EMAIL) or (DEBUG and not EMAIL_HOST)
# Who runs unsubscribes. "studio" (default): Studio's own link, page and do-not-email list.
# "postmark": Postmark's unsubscribe link and headers (its default for Broadcast streams). Studio then copies
# Postmark's unsubscribes and bounces into its own list every 15 minutes, when the token and stream are set.
EMAIL_UNSUBSCRIBE = os.environ.get("EMAIL_UNSUBSCRIBE", "studio").strip().lower()
POSTMARK_SERVER_TOKEN = os.environ.get("POSTMARK_SERVER_TOKEN", "").strip()
POSTMARK_STREAM = os.environ.get("POSTMARK_STREAM", "broadcast").strip()
