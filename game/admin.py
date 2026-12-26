# Rend les données des parties, des votes et des scripts consultables dans l’administration Django.
from django.contrib import admin

from .models import Game, GamePlayer, Message, Round, RoundAlias, Script, Vote

# Inscription des modèles regroupée avec OpenAI Codex.
admin.site.register([Game, GamePlayer, Round, RoundAlias, Message, Vote, Script])
