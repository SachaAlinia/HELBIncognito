"""Vérifie les formulaires du jeu et les accès privés avec le client HTTP de Django."""
# Scénarios de test et noms des participants clarifiés avec OpenAI Codex.

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from agents.providers import MODEL_CHOICES
from . import services
from .models import Game, Script


class GameInterfaceTests(TestCase):
    def setUp(self):
        self.alice = get_user_model().objects.create_user("alice")
        self.bob = get_user_model().objects.create_user("bob")
        self.game = Game.objects.create(name="Interface", creator=self.alice, total_rounds=2)
        self.alice_player = services.join_game(self.game.pk, self.alice)
        self.bob_player = services.join_game(self.game.pk, self.bob)
        self.round = self.game.rounds.get()
        self.client.force_login(self.alice)

    def test_script_library_crud_and_ownership(self):
        secret = Script.objects.create(owner=self.bob, title="Private", content="Do not expose")
        # Le propriétaire fourni par le navigateur ne peut pas remplacer le compte connecté.
        data = {"title": "Helpful", "content": "Be concise", "owner": self.bob.pk}
        response = self.client.post(reverse("script-create"), data)
        self.assertRedirects(response, reverse("script-list"))
        own = Script.objects.get(title="Helpful")
        self.assertEqual(own.owner, self.alice)
        self.assertNotContains(self.client.get(reverse("script-list")), "Do not expose")
        for route in ["script-edit", "script-delete"]:
            url = reverse(route, args=[secret.pk])
            response = self.client.post(url, {"title": "Changed", "content": "Changed"})
            self.assertEqual(response.status_code, 404)
        self.assertEqual(self.client.get(reverse("script-delete", args=[own.pk])).status_code, 405)
        self.client.post(reverse("script-edit", args=[own.pk]), {"title": "Updated", "content": "New prompt"})
        own.refresh_from_db()
        self.assertEqual(own.content, "New prompt")
        self.client.post(reverse("script-delete", args=[own.pk]))
        self.assertFalse(Script.objects.filter(pk=own.pk).exists())

    def config(self, **changes):
        data = {
            "ai_enabled": "on",
            "ai_agent_type": "local",
            "ai_model_name": MODEL_CHOICES["local"][0][0],
            "ai_prompt": "Personal prompt",
        }
        data.update(changes)
        return self.client.post(reverse("game-agent", args=[self.game.pk]), data)

    def test_config_owned_player_script_copy_and_revision(self):
        script = Script.objects.create(owner=self.alice, title="Own", content="Script prompt")
        self.alice_player.ai_lease_token = "active-lease"
        self.alice_player.ai_last_error = "Old failure"
        self.alice_player.ai_failure_count = 3
        self.alice_player.ai_next_run_at = timezone.now() + timedelta(minutes=5)
        self.alice_player.save()
        self.config(script=script.pk, player_id=self.bob_player.pk)
        self.alice_player.refresh_from_db()
        self.bob_player.refresh_from_db()
        self.assertTrue(self.alice_player.ai_enabled)
        self.assertFalse(self.bob_player.ai_enabled)
        self.assertEqual(self.alice_player.ai_prompt, "Script prompt\n\nPersonal prompt")
        self.assertEqual(self.alice_player.ai_config_revision, 1)
        self.assertEqual(self.alice_player.ai_last_error, "")
        self.assertIsNone(self.alice_player.ai_next_run_at)
        self.assertEqual(self.alice_player.ai_failure_count, 0)
        self.assertEqual(self.alice_player.ai_lease_token, "active-lease")
        self.client.post(reverse("game-agent", args=[self.game.pk]), {"action": "stop"})
        self.alice_player.refresh_from_db()
        self.assertFalse(self.alice_player.ai_enabled)
        self.assertEqual(self.alice_player.ai_config_revision, 2)
        self.assertEqual(self.alice_player.ai_lease_token, "active-lease")

    def test_original_smollm_is_selectable(self):
        model = "HuggingFaceTB/SmolLM-135M-Instruct"
        self.config(ai_model_name=model)
        self.alice_player.refresh_from_db()
        self.assertEqual(self.alice_player.ai_model_name, model)

    def test_foreign_script_and_cross_provider_model_rejected(self):
        script = Script.objects.create(owner=self.bob, title="Foreign", content="Secret")
        self.config(script=script.pk)
        self.alice_player.refresh_from_db()
        self.assertFalse(self.alice_player.ai_enabled)
        self.config(ai_agent_type="api", ai_model_name=MODEL_CHOICES["local"][0][0])
        self.alice_player.refresh_from_db()
        self.assertFalse(self.alice_player.ai_enabled)
        self.assertEqual(self.alice_player.ai_prompt, "")

    def test_script_plus_prompt_limit_and_api_switch(self):
        script = Script.objects.create(owner=self.alice, title="Long", content="s" * 1990)
        self.config(script=script.pk, ai_prompt="p" * 20)
        self.alice_player.refresh_from_db()
        self.assertFalse(self.alice_player.ai_enabled)
        self.config(ai_agent_type="api", ai_model_name=MODEL_CHOICES["api"][0][0])
        self.alice_player.refresh_from_db()
        self.assertTrue(self.alice_player.ai_enabled)
        self.assertEqual(self.alice_player.ai_agent_type, "api")
        self.assertEqual(self.alice_player.ai_model_name, MODEL_CHOICES["api"][0][0])

    def test_poll_status_is_scoped_to_current_player(self):
        self.alice_player.ai_last_error = "Alice status"
        self.alice_player.save(update_fields=["ai_last_error"])
        self.bob_player.ai_last_error = "Bob private status"
        self.bob_player.save(update_fields=["ai_last_error"])
        response = self.client.get(reverse("game-state", args=[self.game.pk]))
        self.assertEqual(response.json()["own_agent"]["error"], "Alice status")
        self.assertNotContains(response, "Bob private status")

    def test_agent_nonplayer_and_get_rejected_and_csrf_required(self):
        url = reverse("game-agent", args=[self.game.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        outsider = get_user_model().objects.create_user("outsider")
        self.client.force_login(outsider)
        self.assertEqual(self.client.post(url, {"action": "stop"}).status_code, 404)
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.force_login(self.alice)
        self.assertEqual(csrf_client.post(url, {"action": "stop"}).status_code, 403)

    def test_message_vote_ui_and_current_alias(self):
        url = reverse("game-action", args=[self.game.pk])
        data = {"round_id": self.round.pk, "action": "message", "content": "Hello"}
        self.client.post(url, data)
        self.assertFalse(self.round.messages.exists())
        # Un identifiant de base de données ne remplace jamais l'alias affiché.
        self.client.post(url, {**data, "target": self.bob_player.pk})
        self.assertFalse(self.round.messages.exists())
        alias = self.round.aliases.get(player=self.bob_player).alias
        self.client.post(url, {**data, "target": alias})
        self.assertEqual(self.round.messages.count(), 1)
        self.assertEqual(self.round.votes.get(voter=self.alice_player).target_id, self.bob_player.pk)
        response = self.client.get(reverse("game-detail", args=[self.game.pk]))
        self.assertContains(response, f'name="target" value="{alias}"')
        self.assertNotContains(response, f'name="target" value="{self.bob_player.pk}"')
        self.client.post(url, {**data, "action": "vote", "target": alias})
        self.assertContains(response, "round-countdown")
        self.assertContains(response, self.round.aliases.get(player=self.alice_player).alias)
        self.assertEqual(response.context["vote_alias"], self.round.aliases.get(player=self.bob_player).alias)
        self.assertContains(response, reverse("public-profile", args=[self.bob.pk]))

    def test_history_preserves_zero_and_nonparticipation(self):
        services.send_message(self.game.pk, self.alice, self.round.pk, "Hello", target_id=self.bob_player.pk)
        end = self.round.started_at + timedelta(seconds=self.game.round_duration_seconds + 1)
        services.advance_game(self.game.pk, end)
        late = get_user_model().objects.create_user("late")
        late_player = services.join_game(self.game.pk, late)
        response = self.client.get(reverse("game-detail", args=[self.game.pk]))
        scores = {score["player"].pk: score for score in response.context["history"][0]["scores"]}
        self.assertTrue(scores[self.alice_player.pk]["participated"])
        self.assertEqual(scores[self.alice_player.pk]["points"], 0)
        self.assertEqual(scores[self.bob_player.pk]["points"], 1)
        self.assertFalse(scores[late_player.pk]["participated"])
        self.assertContains(response, "Did not participate")
