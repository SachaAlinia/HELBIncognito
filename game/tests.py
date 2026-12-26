"""Vérifie les règles du jeu, de la première inscription à la fin de partie."""
# Noms des participants et simulation du temps clarifiés avec OpenAI Codex.

from datetime import timedelta
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from . import services
from .models import Game, GamePlayer, Message, Vote


class GameRulesTests(TestCase):
    def setUp(self):
        self.alice = get_user_model().objects.create_user("alice")
        self.bob = get_user_model().objects.create_user("bob")
        self.game = Game.objects.create(name="Test", creator=self.alice, total_rounds=1)
        # Le seuil par défaut est de deux joueurs. Bob déclenche donc la première manche.
        self.alice_player = services.join_game(self.game.pk, self.alice)
        self.assertFalse(self.game.rounds.exists())
        self.bob_player = services.join_game(self.game.pk, self.bob)
        self.round = self.game.rounds.get()

    def close_round(self):
        # Avancer l'heure donnée au service évite d'attendre deux minutes par test.
        end = self.round.started_at + timedelta(seconds=self.game.round_duration_seconds + 1)
        return services.advance_game(self.game.pk, end)

    def test_duplicate_join_and_aliases(self):
        services.join_game(self.game.pk, self.alice)
        self.assertEqual(self.game.game_players.count(), 2)
        aliases = self.round.aliases.values_list("alias", flat=True)
        self.assertEqual(len(set(aliases)), 2)

    def test_first_message_requires_vote_and_both_are_atomic(self):
        with self.assertRaises(ValidationError):
            services.send_message(self.game.pk, self.alice, self.round.pk, "No vote")
        with self.assertRaises(ValidationError):
            services.send_message(self.game.pk, self.alice, self.round.pk, "Bad vote", target_id=self.alice_player.pk)
        self.assertFalse(Message.objects.exists())
        self.assertFalse(Vote.objects.exists())
        services.send_message(self.game.pk, self.alice, self.round.pk, "Hello", target_id=self.bob_player.pk)
        third = services.join_game(self.game.pk, get_user_model().objects.create_user("third-voter"))
        with self.assertRaises(ValidationError):
            services.send_message(self.game.pk, self.alice, self.round.pk, "Too soon", target_id=third.pk)
        self.assertEqual(Vote.objects.get(voter=self.alice_player).target_id, self.bob_player.pk)

    def test_solo_message_needs_vote_when_opponent_arrives(self):
        solo = Game.objects.create(name="Solo", creator=self.alice, min_players=1, message_cooldown_seconds=0)
        solo_player = services.join_game(solo.pk, self.alice)
        solo_round = solo.rounds.get()
        services.send_message(solo.pk, self.alice, solo_round.pk, "Alone")
        opponent = services.join_game(solo.pk, self.bob)
        with self.assertRaises(ValidationError):
            services.send_message(solo.pk, self.alice, solo_round.pk, "Need vote")
        services.send_message(solo.pk, self.alice, solo_round.pk, "Now vote", target_id=opponent.pk)
        self.assertEqual(solo_round.votes.get(voter=solo_player).target_id, opponent.pk)

    def test_late_join_gets_alias(self):
        user = get_user_model().objects.create_user("late")
        player = services.join_game(self.game.pk, user)
        self.assertTrue(self.round.aliases.filter(player=player).exists())

    def test_cooldown_and_length(self):
        services.send_message(self.game.pk, self.alice, self.round.pk, "Hello", target_id=self.bob_player.pk)
        for user, content in [(self.alice, "Again"), (self.bob, "a" * 181), (self.bob, " ")]:
            with self.assertRaises(ValidationError):
                services.send_message(self.game.pk, user, self.round.pk, content)

    def test_vote_rules_and_update(self):
        with self.assertRaises(ValidationError):
            services.cast_vote(self.game.pk, self.alice, self.round.pk, self.bob_player.pk)
        services.send_message(self.game.pk, self.alice, self.round.pk, "Hello", target_id=self.bob_player.pk)
        with self.assertRaises(ValidationError):
            services.cast_vote(self.game.pk, self.alice, self.round.pk, self.alice_player.pk)
        player = services.join_game(self.game.pk, get_user_model().objects.create_user("third"))
        services.cast_vote(self.game.pk, self.alice, self.round.pk, self.bob_player.pk)
        services.cast_vote(self.game.pk, self.alice, self.round.pk, player.pk)
        self.assertEqual(self.round.votes.count(), 1)
        self.assertEqual(self.round.votes.get().target_id, player.pk)

    def test_winner_awarded_once(self):
        services.send_message(self.game.pk, self.alice, self.round.pk, "Hello", target_id=self.bob_player.pk)
        services.cast_vote(self.game.pk, self.alice, self.round.pk, self.bob_player.pk)
        # Le minuteur et une page ouverte peuvent constater la même fin de manche.
        self.close_round()
        self.close_round()
        self.bob_player.refresh_from_db()
        self.assertEqual(self.bob_player.total_score, 1)

    def test_tie(self):
        for user, target in [(self.alice, self.bob_player), (self.bob, self.alice_player)]:
            services.send_message(self.game.pk, user, self.round.pk, "Hello", target_id=target.pk)
            services.cast_vote(self.game.pk, user, self.round.pk, target.pk)
        self.close_round()
        self.round.refresh_from_db()
        self.assertIsNone(self.round.winner)
        self.assertFalse(self.game.game_players.exclude(total_score=0).exists())

    def test_abstention(self):
        # On simule un vote enregistré sans message pour vérifier le décompte final.
        Vote.objects.create(round=self.round, voter=self.alice_player, target=self.bob_player)
        self.close_round()
        self.round.refresh_from_db()
        self.assertIsNone(self.round.winner)

    def test_expired_round(self):
        expired_at = self.round.started_at + timedelta(seconds=self.game.round_duration_seconds + 1)
        with patch("game.services.timezone.now", return_value=expired_at):
            with self.assertRaises(ValidationError):
                services.send_message(self.game.pk, self.alice, self.round.pk, "Too late")
        self.assertFalse(Message.objects.exists())

    def test_foreign_target(self):
        other = Game.objects.create(name="Other", creator=self.alice)
        outsider = GamePlayer.objects.create(game=other, user=self.bob)
        services.send_message(self.game.pk, self.alice, self.round.pk, "Hello", target_id=self.bob_player.pk)
        with self.assertRaises(ValidationError):
            services.cast_vote(self.game.pk, self.alice, self.round.pk, outsider.pk)

    def test_next_round_and_stale_form(self):
        self.game.total_rounds = 2
        self.game.save(update_fields=["total_rounds"])
        next_round = self.close_round()
        self.assertEqual(next_round.number, 2)
        self.assertEqual(next_round.aliases.count(), 2)
        with self.assertRaises(ValidationError):
            services.send_message(self.game.pk, self.alice, self.round.pk, "Old form")

    def test_pages_and_private_feed(self):
        self.client.force_login(self.alice)
        services.send_message(self.game.pk, self.alice, self.round.pk, "Hello", target_id=self.bob_player.pk)
        self.assertEqual(self.client.get(reverse("game-detail", args=[self.game.pk])).status_code, 200)
        response = self.client.get(reverse("game-state", args=[self.game.pk]))
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, "alice")
        self.assertContains(response, "Hello")
        self.assertEqual(self.client.get(reverse("game-join", args=[self.game.pk])).status_code, 405)

    def test_finished_join(self):
        self.close_round()
        with self.assertRaises(ValidationError):
            services.join_game(self.game.pk, self.alice)

    def test_account_and_creation_pages(self):
        for name in ["login", "register", "game-home"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200)
        self.client.force_login(self.alice)
        response = self.client.get(reverse("game-create"))
        duration = response.context["form"]["round_duration_seconds"]
        self.assertIn('min="60"', duration.as_widget())
        self.assertIn('max="1800"', duration.as_widget())
        data = {
            "name": "Solo", "short_description": "Created through the form",
            "total_rounds": 1,
            "message_cooldown_seconds": 5, "max_message_length": 180, "min_players": 1,
        }
        for seconds in (59, 1801):
            with self.subTest(seconds=seconds):
                response = self.client.post(reverse("game-create"), {**data, "round_duration_seconds": seconds})
                self.assertIn("round_duration_seconds", response.context["form"].errors)
                self.assertFalse(Game.objects.filter(name="Solo").exists())
        for seconds in (60, 1800):
            with self.subTest(seconds=seconds):
                response = self.client.post(reverse("game-create"), {**data, "round_duration_seconds": seconds})
                self.assertEqual(response.status_code, 302)
                game = Game.objects.get(name="Solo", round_duration_seconds=seconds)
                self.assertEqual(game.creator, self.alice)
                self.assertEqual(game.rounds.count(), 1)
