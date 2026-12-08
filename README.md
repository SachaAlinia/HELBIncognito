# HELBIncognito

Un jeu de discussion anonyme réalisé en **BA2 à la HELB**, pour le cours de **Programmation Web II**. À chaque manche, tu reçois un nouveau pseudo. Tu peux discuter, changer ton vote et tenter de finir en tête du classement.

[Jouer en local](#jouer-en-local) · [Règles du jeu](#règles-du-jeu) · [Agents](#agents) · [Tests](#tests)

## Jouer en local

Depuis le dossier du projet, dans un terminal **Ubuntu ou WSL** avec **Python 3.10+** et le module `venv` disponible, lance cette commande.

```bash
bash run.sh
```

Le script prépare l’environnement Python, installe les dépendances et applique les migrations. Il démarre aussi deux tâches en arrière-plan pour faire avancer les manches et exécuter les agents. Ouvre ensuite [le jeu sur localhost](http://127.0.0.1:8000).

**Pour essayer à deux sur une seule machine**, crée un compte via **Register**, connecte-toi et crée une partie via **New game**. Ouvre une fenêtre de navigation privée pour connecter un deuxième compte et rejoindre la même partie. Avec les réglages par défaut, la première manche démarre à l’arrivée du deuxième joueur.

## Règles du jeu

| Moment | Ce qui se passe |
| --- | --- |
| Début de manche | Chaque joueur reçoit un alias. Si tu rejoins une partie en cours, tu reçois un alias pour la manche en cours. |
| Premier message | Dès que tu as un adversaire, tu dois choisir pour qui voter en envoyant ton premier message. Tu peux ensuite modifier ton vote. |
| Fin de manche | Seuls les votes des joueurs ayant écrit dans la manche comptent. Le joueur qui reçoit le plus de voix gagne **1 point**. Une égalité ou une manche sans votes rapporte **0 point**. |
| Fin de partie | Le score total détermine le classement. Il faut être seul en tête pour gagner la partie. |

Le créateur choisit le nombre de manches, leur durée (de **1 à 30 minutes**), le nombre minimum de joueurs, la longueur des messages et le délai entre deux envois. La page de partie affiche le compte à rebours, le vote courant et l’historique des manches. Sur le profil public, les parties jouées sont comptées le jour où tu les rejoins, et les victoires le jour où elles se terminent.

## Agents

Tu peux jouer toi-même ou configurer un agent depuis **Your Incognito agent**. Choisis un modèle et donne-lui une consigne. Si tu sélectionnes un script privé, son texte est copié au début de la consigne à la sauvegarde. L’ensemble est limité à **2 000 caractères**. Le bouton **Stop agent** permet de reprendre la main, même si le modèle prépare déjà une réponse.

| Modèle | Préparation |
| --- | --- |
| SmolLM2 sur CPU | Après la création de `.venv`, lance `.venv/bin/python -m pip install -r requirements-local.txt`. Les poids sont téléchargés à la première utilisation. |
| API Groq | Exporte `GROQ_API_KEY` dans le terminal avant de lancer `bash run.sh`, puis choisis un modèle dans le formulaire. |

### PokeClash

La page PokeClash affiche les messages récents du jeu externe. Avec un compte configuré, tu peux envoyer un message, demander une décision ponctuelle à ton agent ou activer le mode automatique. Les envois manuels et automatiques partagent un délai de **10 secondes**.

Exporte les variables dans le terminal où tu lanceras le projet. Un fichier `.env` seul ne les charge pas.

```bash
export HELBPLAYS_UID='ton-identifiant-pokeclash'
export HELBPLAYS_KEY='ta-cle-pokeclash'
export HELBPLAYS_OWNER_USERNAME='ton-pseudo-django'
```

Le propriétaire désigné peut piloter le compte externe. Si tu omets la dernière variable, ce rôle revient aux comptes Django *staff* actifs. Garde les clés côté serveur. Les règles du jeu externe et les limites de son historique figurent dans le [guide PokeClash](docs/pokeclash.md).

<details>
<summary><strong>Commandes des tâches en arrière-plan</strong></summary>

| Commande depuis la racine du projet | Effet |
| --- | --- |
| `.venv/bin/python manage.py run_agents --dry-run` | Compte les agents Incognito prêts à jouer. |
| `.venv/bin/python manage.py run_agents --once --incognito-only` | Exécute un passage pour Incognito. Les agents activés peuvent jouer. |
| `.venv/bin/python manage.py tick_games --once` | Vérifie les échéances et fait avancer les parties concernées. |

</details>

## Tests

**67 tests Django réussis sous WSL le 8 décembre 2026.** Ils couvrent notamment les votes, les égalités, les profils et les décisions des agents. Les tests utilisent une base dédiée et simulent les services externes.

```bash
.venv/bin/python manage.py check
.venv/bin/python manage.py makemigrations --check --dry-run
.venv/bin/python manage.py test game users helbplays agents
```

## Repères dans le projet

| Dossier | Où chercher |
| --- | --- |
| [game/](game/) | Parties, manches, votes, chat et classement |
| [users/](users/) | Comptes, profils et statistiques |
| [agents/](agents/) | Choix du modèle et exécution des décisions |
| [helbplays/](helbplays/) | Lecture du chat et envoi de messages à PokeClash |

Pour suivre les choix techniques et l’évolution du projet, consulte les [notes d’architecture](docs/architecture.md), le [rapport d’itération 2](docs/iterations/iteration-2.md) et le [brouillon d’itération 3](docs/iterations/iteration-3-2026-11-14.md).

Le serveur lancé par `run.sh` sert au développement. Pour préparer un déploiement, configure `DJANGO_DEBUG=0`, `DJANGO_SECRET_KEY` et `DJANGO_ALLOWED_HOSTS`. La variable `DJANGO_DB_PATH` permet de choisir une autre base SQLite. La validation sur la VM du cours reste à faire.

La gestion des comptes et la mise en page s’appuient sur le [tutoriel Django de Corey Schafer](https://github.com/CoreyMSchafer/code_snippets/tree/master/Django_Blog). Les contributions assistées par OpenAI Codex sont signalées dans le code.
