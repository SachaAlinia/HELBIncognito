# Configure l’application users et charge les signaux de création de profil au démarrage.
from django.apps import AppConfig


class UsersConfig(AppConfig):
    name = 'users'

    def ready(self):
        import users.signals
