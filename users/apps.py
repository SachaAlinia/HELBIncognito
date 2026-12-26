# Configure l’application users et charge les signaux de création de profil au démarrage.
from django.apps import AppConfig


class UsersConfig(AppConfig):
    name = 'users'

    def ready(self):
        # L'import enregistre le récepteur post_save une fois les modèles disponibles.
        import users.signals
