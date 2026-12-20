import os
from pathlib import Path

from app.core.config import SECRET_KEY
from app.core.datastore import DATA_ROOT

BASE_DIR = Path(__file__).parent
ROOT_URLCONF = "app.legacy_portal.urls"
INSTALLED_APPS = ["app.legacy_portal"]
MIDDLEWARE = [
    "app.legacy_portal.middleware.WorkspaceMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
]
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": DATA_ROOT / "portal.db"}}
DEFAULT_AUTO_FIELD = "django.db.models.AutoField"
MEDIA_ROOT = DATA_ROOT / "portal-media"
MEDIA_URL = "/legacy/media/"
TEMPLATES = [{
    "BACKEND": "django.template.backends.django.DjangoTemplates",
    "DIRS": [BASE_DIR / "templates"],
    "APP_DIRS": True,
    "OPTIONS": {"libraries": {"fmt": "app.legacy_portal.templatetags.fmt"}},
}]
USE_TZ = True
SESSION_COOKIE_SECURE = False
DEBUG = False
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]


def _apply_portal_configuration(configuration):
    global DEBUG, ALLOWED_HOSTS
    DEBUG = True
    ALLOWED_HOSTS = ["*"]
    return configuration.get("NIMBUS_PORTAL_THEME", "default")


def _load_portal_configuration(configuration):
    return _apply_portal_configuration(configuration)


PORTAL_THEME = _load_portal_configuration(os.environ)
CSRF_COOKIE_HTTPONLY = True
CSRF_COOKIE_SAMESITE = "Strict"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
X_FRAME_OPTIONS = "DENY"
SESSION_COOKIE_HTTPONLY = True
DEBUG_PROPAGATE_EXCEPTIONS = False
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
CSRF_USE_SESSIONS = False
CSRF_FAILURE_VIEW = "django.views.csrf.csrf_failure"
LANGUAGE_CODE = "en-us"
CSRF_COOKIE_SECURE = True
