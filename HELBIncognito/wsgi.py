"""Point d'entrée pour un serveur web compatible avec WSGI."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'HELBIncognito.settings')

application = get_wsgi_application()
