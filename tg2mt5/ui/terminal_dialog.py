"""Configure MetaTrader: pick MT5 terminals, install the EA, choose channels per terminal."""
from __future__ import annotations

import asyncio
from dataclasses import replace

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMessageBox, QPushButton, QSpinBox,
                               QSplitter, QVBoxLayout, QWidget)
from qasync import asyncSlot

from ..bridge import bridge_for
from ..config import AppConfig, TerminalConfig, TradeSettings
from ..mt5_setup import is_ready, set_up
from ..telegram_service import TelegramService
from ..terminals import Mt5Terminal, ea_state, find_terminals, terminal_from_path


class TerminalDialog(QDialog):
    def __init__(self, config: AppConfig, tg: TelegramService, parent=None):
        super().__init__(parent)
        self.config, self.tg = config, tg
        self.setWindowTitle("Configure MetaTrader 5")
        self.resize(980, 760)
        self.terminals: list[Mt5Terminal] = []
        # working copy of channel selections: data_dir -> set(chat ids)
        self.selection: dict[str, set[int]] = {t.data_dir: set(t.channels) for t in config.terminals}
        self.enabled: dict[str, bool] = {t.data_dir: t.enabled for t in config.terminals}
        # trade settings; None = the EA inputs in MT5 (kept for terminals configured before this existed)
        self.trade: dict[str, TradeSettings | None] = {
            t.data_dir: replace(t.trade, tps=list(t.trade.tps)) if t.trade else None for t in config.terminals}
        self._busy = False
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
        self.install_btn = QPushButton("Set up")
        self.install_btn.setObjectName("primary")
        self.install_btn.clicked.connect(self._install)
        self.enabled_box = QCheckBox("Copy signals to this terminal")
        self.enabled_box.toggled.connect(self._toggle_enabled)
        trade_panel = self._build_trade_panel()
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
        rl.addWidget(trade_panel)

        split = QSplitter()
        split.addWidget(left)
        split.addWidget(right)
        split.setSizes([360, 580])

        self.split = split
        save = QPushButton("Save")
        save.setObjectName("primary")
        save.clicked.connect(self._save)
        self.save_btn = save
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        self.cancel_btn = cancel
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
    def _build_trade_panel(self) -> QWidget:
        self.managed_box = QCheckBox("Set lots, layers and TPs here (instead of in MT5)")
        self.layers = QSpinBox()
        self.layers.setRange(1, 20)
        self.layers.setToolTip("Entries per signal, spread over the signal's zone. 1 = a single entry.")
        self.lot_mode = QComboBox()
        self.lot_mode.addItem("Fixed lots per order", "FIXED")
        self.lot_mode.addItem("Risk % per signal", "RISK")
        self.lot = QDoubleSpinBox()
        self.lot.setRange(0.01, 100)
        self.lot.setDecimals(2)
        self.lot.setSingleStep(0.01)
        self.lot.setSuffix(" lots")
        self.risk = QDoubleSpinBox()
        self.risk.setRange(0.1, 100)
        self.risk.setDecimals(1)
        self.risk.setSingleStep(0.5)
        self.risk.setSuffix(" %")
        self.tp_boxes = [QCheckBox(f"TP{i}") for i in range(1, 6)]
        self.hold_box = QCheckBox("Runner on \"Hold\"")
        self.hold_box.setToolTip("Also open an order without TP when the signal says e.g. \"TP4: Hold\".")
        self.trade_summary = QLabel("")
        self.trade_summary.setObjectName("hint")
        self.trade_summary.setWordWrap(True)

        size = QHBoxLayout()
        size.addWidget(self.lot_mode, 1)
        size.addWidget(self.lot, 1)
        size.addWidget(self.risk, 1)
        tps = QHBoxLayout()
        for box in (*self.tp_boxes, self.hold_box):
            tps.addWidget(box)
        tps.addStretch()
        self.trade_fields = QWidget()
        form = QFormLayout(self.trade_fields)
        form.setContentsMargins(0, 0, 0, 0)
        form.addRow("Trade size", size)
        form.addRow("Entry layers", self.layers)
        form.addRow("Take profits", tps)

        self.managed_box.toggled.connect(self._trade_changed)
        self.lot_mode.currentIndexChanged.connect(self._trade_changed)
        for spin in (self.layers, self.lot, self.risk):
            spin.valueChanged.connect(self._trade_changed)
        for box in (*self.tp_boxes, self.hold_box):
            box.toggled.connect(self._trade_changed)

        panel = QWidget()
        lay = QVBoxLayout(panel)
        lay.setContentsMargins(0, 0, 0, 0)
        title = QLabel("Trade settings")
        title.setObjectName("section")
        for w in (title, self.managed_box, self.trade_fields, self.trade_summary):
            lay.addWidget(w)
        return panel

    def _show_trade(self, data_dir: str) -> None:
        settings = self.trade.setdefault(data_dir, TradeSettings())  # new terminals: managed by the app
        v = settings or TradeSettings()
        widgets = [self.managed_box, self.layers, self.lot_mode, self.lot, self.risk, *self.tp_boxes, self.hold_box]
        for w in widgets:
            w.blockSignals(True)
        self.managed_box.setChecked(settings is not None)
        self.layers.setValue(v.layers)
        self.lot_mode.setCurrentIndex(max(0, self.lot_mode.findData(v.lot_mode)))
        self.lot.setValue(v.lot)
        self.risk.setValue(v.risk_percent)
        for i, box in enumerate(self.tp_boxes, start=1):
            box.setChecked(i in v.tps)
        self.hold_box.setChecked(v.hold_tp)
        for w in widgets:
            w.blockSignals(False)
        self._update_trade_hint(settings)

    def _trade_changed(self, *_args) -> None:
        t = self.current()
        if not t:
            return
        settings = None
        if self.managed_box.isChecked():
            settings = TradeSettings(
                layers=self.layers.value(), lot_mode=self.lot_mode.currentData(), lot=round(self.lot.value(), 2),
                risk_percent=round(self.risk.value(), 1),
                tps=[i for i, box in enumerate(self.tp_boxes, start=1) if box.isChecked()],
                hold_tp=self.hold_box.isChecked())
        self.trade[t.data_dir] = settings
        self._update_trade_hint(settings)

    def _update_trade_hint(self, settings: TradeSettings | None) -> None:
        risk = self.lot_mode.currentData() == "RISK"
        self.trade_fields.setEnabled(settings is not None)
        self.lot.setVisible(not risk)
        self.risk.setVisible(risk)
        if settings is None:
            text = "Using the EA inputs in MT5 (press F7 on the chart)."
        elif not settings.tps:
            text = "Tick at least one TP."
        else:
            text = settings.summary() + "."
            if risk:
                text += (" The broker's minimum lot applies to every order, so on a small account many orders can risk "
                         "more than this. Fewer layers or TPs help.")
        self.trade_summary.setText(text)

    def _problem(self, data_dir: str) -> str:
        """Why these settings cannot be saved ('' = fine)."""
        s = self.trade.get(data_dir)
        if self.selection.get(data_dir) and s is not None and not s.tps:
            return "Tick at least one take profit (TP1 to TP5)."
        return ""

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
        self._show_trade(t.data_dir)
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

    @asyncSlot()
    async def _install(self) -> None:
        t = self.current()
        if not t or self._busy:
            return
        if not self.selection.get(t.data_dir):
            QMessageBox.information(self, "Set up", "First tick the channel(s) this terminal should copy.")
            return
        if problem := self._problem(t.data_dir):
            QMessageBox.warning(self, "Set up", problem)
            return
        if not is_ready(t):
            answer = QMessageBox.question(
                self, "Set up",
                f"The app will now install the EA in {t.label}, close and reopen that MT5, and turn on Algo Trading. "
                "New signals are then traded automatically on that account.\n\n"
                "Open trades keep their SL and TP while MT5 restarts, but trailing stops and other EAs in it pause "
                "for about a minute.\n\nContinue?")
            if answer != QMessageBox.Yes:
                return
        self._persist([t.data_dir])
        entry = self.config.terminal(t.data_dir)
        self._set_busy(True)
        try:
            result = await asyncio.to_thread(set_up, t, entry.auto_attached)
            entry.auto_attached = result.attached or (entry.auto_attached and not result.ok)
            self.config.save()
        except Exception as e:
            QMessageBox.warning(self, "Set up", f"Setup failed: {e}")
            return
        finally:
            self._set_busy(False)
            self._show_terminal(self.term_list.currentRow())
        (QMessageBox.information if result.ok else QMessageBox.warning)(self, "Set up", result.message)

    def _set_busy(self, busy: bool) -> None:
        self._busy = busy
        self.split.setEnabled(not busy)
        self.save_btn.setEnabled(not busy)
        self.cancel_btn.setEnabled(not busy)
        self.install_btn.setText("Setting up, please wait..." if busy else "Set up")

    def reject(self) -> None:
        if not self._busy:  # don't close the window halfway through a restart of MT5
            super().reject()

    def _persist(self, data_dirs: list[str]) -> None:
        """Write the given terminals to the config; the others stay as they were."""
        by_dir = {t.data_dir: t for t in self.terminals}
        for data_dir in data_dirs:
            t, old = by_dir.get(data_dir), self.config.terminal(data_dir)
            chans = self.selection.get(data_dir)
            entry = TerminalConfig(
                data_dir=data_dir,
                name=((f"{t.name} ({t.login})" if t.login else t.name) if t else (old.name if old else data_dir)),
                install_dir=(t.install_dir if t else (old.install_dir if old else "")),
                channels=sorted(chans or ()),
                enabled=self.enabled.get(data_dir, True),
                trade=self.trade.get(data_dir, TradeSettings()),
                auto_attached=old.auto_attached if old else False,
            )
            if old:
                self.config.terminals[self.config.terminals.index(old)] = entry
            else:
                self.config.terminals.append(entry)
        self.config.terminals = [t for t in self.config.terminals if t.channels]
        self.config.save()

    def _save(self) -> None:
        for data_dir in self.selection:
            if problem := self._problem(data_dir):
                for row, t in enumerate(self.terminals):
                    if t.data_dir == data_dir:
                        self.term_list.setCurrentRow(row)
                QMessageBox.warning(self, "Trade settings", problem)
                return
        self._persist(list(self.selection))
        self.accept()
