// Code du suivi de partie extrait du modèle HTML et simplifié avec OpenAI Codex.
const REFRESH_DELAY_MS = 2000;
const gameInfo = document.getElementById('game-info');
const chatStatus = document.getElementById('chat-status');
const timer = document.getElementById('round-countdown');

function setupModelChoices() {
  const provider = document.getElementById('id_ai_agent_type');
  const model = document.getElementById('id_ai_model_name');
  const choices = document.getElementById('incognito-model-choices');
  if (!provider || !model || !choices) return;

  // Django fournit la liste des modèles autorisés pour chaque fournisseur.
  const catalogue = JSON.parse(choices.textContent);
  provider.addEventListener('change', () => {
    model.replaceChildren(new Option('Select a model', ''));
    for (const [value, label] of catalogue[provider.value] || []) {
      model.add(new Option(label, value));
    }
  });
}

function updateCountdown() {
  // Repartir de l'échéance du serveur évite le décalage quand l'onglet est en arrière-plan.
  const millisecondsLeft = Date.parse(timer.dataset.deadline) - Date.now();
  const secondsLeft = Math.max(0, Math.ceil(millisecondsLeft / 1000));
  const minutes = Math.floor(secondsLeft / 60);
  const seconds = String(secondsLeft % 60).padStart(2, '0');
  timer.textContent = minutes + ':' + seconds;
}

function needsReload(data) {
  // La page initiale n'a aucun identifiant de manche si elle attend des joueurs
  // ou si la partie est déjà terminée.
  const displayedRound = Number(gameInfo.dataset.roundId) || null;
  return data.round_id !== displayedRound ||
    data.status !== gameInfo.dataset.status ||
    data.player_count !== Number(gameInfo.dataset.playerCount);
}

function showMessages(messages) {
  const chat = document.getElementById('game-chat');
  if (!chat) return;

  const rows = document.createDocumentFragment();
  for (const message of messages) {
    const row = document.createElement('p');
    // textContent empêche le navigateur d'interpréter le texte du joueur comme du HTML.
    row.textContent = message.alias + ': ' + message.content;
    rows.append(row);
  }
  chat.replaceChildren(rows);
}

function showVote(alias) {
  const vote = document.getElementById('current-vote');
  if (vote) vote.textContent = alias || 'No vote yet';

  const targets = document.getElementById('message-targets');
  if (!targets) return;

  // L'agent peut avoir voté depuis le dernier affichage du formulaire.
  for (const radio of targets.querySelectorAll('input')) {
    radio.required = !alias;
  }
  document.getElementById('message-vote-help').textContent = alias
    ? 'A saved vote exists. Select a player to change it or keep your current vote.'
    : 'Choose another player to send your first message.';
}

function showAgent(agent) {
  if (!agent) return;
  document.getElementById('agent-enabled').textContent = agent.enabled ? 'enabled' : 'stopped';
  document.getElementById('agent-error').textContent = agent.error;
  document.getElementById('agent-last-run').textContent = agent.last_run_at
    ? new Date(agent.last_run_at).toLocaleString()
    : 'No attempt yet';
}

async function refreshGame() {
  try {
    const response = await fetch(gameInfo.dataset.stateUrl, {cache: 'no-store'});
    if (!response.ok) throw new Error('Game unavailable');
    const data = await response.json();

    if (needsReload(data)) {
      // Django reconstruit le classement et les choix de vote quand la partie change.
      window.location.reload();
      return;
    }
    showMessages(data.messages);
    showVote(data.own_vote_alias);
    showAgent(data.own_agent);
    if (chatStatus) chatStatus.textContent = '';
  } catch (error) {
    if (chatStatus) chatStatus.textContent = error.message;
  }

  // Attendre la fin de la requête avant d'en programmer une autre.
  setTimeout(refreshGame, REFRESH_DELAY_MS);
}

setupModelChoices();
if (timer) {
  updateCountdown();
  setInterval(updateCountdown, 1000);
}
refreshGame();
