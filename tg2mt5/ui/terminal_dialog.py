"""Configure MetaTrader: pick MT5 terminals, install the EA, choose channels per terminal."""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSplitter,
                               QVBoxLayout, QWidget)
from qasync import asyncSlot

from ..bridge import bridge_for
from ..config import AppConfig, TerminalConfig
from ..telegram_service import TelegramService
from ..terminals import Mt5Terminal, ea_state, find_terminals, install_ea, terminal_from_path


class TerminalDialog(QDialog):
    def __init__(self, config: AppConfig, tg: TelegramService, parent=None):
        super().__init__(parent)
        self.config, self.tg = config, tg
        self.setWindowTitle("Configure MetaTrader 5")
        self.resize(940, 600)
        self.terminals: list[Mt5Terminal] = []
        # working copy of channel selections: data_dir -> set(chat ids)
        self.selection: dict[str, set[int]] = {t.data_dir: set(t.channels) for t in config.terminals}
        self.enabled: dict[str, bool] = {t.data_dir: t.enabled for t in config.terminals}
        self.chats: list[tuple[int, str]] = [(int(k), v) for k, v in config.channel_titles.items()]

        # left: terminals
        self.term_list = QListWidget()
        self.term_list.currentRowChanged.connect(self._show_terminal)
        scan = QPushButton("Search again")
        scan.clicked.connect(self._scan)
        browse = QPushButton("Browse...")
        browse.clicked.connect(self._browse)
        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(0, 0, 0, 0)
        hdr = QLabel("MT5 installations")
        hdr.setObjectName("section")
        ll.addWidget(hdr)
        ll.addWidget(self.term_list, 1)
        lb = QHBoxLayout()
        lb.addWidget(scan)
        lb.addWidget(browse)
        ll.addLayout(lb)

        # right: details + channels
        self.detail = QLabel("Select a terminal")
        self.detail.setWordWrap(True)
        self.detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.ea_status = QLabel("")
        self.install_btn = QPushButton("Install / update EA")
        self.install_btn.setObjectName("primary")
        self.install_btn.clicked.connect(self._install)
        self.enabled_box = QCheckBox("Copy signals to this terminal")
        self.enabled_box.toggled.connect(self._toggle_enabled)
        self.filter = QLineEdit()
        self.filter.setPlaceholderText("Filter channels...")
        self.filter.textChanged.connect(self._fill_chats)
        self.chat_list = QListWidget()
        self.chat_list.itemChanged.connect(self._chat_toggled)
        self.reload_btn = QPushButton("Reload channels from Telegram")
        self.reload_btn.clicked.connect(self._load_chats)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.addWidget(self.detail)
        row = QHBoxLayout()
        row.addWidget(self.ea_status, 1)
        row.addWidget(self.install_btn)
        rl.addLayout(row)
        rl.addWidget(self.enabled_box)
        ch = QLabel("Channels this terminal copies")
        ch.setObjectName("section")
        rl.addWidget(ch)
        rl.addWidget(self.filter)
        rl.addWidget(self.chat_list, 1)
        rl.addWidget(self.reload_btn)

        split = QSplitter()
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([360, 580])

        save = QPushButton("Save")
        save.setObjectName("primary")
        save.clicked.connect(self._save)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        bottom = QHBoxLayout()
        hint = QLabel("Tip: one terminal can copy several channels, and each terminal can copy different ones.")
        hint.setObjectName("hint")
        bottom.addWidget(hint, 1)
        bottom.addWidget(cancel)
        bottom.addWidget(save)

        lay = QVBoxLayout(self)
        lay.addWidget(split, 1)
        lay.addLayout(bottom)

        self._scan()
        if tg.authorized:
            self._load_chats()
        else:
            self._fill_chats()

    # ------------------------------------------------------------------
    def current(self) -> Mt5Terminal | None:
        row = self.term_list.currentRow()
        return self.terminals[row] if 0 <= row < len(self.terminals) else None

    def _scan(self) -> None:
        found = find_terminals()
        known = {t.data_dir for t in found}
        for tc in self.config.terminals:  # keep previously configured / browsed terminals
            if tc.data_dir not in known:
                t = terminal_from_path(tc.data_dir)
                if t:
                    found.append(t)
        self.terminals = found
        self._fill_terminals()

    def _fill_terminals(self) -> None:
        row = max(0, self.term_list.currentRow())
        self.term_list.clear()
        for t in self.terminals:
            n = len(self.selection.get(t.data_dir, ()))
            running = bridge_for(t.data_dir).status().online
            badge = "\u25cf EA running" if running else "\u25cb EA not running"
            chans = f"{n} channel(s)" if n else "no channels"
            item = QListWidgetItem(f"{t.label}\n   {t.install_dir or t.data_dir}\n   {badge}  \u2022  {chans}")
            if running:
                item.setForeground(Qt.green)
            self.term_list.addItem(item)
        if not self.terminals:
            self.term_list.addItem("No MT5 found. Start MT5 once, or use Browse.")
            self.term_list.item(0).setFlags(Qt.NoItemFlags)
        elif row < len(self.terminals):
            self.term_list.setCurrentRow(row)

    def _browse(self) -> None:
        path = QFileDialog.getExistingDirectory(self, "Select the MT5 install folder or its data folder")
        if not path:
            return
        t = terminal_from_path(path)
        if not t:
            QMessageBox.warning(self, "Not an MT5 folder",
                                "Could not find an MT5 data folder there. In MT5 use File > Open Data Folder "
                                "and select that folder.")
            return
        if all(x.data_dir != t.data_dir for x in self.terminals):
            self.terminals.append(t)
        self._fill_terminals()
        self.term_list.setCurrentRow(next(i for i, x in enumerate(self.terminals) if x.data_dir == t.data_dir))

    def _show_terminal(self, _row: int) -> None:
        t = self.current()
        if not t:
            return
        acct = f"<br>Account: {t.login} @ {t.server}" if t.login else ""
        self.detail.setText(f"<b>{t.name}</b>{acct}<br><span style='color:#8b97ab'>Data folder: {t.data_dir}</span>")
        state = ea_state(t.data_dir)
        st = bridge_for(t.data_dir).status()
        if st.online:
            acct = st.values.get("login", "")
            text = f"EA running on account {acct}" + ("" if st.trade_allowed else " \u2014 turn on Algo Trading!")
            ok = st.trade_allowed
        else:
            text = f"EA: {state} \u2022 not running in this terminal"
            ok = False
        self.ea_status.setText(text)
        self.ea_status.setProperty("status", "ok" if ok else "warn")
        self.ea_status.style().unpolish(self.ea_status)
        self.ea_status.style().polish(self.ea_status)
        self.enabled_box.blockSignals(True)
        self.enabled_box.setChecked(self.enabled.get(t.data_dir, True))
        self.enabled_box.blockSignals(False)
        self._fill_chats()

    def _toggle_enabled(self, on: bool) -> None:
        if t := self.current():
            self.enabled[t.data_dir] = on

    def _fill_chats(self) -> None:
        t = self.current()
        selected = self.selection.get(t.data_dir, set()) if t else set()
        needle = self.filter.text().strip().lower()
        self.chat_list.blockSignals(True)
        self.chat_list.clear()
        if not self.chats:
            self.chat_list.addItem("Sign in to Telegram to list your channels.")
        for chat_id, title in sorted(self.chats, key=lambda c: (c[0] not in selected, c[1].lower())):
            if needle and needle not in title.lower():
                continue
            item = QListWidgetItem(title)
            item.setData(Qt.UserRole, chat_id)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if chat_id in selected else Qt.Unchecked)
            if not t:
                item.setFlags(Qt.NoItemFlags)
            self.chat_list.addItem(item)
        self.chat_list.blockSignals(False)

    def _chat_toggled(self, item: QListWidgetItem) -> None:
        t = self.current()
        chat_id = item.data(Qt.UserRole)
        if not t or chat_id is None:
            return
        sel = self.selection.setdefault(t.data_dir, set())
        if item.checkState() == Qt.Checked:
            sel.add(chat_id)
        else:
            sel.discard(chat_id)
        row = self.term_list.currentRow()
        self.term_list.blockSignals(True)
        self._fill_terminals()
        self.term_list.setCurrentRow(row)
        self.term_list.blockSignals(False)

    @asyncSlot()
    async def _load_chats(self) -> None:
        if not self.tg.authorized:
            QMessageBox.information(self, "Telegram", "Sign in to Telegram first.")
            return
        self.reload_btn.setEnabled(False)
        self.reload_btn.setText("Loading channels...")
        try:
            self.chats = await self.tg.list_chats()
            self.config.channel_titles.update({str(cid): title for cid, title in self.chats})
        except Exception as e:
            QMessageBox.warning(self, "Telegram", f"Could not load channels: {e}")
        finally:
            self.reload_btn.setEnabled(True)
            self.reload_btn.setText("Reload channels from Telegram")
        self._fill_chats()

    def _install(self) -> None:
        t = self.current()
        if not t:
            return
        self.install_btn.setEnabled(False)
        self.install_btn.setText("Installing...")
        self.repaint()
        try:
            ok, msg = install_ea(t)
        finally:
            self.install_btn.setEnabled(True)
            self.install_btn.setText("Install / update EA")
        (QMessageBox.information if ok else QMessageBox.warning)(self, "Install EA", msg)
        self._show_terminal(self.term_list.currentRow())

    def _save(self) -> None:
        new_terms = []
        by_dir = {t.data_dir: t for t in self.terminals}
        for data_dir, chans in self.selection.items():
            t = by_dir.get(data_dir)
            old = self.config.terminal(data_dir)
            if not chans and not old:
                continue
            new_terms.append(TerminalConfig(
                data_dir=data_dir,
                name=((f"{t.name} ({t.login})" if t.login else t.name) if t else (old.name if old else data_dir)),
                install_dir=(t.install_dir if t else (old.install_dir if old else "")),
                channels=sorted(chans),
                enabled=self.enabled.get(data_dir, True),
            ))
        self.config.terminals = [t for t in new_terms if t.channels]
        self.config.save()
        self.accept()
