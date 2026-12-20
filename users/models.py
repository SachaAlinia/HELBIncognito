# Associe à chaque compte un profil contenant notamment son image.
from django.db import models
from django.conf import settings


class Profile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    image = models.ImageField(default='262126695.jpg', upload_to='profile_pics')

    def __str__(self):
        return f'{self.user.username} Profile'
