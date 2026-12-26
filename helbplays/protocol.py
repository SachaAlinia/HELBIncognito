"""Lecture des messages publics de PokeClash et résumé pour l'agent."""
# Découpage des lignes et regroupement des derniers messages avec OpenAI Codex.

from collections import Counter

MIN_INTERVAL_SECONDS = 10
MAX_MESSAGES = 100
MAX_MESSAGE_LENGTH = 2000
MAX_LABEL_LENGTH = 100
AGENT_HISTORY_SIZE = 20
AGENT_MESSAGE_LENGTH = 180
AGENT_LABEL_LENGTH = 40
MAX_GROUPS = 8


def parse_chat(content, limit=MAX_MESSAGES):
    """Lire les lignes au format [identifiant;date;message] du service externe."""
    messages = []
    ignored = 0
    for line in content.splitlines():
        line = line.strip()
        if not line:
            continue
        if not (line.startswith("[") and line.endswith("]")):
            ignored += 1
            continue

        # Après les deux premiers séparateurs, les points-virgules font partie du texte.
        fields = line[1:-1].split(";", 2)
        if len(fields) != 3 or not fields[0].strip() or not fields[1].strip():
            ignored += 1
            continue
        uid, timestamp, message = fields
        messages.append({
            "uid": uid.strip()[:MAX_LABEL_LENGTH],
            "timestamp": timestamp.strip()[:MAX_LABEL_LENGTH],
            "message": message[:MAX_MESSAGE_LENGTH],
        })

    # Le flux peut commencer en milieu de manche. Il ne suffit donc pas à établir le score.
    return {
        "messages": messages[-limit:],
        "ignored_lines": ignored,
        "history_complete": False,
        "round_start": None,
        "scores": None,
    }


def observations(content):
    """Résumer les groupes visibles parmi les messages récents."""
    parsed = parse_chat(content, limit=AGENT_HISTORY_SIZE)
    latest = {}
    for entry in parsed["messages"]:
        # Chaque nouvel envoi remplace le précédent pour cet identifiant.
        # Comparer les textes exacts avant de raccourcir les extraits destinés au modèle.
        latest[entry["uid"]] = entry["message"]
        entry["uid"] = entry["uid"][:AGENT_LABEL_LENGTH]
        entry["timestamp"] = entry["timestamp"][:AGENT_LABEL_LENGTH]
        entry["message"] = entry["message"][:AGENT_MESSAGE_LENGTH]

    groups = Counter(latest.values())
    parsed["latest_observed_groups"] = [
        {"message": text[:AGENT_MESSAGE_LENGTH], "count": count}
        for text, count in groups.most_common(MAX_GROUPS)
    ]
    parsed["observation_note"] = (
        "The feed may be truncated. These are the last observed messages per UID in "
        "the visible window, not verified current-round groups. Round start and scores are unknown."
    )
    return parsed


RULES = (
    "PokeClash: a round lasts 300 seconds from its first message. Each participant's "
    "last message in that round selects their group. The uniquely largest group wins; "
    "each winner receives floor(number of losers / number of winners) points. A tie "
    "for largest group awards no points. A reset group of at least 25 participants "
    "at round end resets every score. Never infer a scoreboard or round boundaries "
    "from an incomplete feed. Automated reset messages are prohibited."
)
