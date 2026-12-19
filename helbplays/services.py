# Coordonne les envois manuels et automatisés pour respecter les délais du compte partagé.
"""One shared account, cooldown and inference lease for human and model actions."""
import os
import uuid
from datetime import timedelta
from django.conf import settings
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import models, transaction
from django.utils import timezone
from . import client, protocol
from .models import GatewayState, PokeClashAgent


def can_control(user):
    owner = getattr(settings, "HELBPLAYS_OWNER_USERNAME", os.environ.get("HELBPLAYS_OWNER_USERNAME", ""))
    return bool(user.is_authenticated and user.is_active and
                (user.get_username() == owner if owner else user.is_staff))


def account_ready():
    return bool(settings.HELBPLAYS_UID and settings.HELBPLAYS_KEY)


def _gateway():
    GatewayState.objects.get_or_create(pk=1)
    GatewayState.objects.filter(pk=1).update(id=1)				# Cette écriture force le verrou SQLite.
    return GatewayState.objects.select_for_update().get(pk=1)				# PostgreSQL verrouille la ligne du compte.


def _cooldown(state, now):
    delay = max(10, settings.HELBPLAYS_COOLDOWN_SECONDS)
    if state.last_attempt_at and now < state.last_attempt_at + timedelta(seconds=delay):
        raise ValidationError(f"Wait {delay} seconds between sending attempts.")


def _validate_message(content):
    if not isinstance(content, str) or not content.strip():
        raise ValidationError("Enter a message.")
    if len(content) > 2000:
        raise ValidationError("Messages must be at most 2000 characters.")


def send_message(user, content):
    if not can_control(user):
        raise PermissionDenied
    _validate_message(content)
    if not account_ready():
        raise client.ChatUnavailable("Configure HELBPLAYS_UID and HELBPLAYS_KEY on the server first.")
    with transaction.atomic():
        state = _gateway()
        now = timezone.now()
        _cooldown(state, now)
        state.last_attempt_at = now
        state.lease_token = ""				# Un envoi manuel annule la décision en cours.
        state.lease_expires_at = None
        state.save()
    return client.send_message(content)				# Le délai est réservé avant l’appel, car un message peut arriver malgré un timeout.


def save_agent(user, cleaned_data):
    if not can_control(user):
        raise PermissionDenied
    with transaction.atomic():
        state = _gateway()
        agent, _ = PokeClashAgent.objects.get_or_create(owner=user)
        if cleaned_data["enabled"]:
            if not account_ready():
                raise ValidationError("Configure HELBPLAYS_UID and HELBPLAYS_KEY before enabling the agent.")
            if state.active_agent_id and state.active_agent_id != agent.pk:
                other = PokeClashAgent.objects.filter(pk=state.active_agent_id, enabled=True).first()
                if other and can_control(other.owner):
                    raise ValidationError("Another owner already controls the configured account. Disable that agent first.")
            state.active_agent = agent
        elif state.active_agent_id == agent.pk:
            state.active_agent = None
        script = cleaned_data.get("script")
        if script and script.owner_id != user.pk:
            raise ValidationError("Choose one of your own scripts.")
        for field in ("enabled", "agent_type", "model_name", "prompt", "script", "interval_seconds"):
            setattr(agent, field, cleaned_data[field])
        agent.revision += 1
        agent.next_run_at = timezone.now()
        agent.failure_count = 0
        agent.run_requested = False
        agent.last_result = "Configuration saved. Run the worker to process enabled agents."
        agent.save()
        state.lease_token = ""
        state.lease_expires_at = None
        state.save()
        return agent


def request_agent_run(user):
    """Queue one decision; HTTP never performs model inference."""
    if not can_control(user):
        raise PermissionDenied
    with transaction.atomic():
        state = _gateway()
        agent = PokeClashAgent.objects.filter(owner=user).first()
        if not agent:
            raise ValidationError("Save your agent settings first.")
        if not account_ready():
            raise ValidationError("Configure HELBPLAYS_UID and HELBPLAYS_KEY on the server first.")
        if state.active_agent_id and state.active_agent_id != agent.pk:
            raise ValidationError("Another agent controls the configured account.")
        now = timezone.now()
        _cooldown(state, now)
        if state.lease_token and state.lease_expires_at and state.lease_expires_at > now:
            raise ValidationError("An agent decision is already in progress.")
        if agent.failure_count and agent.next_run_at and agent.next_run_at > now:
            raise ValidationError("The agent is waiting after an error. Try again after its next eligible attempt.")
        agent.run_requested = True
        agent.next_run_at = now
        agent.last_result = "One decision queued. Start the worker to process it."
        agent.save(update_fields=["run_requested", "next_run_at", "last_result"])


def _decision_configuration(agent):
    script = agent.script
    if script and script.owner_id != agent.owner_id:
        raise ValidationError("The selected script must belong to this account owner.")
    return {
        "revision": agent.revision,				# Chaque sauvegarde de la configuration augmente cette révision.
        "agent_type": agent.agent_type,
        "model_name": agent.model_name,
        "prompt": agent.prompt,
        "script_id": script.pk if script else None,
        "script_content": script.content if script else "",				# Le texte du script peut changer en gardant le même identifiant.
        "interval_seconds": agent.interval_seconds,
    }


def _finish(agent_id, token, result, failed=False):
    with transaction.atomic():
        state = _gateway()
        if state.lease_token != token:
            if not state.lease_token:
                superseded = PokeClashAgent.objects.filter(pk=agent_id, last_result="Generating a decision…").first()
                if superseded:
                    superseded.last_result = "Decision superseded by a manual action."
                    superseded.next_run_at = timezone.now() + timedelta(seconds=max(10, superseded.interval_seconds))
                    superseded.save(update_fields=["last_result", "next_run_at"])
            return
        agent = PokeClashAgent.objects.get(pk=agent_id)
        agent.failure_count = min(agent.failure_count + 1, 8) if failed else 0
        delay = min(1800, max(10, agent.interval_seconds) * (2 ** agent.failure_count))
        agent.next_run_at = timezone.now() + timedelta(seconds=delay)
        agent.last_result = result
        agent.save(update_fields=["failure_count", "next_run_at", "last_result"])
        state.lease_token = ""
        state.lease_expires_at = None
        state.save(update_fields=["lease_token", "lease_expires_at"])


def run_pokeclash_agent(owner_id, *, manual_run=False):
    from agents import providers
    token = uuid.uuid4().hex
    with transaction.atomic():
        state = _gateway()
        agent = PokeClashAgent.objects.select_related("owner", "script").filter(owner_id=owner_id).first()
        now = timezone.now()
        if not agent or not can_control(agent.owner):
            return "Account owner is not authorized."
        manual_run = manual_run or agent.run_requested
        if not manual_run and (not agent.enabled or state.active_agent_id != agent.pk):
            return "Agent is disabled."
        if state.active_agent_id and state.active_agent_id != agent.pk:
            return "Another agent controls the configured account."
        if not account_ready():
            return "Configure HELBPLAYS_UID and HELBPLAYS_KEY on the server first."
        if state.lease_token and state.lease_expires_at and state.lease_expires_at > now:
            return "An agent decision is already in progress."
        if not manual_run and agent.next_run_at and agent.next_run_at > now:
            return "Agent is waiting for its next scheduled decision."
        try:
            _cooldown(state, now)
            configuration = _decision_configuration(agent)
        except ValidationError as error:
            return error.messages[0]
        state.lease_token = token				# Ce jeton réserve la décision à ce worker pendant la génération.
        state.lease_expires_at = now + timedelta(minutes=5)
        state.save()
        agent.last_run_at = now
        agent.run_requested = False
        agent.next_run_at = state.lease_expires_at
        agent.last_result = "Generating a decision…"
        agent.save(update_fields=["last_run_at", "next_run_at", "last_result", "run_requested"])
    try:
        context = {"game": "pokeclash", "rules": protocol.RULES, "max_message_length": 180,
                   "allowed_target_ids": []}
        context.update(protocol.observations(client.read_chat()))				# Les appels réseau se font après la libération du verrou de la base.
        script_instructions = configuration["script_content"][:800]
        agent_instructions = configuration["prompt"][:1198]
        prompt = "\n\n".join(part for part in (script_instructions, agent_instructions) if part)
        decision = providers.generate_decision(configuration["agent_type"], configuration["model_name"], prompt, context)
        content = decision.message
        if not content:
            _finish(agent.pk, token, "Agent chose to wait.")
            return "Agent chose to wait."
        _validate_message(content)
        if content.strip().casefold() == "reset":
            raise ValidationError("Automated reset messages are blocked. Use manual sending for an intentional reset.")
        with transaction.atomic():
            state = _gateway()
            current_agent = PokeClashAgent.objects.select_related("owner", "script").get(pk=agent.pk)				# L’agent et son script ont pu changer pendant la génération.
            now = timezone.now()
            can_send_decision = (
                state.lease_token == token
                and state.lease_expires_at is not None
                and state.lease_expires_at > now
                and _decision_configuration(current_agent) == configuration				# La comparaison porte sur toutes les valeurs du dictionnaire.
                and can_control(current_agent.owner)
                and (manual_run or (current_agent.enabled and state.active_agent_id == current_agent.pk))
            )
            if not can_send_decision:
                result = "Configuration changed or the decision lease expired; decision discarded."
                _finish(agent.pk, token, result)
                return result
            if not account_ready():
                raise client.ChatUnavailable("Configure the external account on the server first.")
            _cooldown(state, now)
            state.last_attempt_at = now				# On réserve le délai partagé avant de relâcher le verrou du compte.
            state.save(update_fields=["last_attempt_at"])
        client.send_message(content)				# Le jeton reste réservé pendant l’envoi et le délai s’applique aussi aux envois manuels.
        result = "Request sent. Check the chat for confirmation."
        _finish(agent.pk, token, result)
        return result
    except providers.AgentProviderError:
        result = "Model unavailable or invalid response. Check provider setup; retry is delayed."
    except client.ChatUnavailable:
        result = "External chat unavailable. Delivery may be uncertain; no send is retried."
    except ValidationError as error:
        result = error.messages[0]
    except Exception:
        result = "Agent decision failed. Check server setup; retry is delayed."
    _finish(agent.pk, token, result, failed=True)				# Enregistre un message d’erreur prévu pour l’interface et programme la prochaine tentative.
    return result


def run_pokeclash_agents(limit=10):
    now = timezone.now()
    owners = list(PokeClashAgent.objects.filter(models.Q(enabled=True) | models.Q(run_requested=True)).filter(
        models.Q(next_run_at__isnull=True) | models.Q(next_run_at__lte=now)
    ).values_list("owner_id", flat=True)[:limit])
    return [run_pokeclash_agent(owner_id) for owner_id in owners]
