"""Échanges HTTP avec le chat externe de HELBPlays."""
# Lecture des derniers messages et encodage de l'envoi clarifiés avec OpenAI Codex.

import base64
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from django.conf import settings

CHAT_WINDOW_BYTES = 65536
MAX_RESPONSE_BYTES = 2_000_000
REQUEST_TIMEOUT_SECONDS = 8


class ChatUnavailable(Exception):
    pass


def _read(url):
    try:
        with urlopen(url, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            data = response.read(MAX_RESPONSE_BYTES + 1)
            if len(data) > MAX_RESPONSE_BYTES:
                raise ChatUnavailable("The chat response is too large.")
            return data.decode("utf-8", errors="replace")
    except (HTTPError, URLError, TimeoutError, OSError):
        # L'adresse de la requête contient la clé du compte. L'erreur reste générique.
        raise ChatUnavailable("The external chat is unavailable. Please try again later.") from None


def _recent_text(response):
    # Le serveur peut ignorer la demande de lecture partielle. Dans les deux cas,
    # ne conserver en mémoire que la fin du chat, par blocs de 64 Kio.
    content_range = response.headers.get("Content-Range", "")
    partial = response.status == 206 and not content_range.startswith("bytes 0-")
    tail = b""
    while True:
        chunk = response.read(CHAT_WINDOW_BYTES)
        if not chunk:
            break
        tail += chunk
        if len(tail) > CHAT_WINDOW_BYTES:
            partial = True
            tail = tail[-CHAT_WINDOW_BYTES:]

    # Si la lecture a débuté au milieu d'une ligne, écarter ce fragment.
    if partial and not tail.startswith(b"["):
        tail = tail.partition(b"\n")[2]
    return tail.decode("utf-8", errors="replace")


def read_chat():
    headers = {"Range": f"bytes=-{CHAT_WINDOW_BYTES}"}
    request = Request(settings.HELBPLAYS_CHAT_URL, headers=headers)
    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            return _recent_text(response)
    except HTTPError as error:
        # Un fichier vide ne contient aucune plage d'octets à renvoyer.
        if error.code == 416 and error.headers.get("Content-Range") == "bytes */0":
            return ""
        raise ChatUnavailable("The chat feed is unavailable.") from None
    except (URLError, OSError):
        raise ChatUnavailable("The chat feed is unavailable.") from None


def send_message(content):
    if not settings.HELBPLAYS_UID or not settings.HELBPLAYS_KEY:
        raise ChatUnavailable("Configure the external account on the server first.")

    # HELBPlays demande un message en Base64 dans les paramètres d'une requête GET.
    encoded = base64.b64encode(content.encode("utf-8")).decode("ascii")
    query = urlencode({
        "uid": settings.HELBPLAYS_UID,
        "key": settings.HELBPLAYS_KEY,
        "message": encoded,
    })
    return _read(settings.HELBPLAYS_SEND_URL + "?" + query)
