"""Exécute les agents des deux jeux indépendamment des requêtes du navigateur."""
# Gestion des différents modes d'exécution simplifiée avec OpenAI Codex.

import time

from django.core.management.base import BaseCommand
from django.db import OperationalError, close_old_connections

from agents.worker import run_incognito_agents
from helbplays.services import run_pokeclash_agents

POLL_SECONDS = 2


class Command(BaseCommand):
    help = "Run opted-in agents. --dry-run checks eligibility without model calls or writes."

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")
        parser.add_argument("--dry-run", action="store_true")
        parser.add_argument("--incognito-only", action="store_true")

    def handle(self, *args, **options):
        # En simulation, on compte seulement les agents Incognito prêts à jouer.
        dry_run = options["dry_run"]
        try:
            while True:
                close_old_connections()
                try:
                    count = run_incognito_agents(dry_run=dry_run)
                    if dry_run:
                        self.stdout.write(f"Incognito: {count} eligible agent(s); no actions performed.")
                    elif not options["incognito_only"]:
                        run_pokeclash_agents()
                except OperationalError:
                    self.stderr.write("Database busy; agents will retry on the next tick.")
                if options["once"] or dry_run:
                    return
                time.sleep(POLL_SECONDS)
        except KeyboardInterrupt:
            return
