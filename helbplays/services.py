"""Coordonne les actions d'un compte HELBPlays partagé entre l'humain et l'agent."""
# Réorganisation des contrôles, de la planification et des envois avec OpenAI Codex.

import uuid
from datetime import timedelta

from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from agents import providers
from agents.services import PROMPT_SEPARATOR, combine_prompt
from . import client, protocol
from .models import GatewayState, PokeClashAgent

LEASE_MINUTES = 5
MAX_FAILURE_COUNT = 8
MAX_RETRY_SECONDS = 1800
SCRIPT_LENGTH = 800
# Les deux retours à la ligne comptent aussi dans la limite de 2 000 caractères.
PROMPT_LENGTH = providers.MAX_PROMPT_LENGTH - SCRIPT_LENGTH - len(PROMPT_SEPARATOR)
SETUP_REQUIRED = "Configure HELBPLAYS_UID and HELBPLAYS_KEY on the server first."
AGENT_BUSY = "An agent decision is already in progress."
ACCOUNT_BUSY = "Another agent controls the configured account."
GENERATING = "Generating a decision…"


def can_control(user):
    """Le titulaire désigné contrôle le compte. Par défaut, ce droit revient au staff."""
    if not user.is_authenticated or not user.is_active:
        return False
    owner = settings.HELBPLAYS_OWNER_USERNAME
    if owner:
        return user.get_username() == owner
    return user.is_staff


def account_ready():
    return bool(settings.HELBPLAYS_UID and settings.HELBPLAYS_KEY)


def _gateway():
    """Verrouiller la ligne commune à toutes les tentatives d'envoi."""
    # Sur SQLite, commencer par une écriture évite que deux processus lisent
    # le même délai puis tentent tous les deux d'envoyer un message.
    GatewayState.objects.filter(pk=1).update(id=1)
    state, _ = GatewayState.objects.select_for_update().get_or_create(pk=1)
    return state


def _cooldown(state, now):
    delay = max(protocol.MIN_INTERVAL_SECONDS, settings.HELBPLAYS_COOLDOWN_SECONDS)
    if state.last_attempt_at and now < state.last_attempt_at + timedelta(seconds=delay):
        raise ValidationError(f"Wait {delay} seconds between sending attempts.")


def _validate_message(content):
    if not isinstance(content, str) or not content.strip():
        raise ValidationError("Enter a message.")
    if len(content) > protocol.MAX_MESSAGE_LENGTH:
        raise ValidationError("Messages must be at most 2000 characters.")


def send_message(user, content):
    """Un envoi manuel est prioritaire sur une décision encore en calcul."""
    if not can_control(user):
        raise PermissionDenied
    _validate_message(content)
    if not account_ready():
        raise client.ChatUnavailable(SETUP_REQUIRED)

    with transaction.atomic():
        state = _gateway()
        now = timezone.now()
        _cooldown(state, now)
        state.last_attempt_at = now
        state.clear_lease()
        state.save()

    # Le délai court dès la tentative. Le serveur distant peut recevoir le message
    # même si sa réponse arrive trop tard.
    return client.send_message(content)


def _select_active_agent(state, agent, enabled):
    """Une seule automatisation peut piloter le compte à la fois."""
    if not enabled:
        if state.active_agent_id == agent.pk:
            state.active_agent = None
        return

    if not account_ready():
        raise ValidationError("Configure HELBPLAYS_UID and HELBPLAYS_KEY before enabling the agent.")
    other = state.active_agent
    if other and other.pk != agent.pk and other.enabled and can_control(other.owner):
        raise ValidationError("Another owner already controls the configured account. Disable that agent first.")
    state.active_agent = agent


@transaction.atomic
def save_agent(user, cleaned_data):
    if not can_control(user):
        raise PermissionDenied
    state = _gateway()
    agent, _ = PokeClashAgent.objects.get_or_create(owner=user)
    _select_active_agent(state, agent, cleaned_data["enabled"])

    script = cleaned_data.get("script")
    if script and script.owner_id != user.pk:
        raise ValidationError("Choose one of your own scripts.")
    agent.enabled = cleaned_data["enabled"]
    agent.agent_type = cleaned_data["agent_type"]
    agent.model_name = cleaned_data["model_name"]
    agent.prompt = cleaned_data["prompt"]
    agent.script = script
    agent.interval_seconds = cleaned_data["interval_seconds"]

    # Tout calcul commencé avec les anciens réglages devient obsolète.
    agent.revision += 1
    agent.next_run_at = timezone.now()
    agent.failure_count = 0
    agent.run_requested = False
    agent.last_result = "Configuration saved. Run the worker to process enabled agents."
    agent.save()
    state.clear_lease()
    state.save()
    return agent


@transaction.atomic
def request_agent_run(user):
    """Mettre une demande en attente. Le processus run_agents l'exécutera ensuite."""
    if not can_control(user):
        raise PermissionDenied
    state = _gateway()
    agent = PokeClashAgent.objects.filter(owner=user).first()
    if not agent:
        raise ValidationError("Save your agent settings first.")
    if not account_ready():
        raise ValidationError(SETUP_REQUIRED)
    if state.controlled_by_other(agent):
        raise ValidationError(ACCOUNT_BUSY)

    now = timezone.now()
    _cooldown(state, now)
    if state.has_active_lease(now):
        raise ValidationError(AGENT_BUSY)
    if agent.failure_count and agent.next_run_at and agent.next_run_at > now:
        raise ValidationError("The agent is waiting after an error. Try again after its next eligible attempt.")

    agent.run_requested = True
    agent.next_run_at = now
    agent.last_result = "One decision queued. Start the worker to process it."
    agent.save(update_fields=["run_requested", "next_run_at", "last_result"])


def _decision_configuration(agent):
    # Le script peut être modifié sans changer d'identifiant ni de révision de l'agent.
    script = agent.script
    if script and script.owner_id != agent.owner_id:
        raise ValidationError("The selected script must belong to this account owner.")
    return {
        "revision": agent.revision,
        "agent_type": agent.agent_type,
        "model_name": agent.model_name,
        "prompt": agent.prompt,
        "script_id": agent.script_id,
        "script_content": script.content if script else "",
        "interval_seconds": agent.interval_seconds,
    }


def _reserve_decision(state, agent, manual_run):
    """Vérifier que l'agent peut jouer et lui réserver le compte pendant le calcul."""
    now = timezone.now()
    if not manual_run and not state.is_automatic_agent(agent):
        raise ValidationError("Agent is disabled.")
    if state.controlled_by_other(agent):
        raise ValidationError(ACCOUNT_BUSY)
    if not account_ready():
        raise ValidationError(SETUP_REQUIRED)
    if state.has_active_lease(now):
        raise ValidationError(AGENT_BUSY)
    if not manual_run and agent.next_run_at and agent.next_run_at > now:
        raise ValidationError("Agent is waiting for its next scheduled decision.")
    _cooldown(state, now)
    configuration = _decision_configuration(agent)

    state.lease_token = uuid.uuid4().hex
    state.lease_expires_at = now + timedelta(minutes=LEASE_MINUTES)
    state.save()
    agent.last_run_at = now
    agent.run_requested = False
    agent.next_run_at = state.lease_expires_at
    agent.last_result = GENERATING
    agent.save(update_fields=["last_run_at", "next_run_at", "last_result", "run_requested"])
    return configuration


def _generate_message(configuration):
    """Soumettre au modèle les règles, les observations récentes et la stratégie du joueur."""
    context = {
        "game": "pokeclash",
        "rules": protocol.RULES,
        "max_message_length": protocol.AGENT_MESSAGE_LENGTH,
        "allowed_target_ids": [],
    }
    context.update(protocol.observations(client.read_chat()))

    script = configuration["script_content"][:SCRIPT_LENGTH]
    strategy = configuration["prompt"][:PROMPT_LENGTH]
    prompt = combine_prompt(script, strategy)
    decision = providers.generate_decision(
        configuration["agent_type"], configuration["model_name"], prompt, context
    )

    content = decision.message
    if not content:
        return ""
    _validate_message(content)
    # Le joueur peut envoyer reset manuellement. L'agent ne le fait jamais.
    if content.strip().casefold() == "reset":
        raise ValidationError("Automated reset messages are blocked. Use manual sending for an intentional reset.")
    return content


@transaction.atomic
def _reserve_send(agent_id, token, configuration, manual_run):
    """Relire les réglages et réserver le délai juste avant l'envoi."""
    state = _gateway()
    agent = PokeClashAgent.objects.select_related("owner", "script").get(pk=agent_id)
    now = timezone.now()
    if state.lease_token != token or not state.has_active_lease(now):
        return False
    if _decision_configuration(agent) != configuration or not can_control(agent.owner):
        return False
    if not manual_run and not state.is_automatic_agent(agent):
        return False
    if not account_ready():
        raise client.ChatUnavailable("Configure the external account on the server first.")

    _cooldown(state, now)
    state.last_attempt_at = now
    state.save(update_fields=["last_attempt_at"])
    return True


@transaction.atomic
def _finish(agent_id, token, result, failed=False):
    """Enregistrer le résultat et fixer la prochaine date de passage de l'agent."""
    state = _gateway()
    if state.lease_token and state.lease_token != token:
        # Un autre processus a déjà repris le compte.
        return
    if not state.lease_token:
        # Une action manuelle a annulé le calcul. Une nouvelle configuration
        # a son propre statut, dont il faut préserver le texte.
        previous = PokeClashAgent.objects.filter(pk=agent_id, last_result=GENERATING).first()
        if previous:
            previous.last_result = "Decision superseded by a manual action."
            delay = max(protocol.MIN_INTERVAL_SECONDS, previous.interval_seconds)
            previous.next_run_at = timezone.now() + timedelta(seconds=delay)
            previous.save(update_fields=["last_result", "next_run_at"])
        return

    agent = PokeClashAgent.objects.get(pk=agent_id)
    delay = max(protocol.MIN_INTERVAL_SECONDS, agent.interval_seconds)
    if failed:
        agent.failure_count = min(agent.failure_count + 1, MAX_FAILURE_COUNT)
        delay *= 2 ** agent.failure_count
    else:
        agent.failure_count = 0

    agent.next_run_at = timezone.now() + timedelta(seconds=min(MAX_RETRY_SECONDS, delay))
    agent.last_result = result
    agent.save(update_fields=["failure_count", "next_run_at", "last_result"])
    state.clear_lease()
    state.save(update_fields=["lease_token", "lease_expires_at"])


def run_pokeclash_agent(owner_id, *, manual_run=False):
    """Réserver le compte, calculer une décision, puis vérifier et envoyer le message."""
    with transaction.atomic():
        state = _gateway()
        agent = PokeClashAgent.objects.select_related("owner", "script").filter(owner_id=owner_id).first()
        if not agent or not can_control(agent.owner):
            return "Account owner is not authorized."
        manual_run = manual_run or agent.run_requested
        try:
            configuration = _reserve_decision(state, agent, manual_run)
        except ValidationError as error:
            return error.messages[0]
        token = state.lease_token

    # Les appels réseau et le calcul du modèle se font hors de la transaction.
    try:
        content = _generate_message(configuration)
        if not content:
            result = "Agent chose to wait."
        elif not _reserve_send(agent.pk, token, configuration, manual_run):
            result = "Configuration changed or the decision lease expired; decision discarded."
        else:
            client.send_message(content)
            result = "Request sent. Check the chat for confirmation."
    except providers.AgentProviderError:
        result = "Model unavailable or invalid response. Check provider setup; retry is delayed."
    except client.ChatUnavailable:
        result = "External chat unavailable. Delivery may be uncertain; no send is retried."
    except ValidationError as error:
        result = error.messages[0]
    except Exception:
        result = "Agent decision failed. Check server setup; retry is delayed."
    else:
        _finish(agent.pk, token, result)
        return result

    _finish(agent.pk, token, result, failed=True)
    return result


def run_pokeclash_agents(limit=10):
    requested = Q(enabled=True) | Q(run_requested=True)
    due = Q(next_run_at__isnull=True) | Q(next_run_at__lte=timezone.now())
    agents = PokeClashAgent.objects.filter(requested, due)
    # Figer la liste avant de modifier les dates des agents pendant la boucle.
    owners = list(agents.values_list("owner_id", flat=True)[:limit])
    return [run_pokeclash_agent(owner_id) for owner_id in owners]
