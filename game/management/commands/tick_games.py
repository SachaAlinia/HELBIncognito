"""Fait avancer les manches même quand aucun navigateur n'est connecté."""
# Boucle de vérification du chrono clarifiée avec OpenAI Codex.

import time

from django.core.management.base import BaseCommand
from django.db import OperationalError, close_old_connections

from game.models import Game
from game.services import advance_game

TICK_SECONDS = 1


class Command(BaseCommand):
    help = "Advance waiting and active games (one worker per deployment)."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")

    def handle(self, *args, **options):
        try:
            while True:
                close_old_connections()
                games = Game.objects.exclude(status=Game.Status.FINISHED)
                for game_id in games.values_list("pk", flat=True):
                    try:
                        advance_game(game_id)
                    except OperationalError:
                        self.stderr.write("Database busy; the next tick will retry.")
                # --once limite la commande à un passage, pratique pour les tests.
                if options["once"]:
                    return
                time.sleep(TICK_SECONDS)
        except KeyboardInterrupt:
            return
