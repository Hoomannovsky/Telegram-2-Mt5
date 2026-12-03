"""Telegram user-account client (Telethon) running on the Qt event loop via qasync.

It logs in as YOUR account (not a bot) so it can read any channel you are
subscribed to, including private/paid signal channels.
"""
from __future__ import annotations

from pathlib import Path
from typing import Optional

from PySide6.QtCore import QObject, Signal
from telethon import TelegramClient, events
from telethon.errors import SessionPasswordNeededError  # noqa: F401  (re-exported for the UI)

from .models import IncomingMessage


class TelegramService(QObject):
    connection_changed = Signal(bool, str)  # connected+authorized, description
    message_received = Signal(object)       # IncomingMessage

    def __init__(self, session_path: Path):
        super().__init__()
        self.session_path = session_path
        self.client: Optional[TelegramClient] = None
        self._api: tuple[int, str] = (0, "")
        self._handlers_attached = False
        self.authorized = False

    def configure(self, api_id: int, api_hash: str) -> None:
        if self.client is not None and self._api == (api_id, api_hash):
            return
        self._api = (api_id, api_hash)
        self._handlers_attached = False
        self.client = TelegramClient(str(self.session_path), api_id, api_hash,
                                     device_model="TG2MT5 Copier", app_version="0.1")

    async def start(self) -> bool:
        """Connect and report whether a logged-in session exists."""
        if self.client is None:
            self.connection_changed.emit(False, "Not signed in to Telegram.")
            return False
        try:
            if not self.client.is_connected():
                await self.client.connect()
            self.authorized = await self.client.is_user_authorized()
        except Exception as e:  # network errors, bad api id...
            self.authorized = False
            self.connection_changed.emit(False, f"Telegram connection failed: {e}")
            return False
        if self.authorized:
            self._attach_handlers()
            me = await self.client.get_me()
            name = " ".join(filter(None, [me.first_name, me.last_name])) or me.username or "account"
            self.connection_changed.emit(True, f"Connected to Telegram as {name}.")
        else:
            self.connection_changed.emit(False, "Not signed in to Telegram.")
        return self.authorized

    async def send_code(self, phone: str) -> None:
        await self.client.send_code_request(phone)

    async def sign_in_code(self, phone: str, code: str) -> None:
        """Raises SessionPasswordNeededError when the account has 2-step verification."""
        await self.client.sign_in(phone=phone, code=code)

    async def sign_in_password(self, password: str) -> None:
        await self.client.sign_in(password=password)

    async def logout(self) -> None:
        if self.client:
            await self.client.log_out()
        self.authorized = False
        self.connection_changed.emit(False, "Signed out of Telegram.")

    async def list_chats(self) -> list[tuple[int, str]]:
        """Channels and groups of the account (id, title)."""
        chats = []
        async for d in self.client.iter_dialogs():
            if d.is_channel or d.is_group:
                chats.append((d.id, d.name or str(d.id)))
        return chats

    # ------------------------------------------------------------------
    def _attach_handlers(self) -> None:
        if self._handlers_attached:
            return
        self.client.add_event_handler(self._on_new, events.NewMessage())
        self.client.add_event_handler(self._on_edit, events.MessageEdited())
        self._handlers_attached = True

    def _emit(self, event, edited: bool) -> None:
        msg = event.message
        when = (msg.edit_date if edited and msg.edit_date else msg.date)
        self.message_received.emit(IncomingMessage(
            chat_id=event.chat_id,
            msg_id=msg.id,
            text=msg.message or "",
            date=when.timestamp() if when else 0.0,
            reply_to=msg.reply_to_msg_id,
            edited=edited,
        ))

    async def _on_new(self, event) -> None:
        self._emit(event, edited=False)

    async def _on_edit(self, event) -> None:
        self._emit(event, edited=True)
