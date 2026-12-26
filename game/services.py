"""Règles d'Incognito utilisées par les vues, le minuteur et les agents."""
# Règles des manches, des délais et des votes refactorisées avec OpenAI Codex.

import secrets
import string
from collections import Counter
from datetime import timedelta

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from .models import ALIAS_LENGTH, Game, GamePlayer, Message, Round, RoundAlias, Vote

# @transaction.atomic regroupe les écritures d'une action. Si une exception
# interrompt l'action, Django annule toutes les modifications de ce bloc.


def lock_game(game_id):
    """Réserver la partie jusqu'à la fin de la transaction en cours."""
    # Deux requêtes peuvent constater la fin du chrono en même temps.
    # SQLite prend le verrou à la première écriture, même si la valeur reste identique.
    Game.objects.filter(pk=game_id).update(status=F("status"))
    return Game.objects.select_for_update().get(pk=game_id)


def _create_alias(current_round, player):
    """Tirer un pseudonyme et recommencer s'il est déjà pris dans cette manche."""
    alphabet = string.ascii_letters + string.digits
    while True:
        name = "".join(secrets.choice(alphabet) for _ in range(ALIAS_LENGTH))
        if not current_round.aliases.filter(alias=name).exists():
            RoundAlias.objects.create(round=current_round, player=player, alias=name)
            return


def _start_round(game, number, now):
    current_round = Round.objects.create(game=game, number=number, started_at=now)
    for player in game.game_players.all():
        _create_alias(current_round, player)
    return current_round


def unique_leader(scores):
    """Renvoyer le seul joueur en tête, ou None si les scores sont vides ou à égalité."""
    if not scores:
        return None

    highest = max(scores.values())
    leaders = [player for player, score in scores.items() if score == highest]
    if len(leaders) == 1:
        return leaders[0]
    return None


def game_winner(players):
    """Le classement et le profil public utilisent le même critère de victoire."""
    scores = {player: player.total_score for player in players}
    return unique_leader(scores)


def _finish_round(current_round, deadline):
    # Seuls les joueurs qui ont écrit pendant cette manche peuvent donner un point.
    authors = current_round.messages.values("author_id")
    votes = current_round.votes.filter(voter_id__in=authors)
    # Counter compte les occurrences de chaque cible, par exemple [4, 4, 7] donne {4: 2, 7: 1}.
    votes_per_player = Counter(votes.values_list("target_id", flat=True))
    winner_id = unique_leader(votes_per_player)

    if winner_id is not None:
        # F demande à la base d'ajouter 1 au score qu'elle contient déjà.
        GamePlayer.objects.filter(pk=winner_id).update(total_score=F("total_score") + 1)

    current_round.winner_id = winner_id
    current_round.ended_at = deadline
    current_round.save(update_fields=["winner", "ended_at"])


def round_deadline(game, current_round):
    """Calculer la même échéance pour le chronomètre affiché et le serveur."""
    return current_round.started_at + timedelta(seconds=game.round_duration_seconds)


def advance_locked_game(game, now):
    """Mettre à jour une partie déjà verrouillée et renvoyer sa manche active."""
    if game.status == Game.Status.FINISHED:
        return None

    if game.status == Game.Status.WAITING:
        if game.game_players.count() < game.min_players:
            return None
        game.status = Game.Status.IN_PROGRESS
        game.save(update_fields=["status"])
        return _start_round(game, 1, now)

    current_round = game.rounds.filter(ended_at__isnull=True).first()
    if current_round is None:
        raise ValidationError("This game has no active round.")

    deadline = round_deadline(game, current_round)
    if now < deadline:
        return current_round

    # Si le serveur vérifie le chrono en retard, la manche passée se termine
    # à l'heure prévue et la suivante commence maintenant, pour sa durée complète.
    _finish_round(current_round, deadline)
    if current_round.number == game.total_rounds:
        game.status = Game.Status.FINISHED
        game.finished_at = deadline
        game.save(update_fields=["status", "finished_at"])
        return None

    return _start_round(game, current_round.number + 1, now)


@transaction.atomic
def advance_game(game_id, now=None):
    """Traiter la fin de manche et le score en une seule transaction."""
    game = lock_game(game_id)
    return advance_locked_game(game, now or timezone.now())


@transaction.atomic
def join_game(game_id, user):
    game = lock_game(game_id)
    current_round = None
    # Vérifier le chrono avant l'inscription, car la dernière manche peut être finie.
    if game.status == Game.Status.IN_PROGRESS:
        current_round = advance_locked_game(game, timezone.now())
    if game.status == Game.Status.FINISHED:
        raise ValidationError("This game has finished.")

    player, _ = GamePlayer.objects.get_or_create(game=game, user=user)
    if current_round is None:
        # Si le seuil est atteint, le démarrage attribue un alias à chaque inscrit.
        advance_locked_game(game, timezone.now())
    elif not current_round.aliases.filter(player=player).exists():
        # En cours de manche, seul le nouvel arrivant a besoin d'un alias.
        _create_alias(current_round, player)
    return player


def _active_player(game, user, now, round_id):
    # Le formulaire a pu rester ouvert dans le navigateur pendant un changement de manche.
    current_round = advance_locked_game(game, now)
    if current_round is None or current_round.pk != round_id:
        raise ValidationError("This round is no longer active. Refresh the game.")

    player = game.game_players.filter(user=user).first()
    if player is None:
        raise ValidationError("Join the game first.")
    return current_round, player


def next_message_at(game, player):
    """Le délai entre deux messages s'applique aussi d'une manche à l'autre."""
    last_message = player.messages.order_by("-sent_at").first()
    if last_message is None:
        return None
    return last_message.sent_at + timedelta(seconds=game.message_cooldown_seconds)


def _save_vote(current_round, voter, target_id, *, with_message):
    opponents = current_round.aliases.exclude(player=voter)
    if not opponents.filter(player_id=target_id).exists():
        raise ValidationError("Choose another player in this round.")
    if not with_message and not current_round.messages.filter(author=voter).exists():
        raise ValidationError("Send a message before voting.")

    # Un changement de cible remplace le vote précédent de cette manche.
    vote, _ = Vote.objects.update_or_create(
        round=current_round, voter=voter, defaults={"target_id": target_id}
    )
    return vote


@transaction.atomic
def send_message(game_id, user, round_id, content, target_id=None):
    """Enregistrer le message et son éventuel vote ensemble, ou annuler les deux."""
    game = lock_game(game_id)
    now = timezone.now()
    current_round, player = _active_player(game, user, now, round_id)

    if not content.strip() or len(content) > game.max_message_length:
        raise ValidationError("The message is empty or exceeds the character limit.")
    allowed_at = next_message_at(game, player)
    if allowed_at and now < allowed_at:
        raise ValidationError("Please wait before sending another message.")

    if target_id is not None:
        _save_vote(current_round, player, target_id, with_message=True)
    else:
        # Un joueur seul peut parler. Dès qu'il a un adversaire, il faut un vote.
        has_opponent = current_round.aliases.exclude(player=player).exists()
        if has_opponent and not current_round.votes.filter(voter=player).exists():
            raise ValidationError("Choose a player to vote for with your first message.")

    return Message.objects.create(round=current_round, author=player, content=content)


@transaction.atomic
def cast_vote(game_id, user, round_id, target_id):
    """Changer de vote sans publier de nouveau message."""
    game = lock_game(game_id)
    current_round, player = _active_player(game, user, timezone.now(), round_id)
    return _save_vote(current_round, player, target_id, with_message=False)
