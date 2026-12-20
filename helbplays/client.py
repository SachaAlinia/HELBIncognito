# Envoie et récupère les messages du chat PokeClash et signale les erreurs de communication.
"""Only this module knows the external chat protocol."""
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
        # Never expose the request URL: it contains the personal key.
        raise ChatUnavailable("The external chat is unavailable. Please try again later.") from None


def read_chat():
    # Keep only recent lines, even when the server ignores Range.
    request = Request(settings.HELBPLAYS_CHAT_URL, headers={"Range": f"bytes=-{CHAT_WINDOW_BYTES}"})
    try:
        with urlopen(request, timeout=REQUEST_TIMEOUT_SECONDS) as response:
            partial = response.status == 206 and not response.headers.get("Content-Range", "").startswith("bytes 0-")
            tail = b""
            while chunk := response.read(CHAT_WINDOW_BYTES):
                tail += chunk
                if len(tail) > CHAT_WINDOW_BYTES:
                    partial = True
                    tail = tail[-CHAT_WINDOW_BYTES:]
    except HTTPError as error:
        if error.code == 416 and error.headers.get("Content-Range") == "bytes */0":
            return ""
        raise ChatUnavailable("The chat feed is unavailable.") from None
    except (URLError, OSError):
        raise ChatUnavailable("The chat feed is unavailable.") from None
    if partial and not tail.startswith(b"["):
        tail = tail.partition(b"\n")[2]
    return tail.decode("utf-8", errors="replace")


def send_message(content):
    if not settings.HELBPLAYS_UID or not settings.HELBPLAYS_KEY:
        raise ChatUnavailable("Configure the external account on the server first.")
    query = urlencode({"uid": settings.HELBPLAYS_UID, "key": settings.HELBPLAYS_KEY,
                       "message": base64.b64encode(content.encode("utf-8")).decode("ascii")})
    # GET is mandated by the external service. Do not log this URL or retry sends.
    return _read(settings.HELBPLAYS_SEND_URL + "?" + query)
