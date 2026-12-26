# Crée automatiquement un profil lors de l’enregistrement d’un nouveau compte.
from django.db.models.signals import post_save
from django.conf import settings
from django.dispatch import receiver
from .models import Profile


@receiver(post_save, sender=settings.AUTH_USER_MODEL)
def create_profile(sender, instance, created, **kwargs):
    # Lors du chargement d'un jeu de données (raw), le profil peut déjà y figurer.
    if created and not kwargs.get('raw', False):
        Profile.objects.get_or_create(user=instance)
