"""Applique les mêmes règles aux agents et aux joueurs humains."""
# Présentation des décisions et des deux actions simplifiée avec OpenAI Codex.

from dataclasses import dataclass

from game import services as game_services

PROMPT_SEPARATOR = "\n\n"


def combine_prompt(script, instructions):
    """Placer le script avant la stratégie, séparés par une ligne vide si les deux existent."""
    if script and instructions:
        return script + PROMPT_SEPARATOR + instructions
    return script or instructions


@dataclass(frozen=True)
class Decision:
    """La réponse du modèle contient un message et éventuellement une cible."""

    message: str = ""
    target_id: int | None = None


def play_incognito(player, round_id, decision):
    if not player.ai_enabled:
        return

    # send_message traite déjà le vote joint au message dans une seule transaction.
    if decision.message:
        return game_services.send_message(
            player.game_id, player.user, round_id, decision.message,
            target_id=decision.target_id,
        )
    if decision.target_id is not None:
        game_services.cast_vote(player.game_id, player.user, round_id, decision.target_id)
