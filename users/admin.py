# Permet de gérer les profils des joueurs depuis l’administration Django.
from django.contrib import admin
from .models import Profile

admin.site.register(Profile)
