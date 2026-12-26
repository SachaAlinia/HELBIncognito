"""Pages, formulaires et mises à jour du jeu Incognito."""
# Vues de partie, votes, historique et réglages simplifiés avec OpenAI Codex.

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Count
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from . import services
from .forms import AgentConfigForm, GameForm, ScriptForm
from .models import Game, GamePlayer, RoundAlias, Script


def home(request):
    # Le signe moins trie du plus grand au plus petit. À effectif égal,
    # la partie créée le plus récemment apparaît en premier.
    games = (
        Game.objects.filter(status__in=[Game.Status.WAITING, Game.Status.IN_PROGRESS])
        .select_related("creator")
        .annotate(player_count=Count("game_players"))
        .order_by("-player_count", "-created_at")
    )
    finished_games = Game.objects.filter(status=Game.Status.FINISHED).order_by("-finished_at")
    return render(request, "game/home.html", {"games": games, "finished_games": finished_games})


# Django redirige un visiteur vers la connexion quand une vue porte @login_required.
@login_required
@transaction.atomic
def create_game(request):
    form = GameForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        # Le créateur vient de la session et compte dans le minimum de joueurs.
        game = form.save(commit=False)
        game.creator = request.user
        game.save()
        services.join_game(game.pk, request.user)
        return redirect("game-detail", game_id=game.pk)
    return render(request, "game/create_game.html", {"form": form})


# @require_POST empêche qu'une simple visite du lien inscrive le joueur.
@login_required
@require_POST
def join_game(request, game_id):
    try:
        services.join_game(game_id, request.user)
    except Game.DoesNotExist:
        raise Http404
    except ValidationError as error:
        messages.error(request, error.messages[0])
    return redirect("game-detail", game_id=game_id)


def _lock_game_or_404(game_id):
    try:
        return services.lock_game(game_id)
    except Game.DoesNotExist:
        raise Http404


@transaction.atomic
def _current_game(game_id):
    # La page et ses actualisations JSON lisent le statut et la manche au même instant.
    game = _lock_game_or_404(game_id)
    current_round = services.advance_locked_game(game, timezone.now())
    return game, current_round


def _round_aliases(game_round):
    """Associer chaque identifiant de participation à son alias dans cette manche."""
    if game_round is None:
        return {}
    return {entry.player_id: entry for entry in game_round.aliases.all()}


def _round_vote(current_round, player, aliases):
    if current_round is None or player is None:
        return None, None
    vote = current_round.votes.filter(voter=player).first()
    if vote is None:
        return None, None
    target = aliases.get(vote.target_id)
    return vote, target.alias if target else None


def _chat(game_round, aliases):
    """Le navigateur ne reçoit que le pseudonyme et le texte du message."""
    if game_round is None:
        return []

    chat = []
    for message in game_round.messages.all():
        author = aliases.get(message.author_id)
        name = author.alias if author else "Anonymous"
        chat.append({"alias": name, "content": message.content})
    return chat


def _round_history(game, players):
    # Charger les gagnants, les alias et les messages en lot évite de refaire
    # les mêmes requêtes pour chaque ligne du récapitulatif.
    rounds = (
        game.rounds.filter(ended_at__isnull=False)
        .select_related("winner__user")
        .prefetch_related("aliases", "messages")
    )
    history = []
    for past_round in rounds:
        aliases = _round_aliases(past_round)
        scores = []
        for player in players:
            # Un joueur arrivé plus tard doit être distingué de celui qui a joué et marqué zéro.
            scores.append({
                "player": player,
                "participated": player.pk in aliases,
                "points": 1 if player.pk == past_round.winner_id else 0,
            })
        history.append({
            "round": past_round,
            "chat": _chat(past_round, aliases),
            "scores": scores,
        })
    return history


@login_required
def game_detail(request, game_id):
    game, current_round = _current_game(game_id)
    players = list(game.game_players.select_related("user").order_by("-total_score", "joined_at"))
    aliases = _round_aliases(current_round)

    # Un visiteur peut lire le chat avant de participer.
    own_player = None
    own_alias = None
    agent_form = None
    for player in players:
        if player.user_id == request.user.pk:
            own_player = player
            own_alias = aliases.get(player.pk)
            agent_form = AgentConfigForm(instance=player, user=request.user)
            break

    # L'ordre alphabétique empêche de déduire les alias de l'ordre d'arrivée.
    opponents = [entry for entry in aliases.values() if entry != own_alias]
    opponents.sort(key=lambda entry: entry.alias)
    own_vote, vote_alias = _round_vote(current_round, own_player, aliases)

    context = {
        "game": game,
        "players": players,
        "winner": services.game_winner(players),
        "round": current_round,
        "round_deadline": services.round_deadline(game, current_round) if current_round else None,
        "is_player": own_player is not None,
        "own_player": own_player,
        "own_alias": own_alias,
        "own_vote": own_vote,
        "vote_alias": vote_alias,
        "agent_form": agent_form,
        "aliases": opponents,
        "chat": _chat(current_round, aliases),
        "history": _round_history(game, players),
    }
    return render(request, "game/game_detail.html", context)


@login_required
def state(request, game_id):
    """Renvoyer le chat et les informations privées du seul joueur connecté."""
    game, current_round = _current_game(game_id)
    player = game.game_players.filter(user=request.user).first()
    aliases = _round_aliases(current_round)
    _, vote_alias = _round_vote(current_round, player, aliases)

    own_agent = None
    if player:
        own_agent = {
            "enabled": player.ai_enabled,
            "error": player.ai_last_error,
            "last_run_at": player.ai_last_run_at,
        }

    response = JsonResponse({
        "round_id": current_round.pk if current_round else None,
        "player_count": game.game_players.count(),
        "status": game.status,
        "messages": _chat(current_round, aliases),
        "own_vote_alias": vote_alias,
        "own_agent": own_agent,
    })
    response["Cache-Control"] = "no-store"
    return response


def _target_id(game_id, round_id, alias):
    # Un même pseudonyme peut désigner quelqu'un d'autre à la manche suivante.
    target = RoundAlias.objects.filter(
        round__game_id=game_id, round_id=round_id, alias=alias
    ).first()
    if target is None:
        raise ValidationError("Choose a player in this round.")
    return target.player_id


@login_required
@require_POST
def action(request, game_id):
    """Traiter les deux formulaires de la manche, message et changement de vote."""
    get_object_or_404(Game, pk=game_id)
    vote_only = request.POST.get("action") == "vote"
    alias = request.POST.get("target", "")
    try:
        round_id = int(request.POST.get("round_id", ""))
        target_id = None
        if vote_only or alias:
            target_id = _target_id(game_id, round_id, alias)
        if vote_only:
            services.cast_vote(game_id, request.user, round_id, target_id)
        else:
            content = request.POST.get("content", "")
            services.send_message(game_id, request.user, round_id, content, target_id=target_id)
    except ValueError:
        messages.error(request, "Invalid selection.")
    except ValidationError as error:
        messages.error(request, error.messages[0])
    return redirect("game-detail", game_id=game_id)


@login_required
@require_POST
@transaction.atomic
def configure_agent(request, game_id):
    game = _lock_game_or_404(game_id)
    # L'utilisateur connecté contrôle uniquement sa propre participation.
    player = get_object_or_404(
        GamePlayer.objects.select_for_update(), game=game, user=request.user
    )
    if request.POST.get("action") == "stop":
        player.ai_enabled = False
        _reset_agent_schedule(player)
        player.save(update_fields=[
            "ai_enabled", "ai_config_revision", "ai_last_error", "ai_next_run_at", "ai_failure_count",
        ])
        messages.success(request, "Agent stopped.")
        return redirect("game-detail", game_id=game_id)

    form = AgentConfigForm(request.POST, instance=player, user=request.user)
    if game.status == Game.Status.FINISHED:
        messages.error(request, "This game has finished.")
    elif form.is_valid():
        player = form.save(commit=False)
        _reset_agent_schedule(player)
        player.save()
        messages.success(request, "Agent settings saved. The worker will use these settings on its next turn.")
    else:
        for field, errors in form.errors.items():
            label = form.fields[field].label if field in form.fields else "Agent"
            for error in errors:
                messages.error(request, f"{label}: {error}")
    return redirect("game-detail", game_id=game_id)


def _reset_agent_schedule(player):
    # Le processus qui calcule encore une réponse verra que la révision a changé
    # et écartera cette réponse avant de libérer sa réservation.
    player.ai_config_revision += 1
    player.ai_last_error = ""
    player.ai_next_run_at = None
    player.ai_failure_count = 0


@login_required
def script_list(request):
    scripts = request.user.scripts.order_by("title", "pk")
    return render(request, "game/script_list.html", {"scripts": scripts})


@login_required
def script_edit(request, script_id=None):
    # Le même formulaire sert à la création et à la modification d'un script privé.
    script = None
    if script_id:
        script = get_object_or_404(Script, pk=script_id, owner=request.user)
    form = ScriptForm(request.POST or None, instance=script)
    if request.method == "POST" and form.is_valid():
        script = form.save(commit=False)
        script.owner = request.user
        script.save()
        messages.success(request, "Script saved.")
        return redirect("script-list")
    return render(request, "game/script_form.html", {"form": form, "script": script})


@login_required
@require_POST
def script_delete(request, script_id):
    get_object_or_404(Script, pk=script_id, owner=request.user).delete()
    messages.success(request, "Script deleted. Existing agent prompt copies are unchanged.")
    return redirect("script-list")
