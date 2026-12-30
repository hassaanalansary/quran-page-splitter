import sys
from pathlib import Path
from typing import Any

import environ
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DEBUG=(bool, False),
    ALLOWED_HOSTS=(list, []),
    CORS_ALLOWED_ORIGINS=(list, []),
    CSRF_TRUSTED_ORIGINS=(list, []),
    EMAIL_PORT=(int, 587),
    EMAIL_USE_TLS=(bool, True),
)
environ.Env.read_env(BASE_DIR / ".env")


# No fallback on purpose: booting a public deployment with a key that is
# published in this repo's history would silently forge every session cookie.
# Copy .env.dist to .env and generate one (the file shows how).
SECRET_KEY = env("SECRET_KEY")

DEBUG = env("DEBUG")

ALLOWED_HOSTS = env("ALLOWED_HOSTS")


INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # allauth requires the sites framework.
    "django.contrib.sites",
    "corsheaders",
    # Accounts must be installed before anything that references the user model.
    "accounts",
    "allauth",
    "allauth.account",
    "allauth.socialaccount",
    "allauth.socialaccount.providers.google",
    # Exposes allauth's flows as JSON under /_allauth/ so the React SPA can drive
    # them; HEADLESS_ONLY below turns off allauth's own HTML views entirely.
    "allauth.headless",
    # Quranic reference data (suras, qiraat, the word list and the aya maps).
    # Before "api", which holds foreign keys into it.
    "quran",
    "api",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    # WhiteNoise is inserted here when DEBUG is off: see STATIC_ROOT below.
    # Compress responses (the review-data payload is large); browsers send
    # Accept-Encoding: gzip and decompress transparently.
    "django.middleware.gzip.GZipMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    # Activates the request language from the Accept-Language header (sent by the
    # SPA with the chosen UI language) so API error messages can be localized.
    # Must sit after SessionMiddleware and before CommonMiddleware.
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Lets Django Ninja read uploaded files on PUT/PATCH (not just POST).
    "ninja.compatibility.files.fix_request_files_middleware",
    # Must come after AuthenticationMiddleware.
    "allauth.account.middleware.AccountMiddleware",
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
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"


# Postgres in any real deployment; the sqlite default keeps a bare checkout
# runnable. SQLite serializes writes, so it cannot serve concurrent users while
# a processing run is committing a transaction per page.
DATABASES = {"default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}")}


# allauth's brute-force rate limits (login_failed 10/m/ip + 5/300s/key, signup
# 20/m/ip, and so on) are counted in the cache. The LocMemCache default is
# per-process and cleared on restart, so under several workers an attacker gets
# one bucket per worker. Point CACHE_URL at Redis (or a DB cache table) in any
# deployment that runs more than one process.
CACHES = {"default": env.cache("CACHE_URL", default="locmemcache://")}


AUTH_USER_MODEL = "accounts.User"

AUTHENTICATION_BACKENDS = [
    # Kept so the Django admin login and `manage.py` still work.
    "django.contrib.auth.backends.ModelBackend",
    "allauth.account.auth_backends.AuthenticationBackend",
]

SITE_ID = 1


AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]

# --- Authentication (django-allauth, headless) ---------------------------
# The SPA drives allauth over JSON at /_allauth/browser/v1/*; allauth renders no
# HTML of its own. Auth rides on Django's session cookie rather than a token
# because the app loads page images with <img src> and downloads lines.zip with
# <a download>, neither of which can carry an Authorization header.
HEADLESS_ONLY = True

#: Only the browser (cookie) client. The token-based "app" client would also be
#: mounted by default; it is off because nothing here uses it.
HEADLESS_CLIENTS = ("browser",)

#: Where allauth's emailed links land. These are React routes — see
#: frontend/src/routes/auth.*.tsx — which read the key and POST it back.
HEADLESS_FRONTEND_URLS = {
    "account_confirm_email": "/auth/verify-email/{key}",
    "account_reset_password": "/auth/forgot",
    "account_reset_password_from_key": "/auth/reset/{key}",
    "account_signup": "/auth/signup",
    "socialaccount_login_error": "/auth/login",
}

#: Serves allauth's own OpenAPI spec at /_allauth/openapi.html in dev, which is
#: the authoritative reference for the flow protocol (it is version-specific).
HEADLESS_SERVE_SPECIFICATION = DEBUG

# accounts.User has no username column. Without this, allauth defaults the
# setting to "username" and every flow that populates one — social sign-up and
# ordinary email sign-up alike — dies with
# FieldDoesNotExist: User has no field named 'username'.
ACCOUNT_USER_MODEL_USERNAME_FIELD = None

ACCOUNT_LOGIN_METHODS = {"email"}
# No "password2": the headless signup endpoint takes a single `password` field
# (allauth/headless/account/inputs.py), and the SPA does its own confirm-password
# check before posting.
ACCOUNT_SIGNUP_FIELDS = ["email*", "password1*"]
ACCOUNT_EMAIL_VERIFICATION = "optional"
ACCOUNT_UNIQUE_EMAIL = True
ACCOUNT_PREVENT_ENUMERATION = True
#: Otherwise allauth's `display` field falls back to str(user) — the address.
ACCOUNT_USER_DISPLAY = "accounts.utils.user_display"

SOCIALACCOUNT_PROVIDERS = {
    "google": {
        "APP": {
            "client_id": env("GOOGLE_CLIENT_ID", default=""),
            "secret": env("GOOGLE_CLIENT_SECRET", default=""),
            "key": "",
        },
        "SCOPE": ["profile", "email"],
        "AUTH_PARAMS": {"access_type": "online"},
        # Google has already verified the address, so don't re-verify by email.
        "EMAIL_AUTHENTICATION": True,
        "VERIFIED_EMAIL": True,
    }
}

# --- Email ---------------------------------------------------------------
# Console in dev, so verification and password-reset links print to the terminal
# and both flows are testable without an SMTP account.
if env("EMAIL_HOST", default=""):
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
    EMAIL_HOST = env("EMAIL_HOST")
    EMAIL_PORT = env("EMAIL_PORT")
    EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="")
    EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default="")
    EMAIL_USE_TLS = env("EMAIL_USE_TLS")
else:
    # Not Django's console backend: that one prints raw MIME, and quoted-printable
    # soft-wrapping splits every verification link across two lines with a
    # trailing "=". See config/email.py.
    EMAIL_BACKEND = "config.email.ReadableConsoleEmailBackend"

DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="no-reply@localhost")


# --- Cross-origin and cookies --------------------------------------------
# Production serves the SPA and the API from one origin, and dev goes through
# the Vite proxy, so this list is normally empty. It must not be "*": browsers
# reject a wildcard origin on credentialed requests, which every API call now is.
CORS_ALLOWED_ORIGINS = env("CORS_ALLOWED_ORIGINS")
CORS_ALLOW_CREDENTIALS = True
CSRF_TRUSTED_ORIGINS = env("CSRF_TRUSTED_ORIGINS")

if DEBUG:
    # The Vite dev server, and Django's own port. Belt and braces: the dev proxy
    # is configured with changeOrigin=false so Host and Origin already agree,
    # but anyone who flips that (Vite's own default is true) would otherwise get
    # an opaque 403 on every write. Never added when DEBUG is off.
    _dev_origins = [
        "http://localhost:5173",
        "http://127.0.0.1:5173",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ]
    CORS_ALLOWED_ORIGINS = list(dict.fromkeys([*CORS_ALLOWED_ORIGINS, *_dev_origins]))
    CSRF_TRUSTED_ORIGINS = list(dict.fromkeys([*CSRF_TRUSTED_ORIGINS, *_dev_origins]))

# HTTPS-only hardening, off in dev so localhost still works over http.
SESSION_COOKIE_SECURE = not DEBUG
CSRF_COOKIE_SECURE = not DEBUG
# Separately overridable: behind a TLS-terminating proxy Django sees plain HTTP
# and would redirect forever. Set SECURE_SSL_REDIRECT=False there and let the
# proxy handle it, and set TRUST_PROXY_SSL_HEADER=True so that Django knows.
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=not DEBUG)
# Behind a proxy that terminates TLS, the proxy says whether the browser's request
# was HTTPS in X-Forwarded-Proto. Django needs to know: allauth builds the links
# in its emails and the OAuth callback address from it. Turn this on ONLY behind a
# proxy that sets the header itself (Traefik does), because a client that could
# send it directly could claim HTTPS on a plain request.
if env.bool("TRUST_PROXY_SSL_HEADER", default=False):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_HSTS_SECONDS = 0 if DEBUG else 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = not DEBUG
SECURE_HSTS_PRELOAD = not DEBUG
SECURE_CONTENT_TYPE_NOSNIFF = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
# The SPA reads this cookie to set the X-CSRFToken header, so it must not be
# HttpOnly (see frontend/src/lib/api/http.ts).
CSRF_COOKIE_HTTPONLY = False

# --- Jobs ----------------------------------------------------------------
# A processing run is a job: a ProcessJob row that something runs outside the
# request. See api/services/jobs/__init__.py for the flow.

#: Who runs a job (api/services/jobs/dispatch.py):
#:   celery   a Celery worker. Needs Redis and a running worker. The run survives
#:            a restart of the web process. The compose files set this.
#:   thread   a thread of the web process. No extra service: the default, so a
#:            bare checkout runs without Redis.
#:   inline   the request itself. For the tests and the debug commands.
JOB_RUNNER = env("JOB_RUNNER", default="thread")

#: Who runs the long ones: detection, the calibration batch and the export. "container"
#: gives each its own Cloudflare Container (see "Jobs in containers" below). Empty means
#: JOB_RUNNER, and is also the way back from containers.
LONG_JOB_RUNNER = env("LONG_JOB_RUNNER", default="")

# Run every job inside its request, whatever JOB_RUNNER says. Off in real use: the
# point of a job is that the request returns at once. Tests turn it on, so that a
# POST has settled before it returns and nothing depends on a second thread seeing
# the first one's rows.
PROCESS_JOBS_INLINE = False

# The engines are CPU-bound OpenCV work, so these three are about protecting the
# box rather than the database. Without them ten people pressing Process at once
# means ten heavy runs competing, and everyone's run crawls. See
# api/services/jobs/admission.py. A limit set to 0 is switched off.

#: Jobs running at once. It is also the Celery worker's --concurrency (the start
#: scripts under compose/ read it), so a job over this number waits in the queue.
#: Where nothing can wait (JOB_RUNNER thread or inline) such a job is refused, 429.
JOB_WORKER_SLOTS = env.int("JOB_WORKER_SLOTS", default=2)
#: Jobs one user may have queued or running. One more is refused, 429.
MAX_ACTIVE_JOBS_PER_USER = env.int("MAX_ACTIVE_JOBS_PER_USER", default=1)
#: Jobs that may wait in the queue. One more is refused, 429 "the queue is full".
MAX_QUEUED_JOBS = env.int("MAX_QUEUED_JOBS", default=20)
#: Export jobs one user may have queued or running. Counted apart from the limit above,
#: so an export never stops its user from processing pages.
MAX_ACTIVE_EXPORTS_PER_USER = env.int("MAX_ACTIVE_EXPORTS_PER_USER", default=2)
#: Exports that gallery visitors may have queued or running, all of them together. Here
#: **0 means none**: visitors then only download the copies there are. It is the
#: default, because an export takes minutes of a CPU core and anyone can ask for one.
MAX_VISITOR_EXPORTS = env.int("MAX_VISITOR_EXPORTS", default=0)

#: How long a running job may go without a heartbeat before another process may
#: declare its worker dead. Must comfortably exceed the slowest single page, since
#: the worker only reports between pages. Too low, and a live run is marked
#: interrupted out from under itself.
JOB_HEARTBEAT_TIMEOUT_SECONDS = env.int("JOB_HEARTBEAT_TIMEOUT_SECONDS", default=300)

#: How long a queued job may wait, while a worker slot stands free, before it is
#: declared dead: no worker is listening, or its message was lost. A job that
#: waits behind running jobs is never affected.
JOB_QUEUE_TIMEOUT_SECONDS = env.int("JOB_QUEUE_TIMEOUT_SECONDS", default=600)

# --- Jobs in containers --------------------------------------------------
# Used only when LONG_JOB_RUNNER or PAGE_DRAWING_RUNNER is "container". The plan is in
# docs/containers-migration-plan.md, the code in api/services/jobs/container_*.py and
# jobs-worker/.
# These jobs are counted apart from this server's: they take none of its cores, but each
# one costs money. A limit set to 0 is switched off.

#: Containers running at once, all users together. One more job is refused, 429.
CONTAINER_JOB_SLOTS = env.int("CONTAINER_JOB_SLOTS", default=20)
#: Jobs one user may have in containers. Exports are not counted: they have the limits above.
MAX_CONTAINER_JOBS_PER_USER = env.int("MAX_CONTAINER_JOBS_PER_USER", default=5)

#: Who draws the pages of a new PDF. "container" gives each PDF its own small container.
#: Empty: whoever runs the short jobs (JOB_RUNNER). The page images must be in R2 for it.
PAGE_DRAWING_RUNNER = env("PAGE_DRAWING_RUNNER", default="")

#: How long a container may take to start. After that Celery takes its job, or its drawing.
CONTAINER_START_TIMEOUT_SECONDS = env.int("CONTAINER_START_TIMEOUT_SECONDS", default=30)

#: How long a container may do nothing before it is stopped: it costs money until then. The
#: slowest page must fit into it, and with the minute between two looks it must stay under
#: JOB_HEARTBEAT_TIMEOUT_SECONDS.
CONTAINER_SILENCE_TIMEOUT_SECONDS = env.int("CONTAINER_SILENCE_TIMEOUT_SECONDS", default=180)

#: The Cloudflare Worker that starts the containers, such as https://….workers.dev, and
#: the token between the two. This server shows it to the Worker, and the Worker shows it
#: here (api/views/containers.py), where an empty one lets nobody in.
JOBS_WORKER_URL = env("JOBS_WORKER_URL", default="").rstrip("/")
JOBS_WORKER_TOKEN = env("JOBS_WORKER_TOKEN", default="")


# --- Celery --------------------------------------------------------------
# Used only when JOB_RUNNER is "celery". config/celery.py reads every CELERY_…
# name below.
CELERY_BROKER_URL = env("CELERY_BROKER_URL", default="redis://localhost:6379/0")
# The job's row is the result, so there is no result backend.
CELERY_TASK_IGNORE_RESULT = True
# A message is acknowledged when its job starts, not when it ends. With Redis, an
# unacknowledged task that runs for over an hour is delivered again, and a
# whole-mushaf run takes longer than that.
CELERY_TASK_ACKS_LATE = False
# A busy worker child must not hold back jobs that another child could start.
CELERY_WORKER_PREFETCH_MULTIPLIER = 1
# Celery would otherwise replace the handlers of LOGGING below with its own.
CELERY_WORKER_HIJACK_ROOT_LOGGER = False
# A message is a job id. Nothing else is ever accepted.
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
# A worker that starts before Redis is up keeps trying, and does not exit.
CELERY_BROKER_CONNECTION_RETRY_ON_STARTUP = True
# A request that cannot reach Redis gives up on each attempt after 5 seconds, and
# answers 503. Without this it would wait for the system's own connect timeout.
CELERY_BROKER_TRANSPORT_OPTIONS = {"socket_connect_timeout": 5}


LANGUAGE_CODE = "en-us"

# Languages the API localizes error messages into (see api/i18n.py). Constrains
# LocaleMiddleware's Accept-Language negotiation to these.
LANGUAGES = [
    ("en", "English"),
    ("ar", "Arabic"),
]

TIME_ZONE = "UTC"

USE_I18N = True

USE_TZ = True


STATIC_URL = "static/"
# Where `collectstatic` gathers the admin's CSS and JavaScript. With DEBUG on,
# runserver serves static files itself. With DEBUG off nothing did, and the admin
# had no CSS: WhiteNoise now serves this folder from inside Django, compressed.
# The production start script runs `collectstatic` (compose/production/django/start).
STATIC_ROOT = BASE_DIR / "staticfiles"
# The two places a file can live in (config/storages). Everywhere, saving a file under a
# name that is already taken replaces it: Django's own default would keep the old file and
# store the new one beside it as "line-03_AbC1234.png". The URLs of files saved over this
# way carry a version, so a browser never shows the copy it kept from before
# (api/services/media_urls.py).
STORAGES: dict[str, dict[str, Any]] = {
    "disk": {"BACKEND": "config.storages.disk.DiskStorage", "OPTIONS": {"allow_overwrite": True}},
    "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
}
# The bucket is public: a file's link is all it takes to download it, as with everything
# under /media/. A test run never touches the real bucket, whatever the environment says.
R2_BUCKET_NAME = env("R2_BUCKET_NAME", default="") if "test" not in sys.argv else ""
if R2_BUCKET_NAME:
    from botocore.config import Config

    STORAGES["r2"] = {
        "BACKEND": "config.storages.r2.R2Storage",
        "OPTIONS": {
            "bucket_name": R2_BUCKET_NAME,
            "endpoint_url": env("R2_ENDPOINT_URL"),
            "access_key": env("R2_ACCESS_KEY_ID"),
            "secret_key": env("R2_SECRET_ACCESS_KEY"),
            "region_name": "auto",
            # Links go to the bucket's own domain, unsigned: they never expire.
            "custom_domain": env("R2_PUBLIC_DOMAIN"),
            "querystring_auth": False,
            # Browsers and Cloudflare keep a file for 30 days without asking again. Right
            # for every file: one that is saved over gets a new version in its URL.
            "object_parameters": {"CacheControl": "public, max-age=2592000, immutable"},
            "client_config": Config(
                signature_version="s3v4",
                # New versions of boto3 add checksums that only Amazon's own S3 needs.
                request_checksum_calculation="when_required",
                response_checksum_validation="when_required",
                # As many as the threads that read files side by side, and some for the rest.
                max_pool_connections=32,
                retries={"mode": "standard", "max_attempts": 5},
            ),
        },
    }

#: Where the app keeps its files: PDFs, page images, covers, templates, line images and
#: word snapshots. On: in the R2 bucket. Off: in the media folder. Before it is turned on,
#: `manage.py copy_files --to r2` takes the files there; `--to disk` is the way back.
FILES_IN_R2 = env.bool("FILES_IN_R2", default=False) and "test" not in sys.argv
if FILES_IN_R2 and not R2_BUCKET_NAME:
    raise ImproperlyConfigured("FILES_IN_R2 needs R2_BUCKET_NAME and the other R2_... settings.")
STORAGES["default"] = STORAGES["r2" if FILES_IN_R2 else "disk"]
#: Finished export copies (api.models.MushafExport) are the biggest files, so they go to
#: the bucket whenever there is one.
STORAGES["exports"] = STORAGES["r2" if R2_BUCKET_NAME else "disk"]

#: Keep the image of each PDF page once it is drawn, for everyone who uses the same PDF
#: (api/services/page_images). At a few MB a page that is a lot for a server's disk, so by
#: default they are kept only when the files are in the bucket. Off: every use draws the
#: page again, which takes the server about half a second.
KEEP_PAGE_IMAGES = env.bool("KEEP_PAGE_IMAGES", default=FILES_IN_R2) and "test" not in sys.argv

#: Browsers send a new PDF straight to the bucket, and this server only signs the links and
#: checks the result (api/services/pdf_uploads). Off: the PDF comes through this server.
UPLOAD_PDFS_STRAIGHT_TO_R2 = env.bool("UPLOAD_PDFS_STRAIGHT_TO_R2", default=FILES_IN_R2) and FILES_IN_R2
#: The browser holds the whole file in memory for a moment, to compute its hash.
MAX_PDF_MB = env.int("MAX_PDF_MB", default=1024)

#: Files of the bucket that this machine is working with: the PDFs it draws from, the word
#: snapshots it compares. Unused while the files are on the disk already
#: (api/services/files/local_copies.py).
LOCAL_COPIES_DIR = BASE_DIR / "local_copies"
#: A copy that nothing has read for this many days is deleted.
LOCAL_COPY_DAYS = env.int("LOCAL_COPY_DAYS", default=7)

if not DEBUG:
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")
    STORAGES["staticfiles"] = {"BACKEND": "whitenoise.storage.CompressedStaticFilesStorage"}

MEDIA_URL = "media/"
MEDIA_ROOT = BASE_DIR / "media"

# --- Logging -------------------------------------------------------------
# Console (INFO, minus the engine trace) for the dev server + a rotating file
# (DEBUG) with everything. The processing pipeline additionally attaches a
# per-run file handler for that run's own log (see services/processing.py),
# which is what the in-app log viewer tails.
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(parents=True, exist_ok=True)

#: The name of this process's own log file under LOG_DIR. The web process and the
#: Celery worker each write and rotate their own: the worker's compose service sets
#: LOG_FILE=worker.log. Run logs under LOG_DIR/runs are separate, one file per run.
LOG_FILE = env("LOG_FILE", default="quran.log")

#: Per-run log files kept under ``LOG_DIR/runs``; the oldest beyond this are
#: deleted when a new run starts. A run whose log has been pruned still lists
#: normally — fetching it just 404s.
RUN_LOG_RETENTION = 30

#: Put a run's log in the file storage when the run ends, because this machine is gone soon
#: (api/services/stored_run_logs.py). The start script of a job's container sets it.
STORE_RUN_LOGS = env.bool("STORE_RUN_LOGS", default=False)

#: Detail level of a run's own log file. DEBUG is the whole trace, including the
#: per-component evidence behind every role the word engine argued about — which
#: is the level at which a single wrong cut can actually be diagnosed, and the
#: reason it is the default.
#:
#: It is not free. Measured, the word engine's DEBUG trace runs to roughly 17 KB
#: per mushaf line, so a sura is a few MB and al-Baqara around 17; detection's is
#: an order smaller. Multiply by ``RUN_LOG_RETENTION``. Set this to INFO on a box
#: where that matters: the phase headings, every line's verdict and every reason
#: survive — only the per-component and per-word evidence goes.
RUN_LOG_LEVEL = env("RUN_LOG_LEVEL", default="DEBUG")

#: Above this many lines, a word run keeps a summary instead of the full evidence:
#: its log drops to INFO and its JSON report keeps every line's verdict without the
#: per-word boxes. At 17 KB a line, a whole mushaf (~9,000 lines) would otherwise
#: write a log of well over 100 MB — thirty of them under ``RUN_LOG_RETENTION`` —
#: and a report the worker has to hold in memory before it can serialise it.
#:
#: 1500 is a little over the longest sura, so the spans people actually debug keep
#: everything and only genuinely long runs give it up. Set to 0 to never summarise.
WORD_RUN_FULL_DETAIL_LINES = env.int("WORD_RUN_FULL_DETAIL_LINES", default=1500)

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "detailed": {"format": "{asctime}  {name:<26}  {levelname:<7}  {message}", "style": "{"},
        "console": {"format": "{levelname:<7} {name}: {message}", "style": "{"},
    },
    "filters": {
        "quiet_engine_trace": {"()": "config.logging_filters.QuietEngineTrace"},
    },
    "handlers": {
        "console": {
            "class": "logging.StreamHandler",
            "level": "INFO",
            "formatter": "console",
            "filters": ["quiet_engine_trace"],
        },
        # The engine trace is filtered out of this file for the same reason it is
        # filtered off the console, and with more at stake: the word engine emits
        # roughly 17 KB per mushaf line, so one sura would fill this 5 MB file
        # several times over and a whole-mushaf run would roll it thirty times —
        # duplicating, badly, a trace that already has its own per-run file with
        # its own retention. Warnings and errors still land here.
        "file": {
            "class": "config.logging_handlers.SharedRotatingFileHandler",
            "filename": str(LOG_DIR / LOG_FILE),
            "maxBytes": 5 * 1024 * 1024,
            "backupCount": 3,
            "encoding": "utf-8",
            "level": "DEBUG",
            "formatter": "detailed",
            "filters": ["quiet_engine_trace"],
        },
    },
    "root": {"handlers": ["console", "file"], "level": "INFO"},
    "loggers": {
        "core": {"level": "DEBUG", "propagate": True},
        "api": {"level": "INFO", "propagate": True},
    },
}

# The test runner used to skip api's migrations (MIGRATION_MODULES = {"api": None})
# and build its schema straight from the models, which was a little faster.
#
# That cannot work now that `api` models reference `accounts.User`. `migrate`
# creates tables for *unmigrated* apps before it runs anybody's migrations, so
# `api` would be built before `accounts` had made `app_user` — and PostgreSQL,
# unlike SQLite, refuses a REFERENCES to a table that does not exist yet.
#
# Letting the migrations run costs a few seconds per test session and buys real
# coverage of them: exactly the check that would have caught 0006's
# SQLite-only SQL before it blocked the PostgreSQL cutover.
