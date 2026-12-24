"""Production settings for MobiLoop (Railway)."""
import os

import dj_database_url
from decouple import config

from .base import *  # noqa: F401,F403

DEBUG = False

DATABASE_URL = config("DATABASE_URL", default="")

if not DATABASE_URL:
    raise ValueError("DATABASE_URL is required in production")

DATABASES = {
    "default": dj_database_url.parse(
        DATABASE_URL,
        conn_max_age=600,
        ssl_require=True,
    )
}

# Cloudinary for uploaded media in production
CLOUDINARY_URL = config("CLOUDINARY_URL", default="")
if CLOUDINARY_URL:
    # Forgive common paste mistakes: spaces, quotes, or a leading "CLOUDINARY_URL="
    CLOUDINARY_URL = CLOUDINARY_URL.strip(" \"'").removeprefix("CLOUDINARY_URL=").strip(" \"'")
    if not CLOUDINARY_URL.startswith("cloudinary://"):
        # A bad value must not stop the app from starting; uploads fail and are logged instead
        print("WARNING: CLOUDINARY_URL must start with cloudinary:// - image uploads are disabled")
        CLOUDINARY_URL = "cloudinary://invalid:invalid@invalid"
    # The cloudinary library reads the environment variable itself
    os.environ["CLOUDINARY_URL"] = CLOUDINARY_URL

if CLOUDINARY_URL:
    INSTALLED_APPS = [*INSTALLED_APPS, "cloudinary_storage", "cloudinary"]
    STORAGES["default"] = {
        "BACKEND": "cloudinary_storage.storage.MediaCloudinaryStorage"
    }

# SMTP email in production


# Security hardening
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = config("SECURE_SSL_REDIRECT", default=True, cast=bool)
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
SECURE_HSTS_PRELOAD = True
SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"

# Use Redis cache in production if available
if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
        }
    }
