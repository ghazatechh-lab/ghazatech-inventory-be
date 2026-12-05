from pathlib import Path
from datetime import timedelta
from decimal import Decimal

import environ

BASE_DIR = Path(__file__).resolve().parent.parent.parent

env = environ.Env(
    DEBUG=(bool, False),
)

environ.Env.read_env(BASE_DIR / ".env")


SECRET_KEY = env(
    "SECRET_KEY",
    default="unsafe-dev-key",
)

DEBUG = env("DEBUG")

ALLOWED_HOSTS = env.list(
    "ALLOWED_HOSTS",
    default=[
        "localhost",
        "127.0.0.1",
    ],
)

CSRF_TRUSTED_ORIGINS = [
    "https://api-inventory.ghazatech.com",
]

SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")


INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "corsheaders",
    "django_filters",
    "drf_spectacular",
    "apps.common",
    "apps.accounts",
    "apps.branches",
    "apps.inventory",
    "apps.customers",
    "apps.suppliers",
    "apps.sales",
    "apps.purchases",
    "apps.hrms",
    "apps.finance",
    "apps.transfers",
    "apps.shipments",
    "apps.service_repairs",
    "apps.notifications",
    "apps.audit_logs",
    "apps.fleet",
    "apps.reports",
    "apps.recovery",
    "apps.branch_data",
]


MIDDLEWARE = [
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.branch_data.middleware.BranchDatabaseContextMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.audit_logs.middleware.AuditMiddleware",
]


ROOT_URLCONF = "config.urls"


TEMPLATES = [
    {
        "BACKEND": ("django.template.backends." "django.DjangoTemplates"),
        "DIRS": [
            BASE_DIR / "templates",
        ],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                ("django.template.context_processors." "request"),
                ("django.contrib.auth.context_processors." "auth"),
                ("django.contrib.messages.context_processors." "messages"),
            ],
        },
    },
]


WSGI_APPLICATION = "config.wsgi.application"
ASGI_APPLICATION = "config.asgi.application"


DATABASES = {
    "default": {
        "ENGINE": ("django.db.backends.postgresql"),
        "NAME": env(
            "POSTGRES_DB",
            default="ghaza_inventory_db",
        ),
        "USER": env(
            "POSTGRES_USER",
            default="postgres",
        ),
        "PASSWORD": env(
            "POSTGRES_PASSWORD",
            default="postgres",
        ),
        "HOST": env(
            "POSTGRES_HOST",
            default="localhost",
        ),
        "PORT": env(
            "POSTGRES_PORT",
            default="5432",
        ),
    },
}


AUTH_USER_MODEL = "accounts.User"

AUTH_PASSWORD_VALIDATORS = []


LANGUAGE_CODE = "en-us"
TIME_ZONE = "Asia/Dubai"

USE_I18N = True
USE_TZ = True


STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"


CORS_ALLOW_ALL_ORIGINS = True


REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [
        ("rest_framework_simplejwt." "authentication.JWTAuthentication"),
    ],
    "DEFAULT_PERMISSION_CLASSES": [
        ("apps.accounts.permissions." "RoleOperationPermission"),
        ("apps.common.permissions." "ERPProjectPermission"),
    ],
    "DEFAULT_SCHEMA_CLASS": ("drf_spectacular.openapi.AutoSchema"),
    "DEFAULT_FILTER_BACKENDS": [
        "apps.branch_data.filter_backends.VirtualBranchDjangoFilterBackend",
        ("rest_framework.filters." "SearchFilter"),
        ("rest_framework.filters." "OrderingFilter"),
    ],
    "DEFAULT_PAGINATION_CLASS": (
        "apps.common.pagination." "StandardResultsSetPagination"
    ),
    "PAGE_SIZE": 12,
    "EXCEPTION_HANDLER": "apps.common.exception.custom_exception_handler",
}


# Keep this False while permission rules are being rolled out.
# Change to True only after every custom API endpoint has been
# mapped in apps.common.route_permission_rules or has an explicit
# permission_map / required_permission on its ViewSet.
ERP_PERMISSION_STRICT = False


SPECTACULAR_SETTINGS = {
    "TITLE": ("Ghaza Computer Inventory API"),
    "DESCRIPTION": ("Laptop spare parts inventory, " "sales, HRMS and finance APIs"),
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
}


SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(
        minutes=env.int(
            "JWT_ACCESS_TOKEN_LIFETIME",
            default=60,
        ),
    ),
    "REFRESH_TOKEN_LIFETIME": timedelta(
        days=env.int(
            "JWT_REFRESH_TOKEN_LIFETIME",
            default=7,
        ),
    ),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
}


CELERY_BROKER_URL = env(
    "REDIS_URL",
    default="redis://localhost:6379/0",
)

CELERY_RESULT_BACKEND = CELERY_BROKER_URL

CELERY_BEAT_SCHEDULE = {
    "retry-pending-activity-notifications": {
        "task": "apps.notifications.tasks.retry_pending_activity",
        "schedule": 30.0,
    },
    "check-employee-documents-daily": {
        "task": ("apps.hrms.tasks." "check_document_expiry"),
        "schedule": 86400,
    },
    "cleanup-expired-recovery-records-daily": {
        "task": "apps.recovery.tasks.cleanup_expired_recovery_records",
        "schedule": 86400,
    },
}


DEFAULT_VAT_PERCENTAGE = Decimal(
    env(
        "DEFAULT_VAT_PERCENTAGE",
        default="5",
    )
)


# Console logging for API requests, serializer validation
# errors, and exceptions.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {
        "supplier_bill_verbose": {
            "format": (
                "{asctime} {levelname} {name} "
                "message={message} "
                "context={supplier_bill_context} "
                "errors={supplier_bill_errors}"
            ),
            "style": "{",
            "defaults": {
                "supplier_bill_context": {},
                "supplier_bill_errors": {},
            },
        },
    },
    "handlers": {
        "supplier_bill_console": {
            "class": "logging.StreamHandler",
            "formatter": "supplier_bill_verbose",
            "level": "INFO",
        },
    },
    "loggers": {
        "apps.purchases.supplier_bills": {
            "handlers": ["supplier_bill_console"],
            "level": "INFO",
            "propagate": False,
        },
    },
}


# VAT / Non-VAT transaction databases.
from .multidb import DATABASE_ROUTERS, MULTI_DATABASES

DATABASES.update(MULTI_DATABASES)

# Allow the frontend to send the currently selected physical branch.
from corsheaders.defaults import default_headers

CORS_ALLOW_HEADERS = (
    *default_headers,
    "x-branch-id",
)
