"""Exécute les agents Incognito en arrière-plan."""
# Réorganisation des réservations, du contexte et des contrôles avec OpenAI Codex.

import secrets
from dataclasses import dataclass
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from game import services as game_services
from game.models import Game, GamePlayer
from .providers import (
    MAX_MESSAGE_LENGTH,
    MAX_OPPONENTS,
    MESSAGE_EXCERPT_LENGTH,
    AgentProviderError,
    generate_decision,
)
from .services import Decision, play_incognito

RECENT_MESSAGES = 12
FIRST_RETRY_SECONDS = 15
MAX_RETRY_SECONDS = 300
MAX_FAILURE_COUNT = 10


@dataclass(frozen=True)
class _AgentClaim:
    """Réservation d'un tour, conservée pendant que le modèle réfléchit."""

    # dataclass crée le constructeur. frozen évite de remplacer une valeur
    # de la réservation avant la comparaison avec l'état actuel de la partie.
    player: GamePlayer
    round_id: int
    lease_token: str
    context: dict
    targets: dict


def eligible_players(now=None):
    now = now or timezone.now()
    # Q permet d'exprimer un « ou » dans une requête Django.
    # L'agent doit être à la fois prêt à rejouer et libre de toute réservation.
    run_due = Q(ai_next_run_at__isnull=True) | Q(ai_next_run_at__lte=now)
    available = Q(ai_lease_until__isnull=True) | Q(ai_lease_until__lte=now)
    return GamePlayer.objects.filter(
        run_due,
        available,
        ai_enabled=True,
        user__is_active=True,
        game__status=Game.Status.IN_PROGRESS,
    ).order_by("ai_next_run_at", "pk")


def _build_context(game, current_round, player):
    """Préparer les données anonymes du modèle et la correspondance privée des votes."""
    names = {}
    opponents = []
    targets = {}
    for entry in current_round.aliases.order_by("alias"):
        names[entry.player_id] = entry.alias
        if entry.player_id == player.pk or len(opponents) >= MAX_OPPONENTS:
            continue

        # Le modèle reçoit des numéros temporaires de 1 à 50. Seul le serveur
        # peut retrouver le vrai joueur derrière le numéro choisi.
        number = len(opponents) + 1
        targets[number] = entry.player_id
        opponents.append({"player_id": number, "alias": entry.alias})

    # Prendre les derniers messages, puis les relire dans l'ordre de la discussion.
    recent = list(current_round.messages.order_by("-sent_at")[:RECENT_MESSAGES])
    messages = []
    for message in reversed(recent):
        messages.append({
            "alias": names.get(message.author_id, ""),
            "message": message.content[:MESSAGE_EXCERPT_LENGTH],
        })

    context = {
        "game": "incognito",
        "round": current_round.number,
        "rules": (
            "Chat anonymously. Vote for another player to award them a point. "
            "A unique vote leader wins the round."
        ),
        "your_alias": names[player.pk],
        "players": opponents,
        "allowed_target_ids": list(targets),
        "max_message_length": min(game.max_message_length, MAX_MESSAGE_LENGTH),
        "messages": messages,
    }
    return context, targets


@transaction.atomic
def _claim(player_id):
    """Réserver un tour avant de lancer le calcul, même si plusieurs processus tournent."""
    game_id = GamePlayer.objects.filter(pk=player_id).values_list("game_id", flat=True).first()
    if game_id is None:
        return None
    try:
        game = game_services.lock_game(game_id)
    except Game.DoesNotExist:
        return None

    # Un autre processus a pu prendre la place entre la sélection et le verrouillage.
    now = timezone.now()
    player = eligible_players(now).filter(pk=player_id).first()
    if player is None:
        return None
    current_round = game_services.advance_locked_game(game, now)
    if current_round is None:
        return None

    allowed_at = game_services.next_message_at(game, player)
    if allowed_at and now < allowed_at:
        player.ai_next_run_at = allowed_at
        player.save(update_fields=["ai_next_run_at"])
        return None

    # La réservation expire si le processus s'arrête pendant le calcul.
    player.ai_lease_token = secrets.token_hex(16)
    player.ai_lease_until = now + timedelta(seconds=settings.AGENTS_LEASE_SECONDS)
    player.save(update_fields=["ai_lease_token", "ai_lease_until"])
    context, targets = _build_context(game, current_round, player)
    return _AgentClaim(player, current_round.pk, player.ai_lease_token, context, targets)


def _config(player):
    # La révision change même si l'utilisateur rétablit ensuite ses anciens réglages.
    return (
        player.ai_enabled,
        player.ai_agent_type,
        player.ai_model_name,
        player.ai_prompt,
        player.ai_config_revision,
    )


@transaction.atomic
def _apply_decision(player, claim, decision):
    # Un refus du jeu annule toute l'action, tout en permettant de noter l'erreur.
    if decision.target_id is not None:
        target_id = claim.targets.get(decision.target_id)
        if target_id is None:
            raise ValidationError("Invalid agent vote.")
        decision = Decision(message=decision.message, target_id=target_id)
    play_incognito(player, claim.round_id, decision)


def _schedule_next_run(player, game, now, error):
    if error:
        # Après chaque échec, attendre 15 s, 30 s, 60 s… jusqu'à cinq minutes.
        player.ai_failure_count = min(player.ai_failure_count + 1, MAX_FAILURE_COUNT)
        delay = FIRST_RETRY_SECONDS * 2 ** (player.ai_failure_count - 1)
        delay = min(delay, MAX_RETRY_SECONDS)
    else:
        player.ai_failure_count = 0
        delay = settings.AGENTS_INTERVAL_SECONDS

    player.ai_last_error = error
    player.ai_last_run_at = now
    delay = max(delay, game.message_cooldown_seconds)
    player.ai_next_run_at = now + timedelta(seconds=delay)
    player.save(update_fields=["ai_failure_count", "ai_last_error", "ai_last_run_at", "ai_next_run_at"])


@transaction.atomic
def _finish(claim, decision=None, error=""):
    """Vérifier que la décision est encore valable avant de la jouer."""
    try:
        game = game_services.lock_game(claim.player.game_id)
    except Game.DoesNotExist:
        return False

    player = GamePlayer.objects.select_related("user").filter(
        pk=claim.player.pk, ai_lease_token=claim.lease_token
    ).first()
    if player is None:
        # Une nouvelle réservation a son propre jeton, qu'il faut conserver.
        return False

    now = timezone.now()
    current_round = game_services.advance_locked_game(game, now)
    same_round = current_round is not None and current_round.pk == claim.round_id
    same_config = _config(player) == _config(claim.player)
    applied = False
    if same_round and same_config and player.user.is_active:
        if not error:
            try:
                _apply_decision(player, claim, decision)
                applied = True
            except ValidationError:
                error = "The game state changed; the agent will try again later."
        _schedule_next_run(player, game, now, error)

    # Une décision devenue obsolète libère aussi la réservation.
    player.ai_lease_token = ""
    player.ai_lease_until = None
    player.save(update_fields=["ai_lease_token", "ai_lease_until"])
    return applied


def run_incognito_agents(limit=10, dry_run=False):
    """Réserver, calculer, puis valider chaque décision."""
    player_ids = list(eligible_players().values_list("pk", flat=True)[:limit])
    if dry_run:
        return len(player_ids)

    completed = 0
    for player_id in player_ids:
        claim = _claim(player_id)
        if claim is None:
            continue

        # La transaction de _claim est finie. Le modèle peut prendre du temps
        # sans bloquer les messages des autres joueurs.
        player = claim.player
        decision = None
        error = ""
        try:
            decision = generate_decision(
                player.ai_agent_type, player.ai_model_name, player.ai_prompt, claim.context
            )
        except AgentProviderError as exc:
            error = str(exc)
        except Exception:
            error = "The agent failed; check server setup."
        if _finish(claim, decision=decision, error=error):
            completed += 1
    return completed
