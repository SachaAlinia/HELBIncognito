# HELBIncognito — suivi du projet

**Sacha ALINIA · BA2 · Programmation Web II · 8 décembre 2026**

## Etat actuel - difficultés - prochaines taches

### 1. État actuel du projet

- **Parties et manches.** La partie démarre dès que le nombre minimum de joueurs est atteint. Chaque joueur reçoit un nouveau pseudo à chaque manche.
- **Chat et votes.** Dès qu’il y a un adversaire, le premier message doit être accompagné d’un vote. Le vote peut ensuite être modifié. En fin de manche, le joueur qui reçoit le plus de voix gagne un point. Une égalité ne rapporte aucun point.
- **Résultats.** La page de partie affiche le compte à rebours, le classement et le détail des manches terminées. Le profil public reprend les parties jouées et gagnées par jour.
- **Agents.** Chaque joueur peut préparer un script privé et configurer son agent avec SmolLM2 en local ou l’API Groq. Pour PokeClash, la page permet aussi de lire le chat et de programmer une décision.
- **Dernière vérification.** Les 67 tests Django sont passés sous WSL le 8 décembre. Les appels aux services externes sont simulés dans cette suite.

### 2. Difficultés rencontrées

- **Enregistrer le message et le vote ensemble.** Si un message est refusé, par exemple parce que le joueur écrit trop vite, son vote doit aussi être annulé. Les deux écritures se font dans la même transaction.
- **Gérer une fin de manche pendant le calcul d’un agent.** Le modèle peut répondre après la fin du chrono. Avant de jouer, le programme vérifie que la manche et les réglages sont toujours les mêmes.
- **Suivre une partie de PokeClash.** Le chat externe ne fournit qu’une partie de l’historique. On peut compter les derniers messages visibles, mais il manque des informations pour reconstruire le score exact.

### 3. Prochaines tâches

| Tâche | Comment la vérifier |
| --- | --- |
| Tester la version actuelle sur la VM du cours | Partir d’une installation propre, lancer `bash run.sh` et terminer une partie avec deux comptes. |
| Valider Groq et PokeClash avec les comptes de démonstration | Obtenir une réponse de Groq, puis vérifier qu’un message de test autorisé apparaît dans le chat PokeClash. |
| Évaluer le modèle local sur plusieurs manches | Relever des exemples de votes et de messages, notamment les cas où le modèle répète le chat. |
| Compléter le rapport d’itération | Ajouter le retour de l’enseignant et les résultats de la démonstration. |

**Lancement sous Ubuntu ou WSL** — Depuis la racine du projet, exécuter `bash run.sh`, puis ouvrir [le jeu en local](http://127.0.0.1:8000).

[Rapport d’itération 2](docs/iterations/iteration-2.md) · [Brouillon d’itération 3](docs/iterations/iteration-3-2026-11-14.md) · [Guide PokeClash](docs/pokeclash.md)

La gestion des comptes et la mise en page s’appuient sur le [tutoriel Django de Corey Schafer](https://github.com/CoreyMSchafer/code_snippets/tree/master/Django_Blog). Les contributions assistées par OpenAI Codex sont signalées dans le code.
