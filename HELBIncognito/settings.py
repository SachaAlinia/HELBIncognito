"""Configuration Django commune au serveur web et aux commandes de fond."""
# Organisation des réglages et des chemins simplifiée avec OpenAI Codex.

import os
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured

# La racine contient manage.py, les modèles HTML partagés et les fichiers statiques.
BASE_DIR = Path(__file__).resolve().parent.parent

# En local, les valeurs par défaut permettent de lancer le projet avec bash run.sh.
DEVELOPMENT_KEY = "development-only-change-before-deployment"
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", DEVELOPMENT_KEY)
if not DEBUG and SECRET_KEY == DEVELOPMENT_KEY:
    raise ImproperlyConfigured("Set DJANGO_SECRET_KEY when DEBUG is disabled.")
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,[::1]").split(",")

# Applications du projet, mise en forme des formulaires et modules fournis par Django.
INSTALLED_APPS = [
    'game.apps.GameConfig',
    'agents',
    'helbplays',
    'users.apps.UsersConfig',
    'crispy_forms',
    'crispy_bootstrap4',
    'django.contrib.admin',
    'django.contrib.auth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',
]

# Chaque requête traverse ces composants dans l'ordre indiqué.
MIDDLEWARE = [
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
]

ROOT_URLCONF = 'HELBIncognito.urls'

# Django cherche dans templates/ puis dans le répertoire templates de chaque application.
TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [BASE_DIR / 'templates'],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
            ],
        },
    },
]

WSGI_APPLICATION = 'HELBIncognito.wsgi.application'

# Le serveur et les deux commandes de fond partagent la même base SQLite.
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': os.environ.get('DJANGO_DB_PATH', BASE_DIR / 'db.sqlite3'),
        'OPTIONS': {'timeout': 20},
    }
}

# Contrôles effectués par le formulaire d'inscription avant la création du compte.
AUTH_PASSWORD_VALIDATORS = [
    {
        'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',
    },
    {
        'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',
    },
]

# L'interface est en anglais. Le chrono et les statistiques sont calculés en UTC.
LANGUAGE_CODE = 'en-us'
TIME_ZONE = 'UTC'
USE_I18N = True
USE_TZ = True

# Les feuilles de style et scripts sont livrés avec le projet.
STATIC_URL = '/static/'
STATICFILES_DIRS = [BASE_DIR / 'static']

# Les avatars envoyés par les utilisateurs sont stockés à part.
MEDIA_ROOT = BASE_DIR / 'media'
MEDIA_URL = '/media/'

CRISPY_ALLOWED_TEMPLATE_PACKS = "bootstrap4"
CRISPY_TEMPLATE_PACK = "bootstrap4"

LOGIN_REDIRECT_URL = 'game-home'
LOGIN_URL = 'login'

DEFAULT_AUTO_FIELD = 'django.db.models.AutoField'

# HELBPlays fournit une adresse pour lire le chat et une autre pour publier.
HELBPLAYS_CHAT_URL = os.environ.get('HELBPLAYS_CHAT_URL', 'https://helbplays2627.alwaysdata.net/chat.txt')
HELBPLAYS_SEND_URL = 'https://helbplays2627.alwaysdata.net/chat.php'
HELBPLAYS_UID = os.environ.get('HELBPLAYS_UID', '')
HELBPLAYS_KEY = os.environ.get('HELBPLAYS_KEY', '')
HELBPLAYS_OWNER_USERNAME = os.environ.get('HELBPLAYS_OWNER_USERNAME', '')
HELBPLAYS_COOLDOWN_SECONDS = 10

# La clé de l'API est lue sur le serveur. Seul le processus run_agents l'utilise.
# L'intervalle fixe la fréquence de jeu et le second délai limite une réservation.
GROQ_API_KEY = os.environ.get('GROQ_API_KEY', '')
AGENTS_INTERVAL_SECONDS = 10
AGENTS_LEASE_SECONDS = 300
