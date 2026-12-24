"""Base Django settings for MobiLoop."""
from pathlib import Path

from celery.schedules import crontab
from decouple import Csv, config

BASE_DIR = Path(__file__).resolve().parent.parent.parent

SECRET_KEY = config("SECRET_KEY", default="dev-insecure-change-me-in-production")
DEBUG = config("DEBUG", default=False, cast=bool)
ALLOWED_HOSTS = config("ALLOWED_HOSTS", default="localhost,127.0.0.1", cast=Csv())
CSRF_TRUSTED_ORIGINS = config(
    "CSRF_TRUSTED_ORIGINS",
    default="http://localhost:8000,http://127.0.0.1:8000",
    cast=Csv(),
)

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party
    "rest_framework",
    "rest_framework.authtoken",
    "django_filters",
    # Local apps
    "apps.accounts.apps.AccountsConfig",
    "apps.devices.apps.DevicesConfig",
    "apps.loans.apps.LoansConfig",
    "apps.transfers.apps.TransfersConfig",
    "apps.dashboard.apps.DashboardConfig",
    "apps.notifications.apps.NotificationsConfig",
    "apps.ai_inspection.apps.AiInspectionConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.notifications.context_processors.unread_notifications",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# Print server errors (with tracebacks) to the console even when DEBUG is off
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "loggers": {"django.request": {"handlers": ["console"], "level": "ERROR"}},
}

# Custom User model (email login, no username)
AUTH_USER_MODEL = "accounts.User"

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "dashboard:home"
LOGOUT_REDIRECT_URL = "dashboard:landing"

# Sessions: 2-week expiry
SESSION_COOKIE_AGE = 60 * 60 * 24 * 14
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"

# Secret the site owner sets to allow creating admin accounts (12+ characters; empty disables it)
ADMIN_SIGNUP_CODE = config("ADMIN_SIGNUP_CODE", default="")

# Password validators (used only for superuser /admin/ login)
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

# Static & Media
STATIC_URL = "/static/"
STATICFILES_DIRS = [BASE_DIR / "static"]
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {"BACKEND": "whitenoise.storage.CompressedManifestStaticFilesStorage"},
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"



# Celery / Redis
REDIS_URL = config("REDIS_URL", default="redis://localhost:6379/0")
CELERY_BROKER_URL = REDIS_URL
CELERY_RESULT_BACKEND = REDIS_URL
CELERY_ACCEPT_CONTENT = ["json"]
CELERY_TASK_SERIALIZER = "json"
CELERY_RESULT_SERIALIZER = "json"
CELERY_TIMEZONE = TIME_ZONE

CELERY_BEAT_SCHEDULE = {
    "cleanup-expired-otps-daily": {
        "task": "apps.accounts.tasks.cleanup_expired_otps",
        "schedule": crontab(hour=2, minute=0),
    },
    "send-loan-reminders-daily": {
        "task": "apps.loans.tasks.send_loan_reminders",
        "schedule": crontab(hour=8, minute=0),
    },
    "expire-waiting-list-assignments-hourly": {
        "task": "apps.loans.tasks.expire_stale_waiting_assignments",
        "schedule": crontab(minute=15),
    },
    "expire-stale-transfers-hourly": {
        "task": "apps.transfers.tasks.expire_stale_transfers",
        "schedule": crontab(minute=30),
    },
}

# Django REST Framework
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "rest_framework.authentication.SessionAuthentication",
        "rest_framework.authentication.TokenAuthentication",
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        "rest_framework.permissions.IsAuthenticated",
    ],
    "DEFAULT_FILTER_BACKENDS": [
        "django_filters.rest_framework.DjangoFilterBackend",
        "rest_framework.filters.SearchFilter",
        "rest_framework.filters.OrderingFilter",
    ],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 20,
    "DEFAULT_THROTTLE_RATES": {
    },
}

# MobiLoop AI Inspection Settings
AI_RUN_ASYNC = config("AI_RUN_ASYNC", default=False, cast=bool)
AI_MIN_CONFIDENCE = config("AI_MIN_CONFIDENCE", default=0.6, cast=float)
AI_HIGH_CONFIDENCE_ALERT = config("AI_HIGH_CONFIDENCE_ALERT", default=0.75, cast=float)
AI_MODEL_PATH = config("AI_MODEL_PATH", default=str(BASE_DIR / "models_store" / "damage_model.onnx"))
AI_LABELS_PATH = config("AI_LABELS_PATH", default=str(BASE_DIR / "models_store" / "labels.json"))

# Upload validation
DEVICE_PHOTO_MAX_BYTES = 5 * 1024 * 1024  # 5 MB
DEVICE_PHOTO_MIN_WIDTH = 128
DEVICE_PHOTO_MIN_HEIGHT = 128
DEVICE_PHOTO_MAX_PER_EVENT = 5
DEVICE_MAX_TRANSFERS_BEFORE_REINSPECTION = 3
TRANSFER_EXPIRY_HOURS = 48
WAITLIST_CONFIRM_HOURS = 48

# Site base URL (used for QR code URLs and emails)
_PUBLIC_DOMAIN = config("RAILWAY_PUBLIC_DOMAIN", default="")
SITE_URL = config("SITE_URL", default=f"https://{_PUBLIC_DOMAIN}" if _PUBLIC_DOMAIN else "http://localhost:8000")

# Private docs folder (kept outside public static/media serving in prod)
PRIVATE_DOCS_ROOT = BASE_DIR / "private_media"
