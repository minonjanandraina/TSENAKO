"""Réglages Django — Tsenako backend (sprint 0, squelette).

Dev : SQLite (aucune install requise). Prod : PostgreSQL via DATABASE_URL (§11 des notes).
Le schéma réel (49 tables de MCD.dbs) sera généré plus tard ; ici seul l'app `core`
(santé + règles de calcul partagées) existe.
"""
from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env(
    DEBUG=(bool, True),
    SECRET_KEY=(str, "dev-only-insecure-change-me"),
    ALLOWED_HOSTS=(list, ["*"]),
)
environ.Env.read_env(BASE_DIR / ".env")

SECRET_KEY = env("SECRET_KEY")
DEBUG = env("DEBUG")
ALLOWED_HOSTS = env("ALLOWED_HOSTS")

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "rest_framework",
    "rest_framework_simplejwt.token_blacklist",
    "drf_spectacular",
    "accounts",
    "api",
    "core",
    "company",
    "catalog",
    "places",
    "inventory",
    "customers",
    "sales",
    "cashdesk",
    "purchases",
    "gl",
    "notifications",
    "sync",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

# Nécessaire au rendu de la page Swagger (drf-spectacular) ; APP_DIRS charge les
# templates fournis par les apps installées. Aucune template projet pour l'instant.
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": []},
    },
]

# Dev = SQLite ; prod = DATABASE_URL (postgres://...). Voir §11 : PostgreSQL côté serveur.
DATABASES = {
    "default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'dev.sqlite3'}")
}

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
    # JWT + blocage tant qu'un mot de passe réinitialisé n'a pas été changé.
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "accounts.authentication.TsenakoJWTAuthentication",
    ],
    # Par défaut, une route exige un utilisateur connecté ; les routes publiques
    # (/health) ou à auth appareil (/sync/*) surchargent explicitement (AllowAny).
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticated"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
    # Traduit les violations d'unicité (UniqueConstraint) en 409 {code,rule,message} (§13.1).
    "EXCEPTION_HANDLER": "api.exceptions.custom_exception_handler",
    # Laisse le paramètre ?format= aux rapports (§13.11) : DRF ne l'intercepte plus
    # pour la négociation de contenu (pas de suffixe de format utilisé).
    "URL_FORMAT_OVERRIDE": None,
    # Anti-abus de l'inscription publique (RG-X14), par adresse IP.
    "DEFAULT_THROTTLE_RATES": {
        "signup": env("SIGNUP_RATE", default="10/hour"),
        "password_reset": env("PASSWORD_RESET_RATE", default="10/hour"),
    },
    # Proxys devant gunicorn (nginx = 1, Caddy + nginx = 2) : l'IP du client est lue dans
    # X-Forwarded-For à la bonne position (sinon toutes les requêtes auraient l'IP de nginx).
    "NUM_PROXIES": env.int("NUM_PROXIES", default=None),
}

SPECTACULAR_SETTINGS = {
    "TITLE": "Antsenakely API",
    "DESCRIPTION": "API backoffice + synchro (§13). Authentification JWT : appeler "
                   "/auth/token puis « Authorize » avec le jeton d'accès.",
    "VERSION": "v1",
    "SERVE_INCLUDE_SCHEMA": False,
}

from datetime import timedelta  # noqa: E402

SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(hours=12),   # usage hors ligne fréquent (RG-X1)
    "REFRESH_TOKEN_LIFETIME": timedelta(days=30),
    "ROTATE_REFRESH_TOKENS": True,
    "BLACKLIST_AFTER_ROTATION": True,
}

LANGUAGE_CODE = "fr"
TIME_ZONE = "UTC"
USE_TZ = True
USE_I18N = True

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Invitations : email d'activation (dev = console ; prod = EMAIL_URL smtp+tls://...).
vars().update(env.email_url("EMAIL_URL", default="consolemail://"))
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="Antsenakely <notifications@antsenakely.com>")
WEB_BASE_URL = env("WEB_BASE_URL", default="http://localhost:5173").rstrip("/")
# Nom affiché dans les emails (ex. « antsenakely.com »).
SITE_NAME = env("SITE_NAME", default="Antsenakely")
PASSWORD_RESET_TIMEOUT = 48 * 3600  # durée de validité d'un lien d'activation

# Médias (photos produit, justificatifs de dépense) — §13.12, RG-P8/D5.
MEDIA_URL = "/media/"
MEDIA_ROOT = env("MEDIA_ROOT", default=str(BASE_DIR / "media"))
