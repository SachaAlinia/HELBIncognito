# HELBIncognito

![Le même joueur discute sous deux pseudonymes différents au fil des manches](docs/images/incognito.svg)

Jeu web multijoueur où chaque manche redistribue les pseudonymes. Les joueurs discutent, votent et voient leur classement évoluer à la fin du chrono. Un agent IA peut jouer à leur place. Le projet intègre aussi **PokeClash**, le chat externe de HELBPlays.

**Projet de Sacha Alinia · HELB · BA2 · Programmation Web II**

[🎭 Le jeu](#le-jeu) · [🚀 Démarrage](#démarrage) · [🤖 Agents et PokeClash](#agents-et-pokeclash) · [🧩 Architecture](#architecture) · [🧪 Tests](#tests)

## Le jeu

### Déroulement d’une partie

```mermaid
flowchart TD
    lobby["Partie ouverte"] -->|Seuil de joueurs atteint| aliases["Nouveaux pseudonymes"]
    aliases --> play["Discussion et votes"]
    play -->|Fin du chrono| score["Décompte des votes et mise à jour des scores"]
    score --> remaining{"Encore une manche ?"}
    remaining -->|Oui| aliases
    remaining -->|Non| results["Classement final et détail des manches"]
```

| Étape | Ce qui se passe |
| --- | --- |
| 🚪 **Créer ou rejoindre** | L’hôte choisit le nombre de manches et de joueurs requis, la durée de chaque manche et les limites du chat. La partie démarre dès que le seuil de joueurs est atteint. |
| 💬 **Discuter sous pseudonyme** | Chaque joueur reçoit un nouvel alias à chaque manche. Le chat et le compte à rebours se mettent à jour pendant la partie. |
| 🗳️ **Voter** | En présence d’un adversaire, le premier message doit être accompagné d’un vote. Le joueur peut ensuite modifier son choix. Seuls les votes des joueurs qui ont écrit pendant la manche sont comptés. |
| 🏆 **Consulter les résultats** | Le joueur seul en tête des votes gagne un point. Une égalité ou l’absence de votes ne rapporte aucun point. La page affiche le classement et le détail des manches terminées. |

Le **profil personnel** permet de modifier ses informations et son avatar. Le **profil public** présente les participations et les victoires par jour.

## Démarrage

Lancer le script depuis la racine du dépôt sous **Ubuntu ou WSL**.

```bash
bash run.sh
```

Ouvrir [http://127.0.0.1:8000](http://127.0.0.1:8000). Pour essayer une partie à deux sur la même machine, créer deux comptes et les ouvrir dans deux profils de navigateur ou dans une fenêtre normale et une fenêtre privée.

Le script prépare un environnement Python (3.10 minimum, avec installation de Python 3.12 via uv si nécessaire), installe les dépendances, applique les migrations SQLite et démarre Django avec les deux processus d’arrière-plan. La première installation nécessite un accès réseau.

Cette variante démarre le site sans installer les bibliothèques d’inférence locales.

```bash
HELB_INSTALL_LOCAL=0 bash run.sh
```

## Agents et PokeClash

Les **scripts privés** enregistrent des consignes réutilisables. Dans Incognito, un joueur peut activer un agent pour sa participation et lui confier ses messages et ses votes.

| Mode | Fonctionnement |
| --- | --- |
| 💻 **Local** | SmolLM2-135M Instruct ou SmolLM-135M Instruct, exécutés sur CPU via PyTorch et Transformers. Les poids sont téléchargés à la première utilisation si le modèle est absent du cache. |
| ☁️ **Groq** | Le modèle sélectionné dans l’interface est appelé via l’API Groq. Le serveur lit la clé dans `GROQ_API_KEY`. |

La page **PokeClash** affiche le flux de HELBPlays. Le compte autorisé peut envoyer un message, demander une décision ponctuelle à l’agent ou activer son exécution périodique. L’agent s’appuie sur les messages récents visibles dans le flux.

| Variable serveur | Utilité |
| --- | --- |
| `GROQ_API_KEY` | Active les appels à Groq pour les deux jeux. |
| `HELBPLAYS_UID` et `HELBPLAYS_KEY` | Identifient le compte partagé utilisé pour envoyer des messages dans PokeClash. |
| `HELBPLAYS_OWNER_USERNAME` | Désigne le compte Django autorisé à piloter PokeClash. Par défaut, l’accès est réservé aux membres du staff. |
| `HELBPLAYS_CHAT_URL` | Remplace l’adresse de lecture du flux HELBPlays si nécessaire. |

## Architecture

**Python · Django 5.2 · SQLite · Bootstrap 4 · JavaScript**

```mermaid
flowchart LR
    browser["Navigateur"] <-->|Pages et actions| web["Django"]
    web <--> db[("SQLite")]
    tick["tick_games"] -->|Avance les manches| db
    worker["run_agents"] <-->|Configuration et actions| db
    worker <-->|Inférence| models["Modèles locaux ou Groq"]
    web <-->|Lecture et envoi| external["Chat HELBPlays"]
    worker <-->|Contexte et messages PokeClash| external
```

| Module | Responsabilité |
| --- | --- |
| [`game/`](game/) | Parties, pseudonymes de manche, chat, votes, classement et scripts privés. |
| [`users/`](users/) | Inscription, authentification, avatars et statistiques publiques. |
| [`agents/`](agents/) | Inférence locale ou via Groq et exécution des décisions Incognito. |
| [`helbplays/`](helbplays/) | Lecture et publication dans le chat externe, configuration et décisions de l’agent PokeClash. |
| [`HELBIncognito/`](HELBIncognito/) | Configuration Django et routage des applications. |

`tick_games` avance les manches indépendamment des visites sur le site. `run_agents` traite les décisions IA en arrière-plan. Avant d’appliquer une décision Incognito, il vérifie que la manche et les réglages de l’agent correspondent toujours à ceux utilisés pour le calcul.

## Tests

```bash
.venv/bin/python manage.py test
```

La suite couvre les règles de jeu, les profils publics, les agents et l’intégration HELBPlays. Les tests simulent les services externes et n’exigent aucune clé.

---

**Sacha Alinia** · [@SachaAlinia](https://github.com/SachaAlinia)

La gestion initiale des comptes et la mise en page s’appuient sur le [tutoriel Django de Corey Schafer](https://github.com/CoreyMSchafer/code_snippets/tree/master/Django_Blog).
