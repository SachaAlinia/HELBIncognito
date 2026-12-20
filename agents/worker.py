# Sélectionne les agents qui doivent jouer et vérifie que leur décision reste valable après le calcul.
"""Bounded worker passes; database locks are never held during model inference."""
import secrets
from dataclasses import dataclass, replace
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from game import services as game_services
from game.models import Game, GamePlayer, Message
from .providers import AgentProviderError, generate_decision
from .services import play_incognito


@dataclass(frozen=True)
class _AgentClaim:
    player: GamePlayer
    round_id: int
    lease_token: str
    config: tuple
    context: dict
    targets: dict


def _config(player):
    return (player.ai_enabled, player.ai_agent_type, player.ai_model_name,
            player.ai_prompt, player.ai_config_revision)


def eligible_players(now=None):
    now = now or timezone.now()
    run_due = Q(ai_next_run_at__isnull=True) | Q(ai_next_run_at__lte=now)
    lease_available = Q(ai_lease_until__isnull=True) | Q(ai_lease_until__lte=now)				# Une réservation expirée peut être reprise.
    return GamePlayer.objects.filter(
        run_due, lease_available,
        ai_enabled=True, user__is_active=True, game__status=Game.Status.IN_PROGRESS,
    ).order_by("ai_next_run_at", "pk")


@transaction.atomic
def _claim(player_id):
    game_id = GamePlayer.objects.filter(pk=player_id).values_list("game_id", flat=True).first()
    if game_id is None:
        return None
    try:
        game = game_services._lock_game(game_id)				# Verrouille la partie avant de modifier le joueur, comme les actions humaines.
    except Game.DoesNotExist:
        return None
    now = timezone.now()
    if not eligible_players(now).filter(pk=player_id).exists():				# Revérifie l'éligibilité après avoir obtenu le verrou.
        return None
    round_ = game_services._advance(game, now)
    if round_ is None:
        return None
    player = GamePlayer.objects.select_related("user").get(pk=player_id)
    last = Message.objects.filter(author=player).order_by("-sent_at").first()
    if last and now < last.sent_at + timedelta(seconds=game.message_cooldown_seconds):
        player.ai_next_run_at = last.sent_at + timedelta(seconds=game.message_cooldown_seconds)
        player.save(update_fields=["ai_next_run_at"])
        return None
    token = secrets.token_hex(16)
    player.ai_lease_token = token
    player.ai_lease_until = now + timedelta(seconds=settings.AGENTS_LEASE_SECONDS)				# L'échéance permet la reprise si le worker s'arrête.
    player.save(update_fields=["ai_lease_token", "ai_lease_until"])
    aliases = list(round_.aliases.exclude(player=player).order_by("alias").values("player_id", "alias"))
    names = {alias["player_id"]: alias["alias"] for alias in aliases}
    names[player.pk] = round_.aliases.get(player=player).alias
    # Only this claim knows which real players the model's choices represent.
    targets = {i: row["player_id"] for i, row in enumerate(aliases[:50], start=1)}
    messages = list(round_.messages.order_by("-sent_at").values("author_id", "content")[:12])
    context = {
        "game": "incognito", "round": round_.number,
        "rules": "Chat anonymously. Vote for another player to award them a point. A unique vote leader wins the round.",
        "your_alias": names.get(player.pk, ""),
        "players": [{"player_id": i, "alias": names[pk]} for i, pk in targets.items()],
        "allowed_target_ids": list(targets),
        "max_message_length": min(game.max_message_length, 2000),
        "messages": [{"alias": names.get(row["author_id"], ""), "message": row["content"][:400]}
                     for row in reversed(messages)],
    }
    return _AgentClaim(
        player=player, round_id=round_.pk, lease_token=token,
        config=_config(player), context=context, targets=targets,
    )


@transaction.atomic
def _finish(claim, decision=None, error=""):
    try:
        game = game_services._lock_game(claim.player.game_id)
    except Game.DoesNotExist:
        return False
    player = GamePlayer.objects.filter(
        pk=claim.player.pk, ai_lease_token=claim.lease_token,
    ).select_related("user").first()
    if player is None:
        return False				# Un autre worker a pu reprendre la réservation avec un nouveau jeton.
    now = timezone.now()
    current_round = game_services._advance(game, now)
    same_config = _config(player) == claim.config
    same_round = current_round is not None and current_round.pk == claim.round_id
    applied = False
    if same_config and player.user.is_active and same_round:				# Écarte une décision si la configuration ou la manche a changé.
        if not error:
            try:
                with transaction.atomic():				# Un refus annule aussi un éventuel vote déjà enregistré.
                    if decision.target_id is not None:
                        if decision.target_id not in claim.targets:
                            raise ValidationError("Invalid agent vote.")
                        decision = replace(decision, target_id=claim.targets[decision.target_id])
                    play_incognito(player, claim.round_id, decision)
                applied = True
            except ValidationError:
                error = "The game state changed; the agent will try again later."
        if error:
            player.ai_failure_count = min(player.ai_failure_count + 1, 10)
            delay_seconds = min(300, 15 * 2 ** (player.ai_failure_count - 1))				# Le délai double à chaque échec, jusqu'à cinq minutes.
        else:
            player.ai_failure_count = 0
            delay_seconds = settings.AGENTS_INTERVAL_SECONDS
        player.ai_last_error = error
        player.ai_last_run_at = now
        wait_seconds = max(delay_seconds, game.message_cooldown_seconds)				# Tient aussi compte du délai entre deux messages.
        player.ai_next_run_at = now + timedelta(seconds=wait_seconds)
        player.save(update_fields=["ai_failure_count", "ai_last_error", "ai_last_run_at", "ai_next_run_at"])
    player.ai_lease_token = ""
    player.ai_lease_until = None
    player.save(update_fields=["ai_lease_token", "ai_lease_until"])
    return applied


def run_incognito_agents(limit=10, dry_run=False):
    ids = list(eligible_players().values_list("pk", flat=True)[:limit])
    if dry_run:
        return len(ids)				# Le mode de simulation se limite au comptage.
    completed = 0
    for player_id in ids:
        claim = _claim(player_id)
        if claim is None:
            continue
        player = claim.player
        try:
            decision = generate_decision(				# La transaction de réservation est terminée avant l'inférence.
                player.ai_agent_type, player.ai_model_name, player.ai_prompt, claim.context,
            )
        except AgentProviderError as exc:
            _finish(claim, error=str(exc))
        except Exception:
            _finish(claim, error="The agent failed; check server setup.")
        else:
            completed += int(_finish(claim, decision=decision))
    return completed
