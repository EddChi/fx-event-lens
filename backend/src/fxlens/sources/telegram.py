"""Telegram Bot API, used only to send alert messages to one chat.

Docs: https://core.telegram.org/bots/api. Every call is
https://api.telegram.org/bot<token>/<method>, and the answer is JSON with "ok" and either
"result" or "description". sendMessage takes chat_id and text. getUpdates lists recent
messages sent to the bot, which is how you find your chat id: message the bot once first,
because a bot cannot start a private chat.

The token is part of the URL, so errors here never include the URL or the request, only
Telegram's own description. sendMessage is not retried, to avoid sending the same alert
twice.
"""

import requests

BASE_URL = "https://api.telegram.org"


class TelegramError(RuntimeError):
    pass


class TelegramClient:
    def __init__(self, token: str, chat_id: str | None = None, base_url: str = BASE_URL):
        self._url = f"{base_url}/bot{token}"
        self.chat_id = chat_id
        self.session = requests.Session()

    def _call(self, method: str, payload: dict | None = None) -> object:
        try:
            resp = self.session.post(f"{self._url}/{method}", json=payload or {}, timeout=20)
        except requests.RequestException as err:
            # The exception text can contain the URL, and so the token. Keep only its type.
            raise TelegramError(
                f"{method}: could not reach Telegram ({type(err).__name__})"
            ) from None
        try:
            body = resp.json()
        except ValueError:
            body = {}
        if resp.status_code != 200 or not body.get("ok"):
            detail = body.get("description") or f"HTTP {resp.status_code}"
            raise TelegramError(f"{method}: {detail}")
        return body.get("result")

    def send(self, text: str) -> None:
        if not self.chat_id:
            raise TelegramError("TELEGRAM_CHAT_ID is not set. Run `fxlens alerts chat-id`.")
        self._call(
            "sendMessage",
            {"chat_id": self.chat_id, "text": text, "disable_web_page_preview": True},
        )

    def chats(self) -> list[tuple[int, str]]:
        """(chat id, name) for each chat that has messaged the bot recently."""
        found: dict[int, str] = {}
        for update in self._call("getUpdates") or []:
            chat = (update.get("message") or update.get("channel_post") or {}).get("chat") or {}
            if "id" in chat:
                name = chat.get("title") or " ".join(
                    p for p in (chat.get("first_name"), chat.get("last_name")) if p
                )
                found[chat["id"]] = name or chat.get("username") or ""
        return list(found.items())
