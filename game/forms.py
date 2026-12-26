"""Valide les paramètres du jeu, les scripts et les réglages des agents."""
# Sélection des modèles et assemblage des consignes simplifiés avec OpenAI Codex.

from django import forms

from agents.providers import MAX_PROMPT_LENGTH, MODEL_CHOICES, provider_status
from agents.services import combine_prompt
from .models import (
    DEFAULT_ROUND_DURATION_SECONDS,
    MAX_ROUND_DURATION_SECONDS,
    MIN_ROUND_DURATION_SECONDS,
    Game,
    GamePlayer,
    Script,
)


class GameForm(forms.ModelForm):
    # Le navigateur et Django vérifient les mêmes limites de durée.
    round_duration_seconds = forms.IntegerField(
        initial=DEFAULT_ROUND_DURATION_SECONDS,
        min_value=MIN_ROUND_DURATION_SECONDS,
        max_value=MAX_ROUND_DURATION_SECONDS,
        help_text="Choose 1 to 30 minutes (60 to 1800 seconds).",
    )

    class Meta:
        model = Game
        fields = [
            "name",
            "short_description",
            "total_rounds",
            "round_duration_seconds",
            "message_cooldown_seconds",
            "max_message_length",
            "min_players",
        ]


class ScriptForm(forms.ModelForm):
    class Meta:
        model = Script
        fields = ["title", "content"]
        widgets = {"content": forms.Textarea(attrs={"rows": 7})}


class AgentConfigForm(forms.ModelForm):
    script = forms.ModelChoiceField(
        queryset=Script.objects.none(),
        required=False,
        label="Reusable script (prepended to the prompt)",
    )
    ai_model_name = forms.ChoiceField(label="Model", required=False)
    ai_prompt = forms.CharField(
        label="Prompt",
        required=False,
        max_length=MAX_PROMPT_LENGTH,
        widget=forms.Textarea(attrs={"rows": 5}),
        help_text=(
            "Maximum 2,000 characters including any selected script. The script is copied when "
            "you save; later script edits do not change the running agent."
        ),
    )

    class Meta:
        model = GamePlayer
        fields = ["ai_enabled", "ai_agent_type", "ai_model_name", "ai_prompt"]
        labels = {"ai_enabled": "Enable agent", "ai_agent_type": "Provider"}

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        # Django refusera aussi un identifiant de script appartenant à un autre compte.
        self.fields["script"].queryset = user.scripts.order_by("title", "pk")
        self.model_choices = MODEL_CHOICES
        self.provider_readiness = {key: provider_status(key) for key in MODEL_CHOICES}

        # Au premier affichage, reprendre le fournisseur enregistré. Après un envoi,
        # valider le modèle choisi avec le fournisseur reçu dans le formulaire.
        agent_type = self.instance.ai_agent_type
        if self.is_bound:
            agent_type = self.data.get("ai_agent_type")
        choices = MODEL_CHOICES.get(agent_type, [])
        self.fields["ai_model_name"].choices = [("", "Select a model")] + choices

    def clean(self):
        cleaned = super().clean()
        if cleaned.get("ai_enabled") and not cleaned.get("ai_model_name"):
            self.add_error("ai_model_name", "Select a model before enabling the agent.")

        # Incognito conserve une copie du script au début des consignes personnelles.
        script = cleaned.get("script")
        if script:
            instructions = script.content.strip()
            prompt = cleaned.get("ai_prompt", "").strip()
            cleaned["ai_prompt"] = combine_prompt(instructions, prompt)

        if len(cleaned.get("ai_prompt", "")) > MAX_PROMPT_LENGTH:
            self.add_error("ai_prompt", "The prompt including the selected script must be at most 2,000 characters.")
        return cleaned
