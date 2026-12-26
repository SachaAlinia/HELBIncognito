"""Inscription, profil personnel et statistiques publiques."""
# Formulaires, traitement de l'avatar et calcul du graphique simplifiés avec OpenAI Codex.

from collections import Counter
from datetime import timedelta

from django.contrib import messages
from django.contrib.auth import get_user_model
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from PIL import Image

from game.models import Game, GamePlayer
from game.services import game_winner
from .forms import ProfileUpdateForm, UserRegisterForm, UserUpdateForm
from .models import Profile

AVATAR_SIZE = 300
CHART_HEIGHT = 120


def register(request):
    data = request.POST if request.method == "POST" else None
    form = UserRegisterForm(data)
    if request.method == "POST" and form.is_valid():
        # Le signal de users/signals.py crée le profil en même temps que le compte.
        form.save()
        messages.success(request, "Your account has been created! You are now able to log in")
        return redirect("login")
    return render(request, "users/register.html", {"form": form})


@transaction.atomic
def update_profile(user_form, profile_form):
    """Enregistrer les deux formulaires ensemble et limiter la taille d'un nouvel avatar."""
    user_form.save()
    profile = profile_form.save()
    if "image" not in profile_form.changed_data or not profile.image:
        return profile

    with Image.open(profile.image.path) as image:
        if image.height > AVATAR_SIZE or image.width > AVATAR_SIZE:
            # thumbnail conserve les proportions de l'image.
            image.thumbnail((AVATAR_SIZE, AVATAR_SIZE))
            image.save(profile.image.path)
    return profile


@login_required
def profile(request):
    # Les anciens comptes peuvent avoir été créés avant l'ajout du signal.
    user_profile, _ = Profile.objects.get_or_create(user=request.user)
    submitted = request.method == "POST"
    data = request.POST if submitted else None
    files = request.FILES if submitted else None
    user_form = UserUpdateForm(data, instance=request.user)
    profile_form = ProfileUpdateForm(data, files, instance=user_profile)

    if submitted and user_form.is_valid() and profile_form.is_valid():
        update_profile(user_form, profile_form)
        messages.success(request, "Your account has been updated!")
        return redirect("profile")

    context = {"u_form": user_form, "p_form": profile_form}
    return render(request, "users/profile.html", context)


def _daily_stats(played, won):
    """Préparer une ligne par jour, y compris les jours sans activité."""
    if not played:
        return []

    dates = list(played) + list(won)
    day = min(dates)
    last_day = max(dates)
    # Les deux séries utilisent la même échelle pour comparer les hauteurs.
    highest = max(list(played.values()) + list(won.values()))
    rows = []
    while day <= last_day:
        rows.append({
            "date": day,
            "played": played[day],
            "won": won[day],
            "played_height": played[day] * CHART_HEIGHT / highest,
            "won_height": won[day] * CHART_HEIGHT / highest,
        })
        day += timedelta(days=1)
    return rows


def public_profile(request, user_id):
    player_user = get_object_or_404(get_user_model(), pk=user_id)
    participations = (
        GamePlayer.objects.filter(user=player_user)
        .select_related("game")
        .prefetch_related("game__game_players")
    )

    # Counter renvoie zéro pour une date encore absente du compteur.
    played = Counter()
    won = Counter()
    for participation in participations:
        played[timezone.localdate(participation.joined_at)] += 1
        game = participation.game
        if game.status != Game.Status.FINISHED or not game.finished_at:
            continue
        # Une partie peut se terminer un autre jour que celui de l'inscription.
        if game_winner(game.game_players.all()) == participation:
            won[timezone.localdate(game.finished_at)] += 1

    context = {
        "player_user": player_user,
        "daily_stats": _daily_stats(played, won),
        "games_played": sum(played.values()),
        "games_won": sum(won.values()),
    }
    return render(request, "users/public_profile.html", context)
