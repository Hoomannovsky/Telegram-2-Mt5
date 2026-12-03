"""Telegram sign-in: API id/hash -> phone -> login code -> (2-step password)."""
from __future__ import annotations

from PySide6.QtWidgets import (QDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QPushButton, QVBoxLayout)
from qasync import asyncSlot

from ..config import AppConfig, builtin_api
from ..telegram_service import SessionPasswordNeededError, TelegramService


class LoginDialog(QDialog):
    def __init__(self, config: AppConfig, tg: TelegramService, parent=None):
        super().__init__(parent)
        self.config, self.tg = config, tg
        self.setWindowTitle("Sign in to Telegram")
        self.setMinimumWidth(460)
        self._stage = "phone"

        title = QLabel("Sign in to Telegram")
        title.setObjectName("title")
        self.has_builtin = builtin_api() is not None
        info = QLabel(
            "Sign in with your Telegram account. The copier can then read <b>every channel you have "
            "joined</b>, including other people's channels.<br>Enter your phone number; Telegram will "
            "send you a login code.")
        info.setObjectName("hint")
        info.setWordWrap(True)
        self.api_info = QLabel(
            "This build has no built-in app key, so enter an API ID and hash once. Create them at "
            "<a style='color:#2bb3a3' href='https://my.telegram.org/apps'>my.telegram.org/apps</a> "
            "(any app name). This identifies the copier <i>program</i>; it is not a channel permission.")
        self.api_info.setObjectName("hint")
        self.api_info.setWordWrap(True)
        self.api_info.setOpenExternalLinks(True)

        self.api_id = QLineEdit(str(config.api_id or ""))
        self.api_id.setPlaceholderText("e.g. 1234567")
        self.api_hash = QLineEdit(config.api_hash)
        self.api_hash.setPlaceholderText("32 character hash")
        self.phone = QLineEdit(config.phone)
        self.phone.setPlaceholderText("+62812xxxxxxx (international format)")
        self.code = QLineEdit()
        self.code.setPlaceholderText("code sent to your Telegram app")
        self.password = QLineEdit()
        self.password.setEchoMode(QLineEdit.Password)
        self.password.setPlaceholderText("2-step verification password")

        form = QFormLayout()
        self.api_id_label, self.api_hash_label = QLabel("API ID"), QLabel("API hash")
        form.addRow(self.api_id_label, self.api_id)
        form.addRow(self.api_hash_label, self.api_hash)
        form.addRow("Phone", self.phone)
        self.advanced = QPushButton("Advanced: use my own API ID")
        self.advanced.setFlat(True)
        self.advanced.setObjectName("link")
        self.advanced.clicked.connect(lambda: self._set_api_visible(True))
        self.code_label = QLabel("Login code")
        self.pw_label = QLabel("Password")
        form.addRow(self.code_label, self.code)
        form.addRow(self.pw_label, self.password)

        self.status = QLabel("")
        self.status.setWordWrap(True)
        self.next_btn = QPushButton("Send code")
        self.next_btn.setObjectName("primary")
        self.next_btn.clicked.connect(self._next)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)

        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(cancel)
        buttons.addWidget(self.next_btn)

        lay = QVBoxLayout(self)
        lay.addWidget(title)
        lay.addWidget(info)
        lay.addWidget(self.api_info)
        lay.addLayout(form)
        lay.addWidget(self.advanced)
        lay.addWidget(self.status)
        lay.addLayout(buttons)
        self._set_api_visible(not self.has_builtin or bool(config.api_id))
        self._show_stage()

    def _set_api_visible(self, on: bool) -> None:
        self.api_visible = on
        for w in (self.api_id_label, self.api_id, self.api_hash_label, self.api_hash):
            w.setVisible(on)
        self.api_info.setVisible(on and not self.has_builtin)
        self.advanced.setVisible(self.has_builtin and not on)

    def _show_stage(self) -> None:
        code = self._stage in ("code", "password")
        for w in (self.code_label, self.code):
            w.setVisible(code)
        for w in (self.pw_label, self.password):
            w.setVisible(self._stage == "password")
        for w in (self.api_id, self.api_hash, self.phone):
            w.setEnabled(self._stage == "phone")
        self.advanced.setEnabled(self._stage == "phone")
        self.next_btn.setText("Send code" if self._stage == "phone" else "Sign in")

    def _set_status(self, text: str, kind: str = "") -> None:
        self.status.setText(text)
        self.status.setProperty("status", kind)
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    @asyncSlot()
    async def _next(self) -> None:
        self.next_btn.setEnabled(False)
        try:
            if self._stage == "phone":
                phone = self.phone.text().strip().replace(" ", "")
                if self.api_visible and (self.api_id.text().strip() or not self.has_builtin):
                    try:
                        api_id = int(self.api_id.text().strip())
                    except ValueError:
                        self._set_status("API ID must be a number.", "error")
                        return
                    api_hash = self.api_hash.text().strip()
                    if len(api_hash) < 20:
                        self._set_status("Enter the 32 character API hash.", "error")
                        return
                    self.config.api_id, self.config.api_hash = api_id, api_hash
                else:
                    self.config.api_id, self.config.api_hash = 0, ""
                    api_id, api_hash = builtin_api()
                if not phone.startswith("+") or len(phone) < 8:
                    self._set_status("Enter your phone number in international format, e.g. +62812...", "error")
                    return
                self.config.phone = phone
                self.config.save()
                self.tg.configure(api_id, api_hash)
                self._set_status("Connecting...")
                if await self.tg.start():
                    self.accept()
                    return
                await self.tg.send_code(phone)
                self._stage = "code"
                self._set_status("Code sent. Check your Telegram app (chat 'Telegram').", "ok")
            elif self._stage == "code":
                try:
                    await self.tg.sign_in_code(self.config.phone, self.code.text().strip().replace(" ", ""))
                except SessionPasswordNeededError:
                    self._stage = "password"
                    self._set_status("This account has 2-step verification. Enter your password.", "warn")
                    return
                await self._finish()
            else:
                await self.tg.sign_in_password(self.password.text())
                await self._finish()
        except Exception as e:
            self._set_status(f"{type(e).__name__}: {e}", "error")
        finally:
            self._show_stage()
            self.next_btn.setEnabled(True)

    async def _finish(self) -> None:
        if await self.tg.start():
            self.accept()
        else:
            self._set_status("Sign-in did not complete, please try again.", "error")
