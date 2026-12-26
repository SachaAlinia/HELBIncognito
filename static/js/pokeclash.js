// Lecture du chat PokeClash extraite du modèle HTML et simplifiée avec OpenAI Codex.
const REFRESH_DELAY_MS = 5000;
const SCROLL_MARGIN_PX = 40;
const chat = document.getElementById('external-chat');
const chatStatus = document.getElementById('chat-status');
let previousMessages = '';

function createMessageRow(message) {
  // Le contenu vient d'un service externe. textContent l'affiche comme du texte.
  const author = document.createElement('strong');
  author.textContent = message.uid;
  const timestamp = document.createElement('small');
  timestamp.className = 'ml-2 text-muted';
  timestamp.textContent = message.timestamp;
  const body = document.createElement('div');
  body.textContent = message.message;

  const row = document.createElement('div');
  row.className = 'mb-2';
  row.append(author, timestamp, body);
  return row;
}

function showMessages(messages) {
  const currentMessages = JSON.stringify(messages);
  if (currentMessages === previousMessages) return;

  // Laisser le lecteur à sa position s'il consulte les anciens messages.
  const previousScroll = chat.scrollTop;
  const distanceFromBottom = chat.scrollHeight - previousScroll - chat.clientHeight;
  const followLatest = !previousMessages || distanceFromBottom < SCROLL_MARGIN_PX;

  const rows = messages.map(createMessageRow);
  if (!rows.length) {
    const empty = document.createElement('p');
    empty.textContent = 'No valid recent messages in the feed.';
    rows.push(empty);
  }
  chat.replaceChildren(...rows);
  chat.scrollTop = followLatest ? chat.scrollHeight : previousScroll;
  previousMessages = currentMessages;
}

async function refreshChat() {
  try {
    const response = await fetch(chat.dataset.feedUrl, {cache: 'no-store'});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Chat unavailable');

    showMessages(data.messages);
    chatStatus.textContent = 'Chat updated';
    if (data.ignored_lines) {
      chatStatus.textContent += ' · ' + data.ignored_lines + ' unrecognized lines omitted';
    }
  } catch (error) {
    chatStatus.textContent = error.message;
  }
  // Une lecture peut échouer temporairement. La suivante reste programmée.
  setTimeout(refreshChat, REFRESH_DELAY_MS);
}

refreshChat();
