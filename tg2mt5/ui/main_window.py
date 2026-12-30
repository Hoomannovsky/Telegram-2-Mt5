"""Main window: Telegram status, live signal log, terminal status table."""
from __future__ import annotations

import asyncio
import html
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (QAbstractItemView, QHBoxLayout, QHeaderView, QLabel, QMainWindow,
                               QMessageBox, QPushButton, QTableWidget, QTableWidgetItem, QTextEdit,
                               QVBoxLayout, QWidget)
from qasync import asyncSlot

from ..bridge import bridge_for
from ..config import APP_NAME, APP_VERSION, AppConfig
from ..mt5_setup import set_up
from ..terminals import find_terminals, terminal_from_path
from ..models import IncomingMessage
from ..router import LogEntry, Router
from ..store import SignalStore
from ..telegram_service import TelegramService
from . import style
from .login_dialog import LoginDialog
from .settings_dialog import SettingsDialog
from .terminal_dialog import TerminalDialog

LEVEL_COLORS = {"info": style.TEXT, "signal": style.SIGNAL, "update": style.ACCENT,
                "warn": style.WARN, "error": style.ERROR, "ok": style.OK, "muted": style.MUTED}

HELP_TEXT = f"""<b>{APP_NAME} {APP_VERSION}</b><br><br>
<b>1. Telegram</b>: sign in with your phone number.<br>
<b>2. Configure MetaTrader</b>: pick an MT5 terminal, tick the channels it should copy, choose the
trade size, layers and TPs, and click <i>Set up</i>. The app installs the EA, restarts that MT5 and turns on Algo Trading.<br>
<b>3. After restarting MT5 or the PC</b>: click <i>Start MetaTrader</i>, because MT5 does not remember the chart the app
opened. (To avoid this, drag <i>Expert Advisors &gt; TG2MT5 &gt; TG2MT5_Copier</i> onto a chart yourself once.)<br>
<b>4.</b> Keep this app running. New signals and updates appear in the log, and the table shows whether each EA is online.<br><br>
Use <i>Settings &gt; Parser test</i> to check how a message from your channel will be read.<br>
Always test on a <b>demo account</b> first."""


class MainWindow(QMainWindow):
    def __init__(self, config: AppConfig, store: SignalStore, tg: TelegramService):
        super().__init__()
        self.config, self.store, self.tg = config, store, tg
        self.router = Router(lambda: self.config, store, name_of=lambda t: self.display_name(t))
        self.setWindowTitle(APP_NAME)
        self.resize(980, 680)

        # header
        title = QLabel(APP_NAME)
        title.setObjectName("title")
        self.tg_status = QLabel("Not signed in to Telegram.")
        self.tg_status.setProperty("status", "warn")
        self.tg_btn = QPushButton("Sign in")
        self.tg_btn.clicked.connect(self._telegram_clicked)
        settings_btn = QPushButton("Settings")
        settings_btn.clicked.connect(self._open_settings)
        header = QHBoxLayout()
        col = QVBoxLayout()
        col.addWidget(title)
        col.addWidget(self.tg_status)
        header.addLayout(col, 1)
        header.addWidget(self.tg_btn)
        header.addWidget(settings_btn)

        # log
        log_title = QLabel("Latest signals / messages")
        log_title.setObjectName("section")
        self.log_view = QTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.document().setMaximumBlockCount(2000)

        # terminals
        term_title = QLabel("MetaTrader terminals")
        term_title.setObjectName("section")
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Terminal", "Account", "EA", "Channels"])
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setSelectionMode(QAbstractItemView.NoSelection)
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.Stretch)
        self.table.setFixedHeight(150)

        configure = QPushButton("Configure MetaTrader")
        configure.setObjectName("primary")
        configure.clicked.connect(self._open_terminals)
        self.configure_btn = configure
        self.start_btn = QPushButton("Start MetaTrader")
        self.start_btn.setToolTip("Start MT5 with the copier running, for every terminal where it is not running")
        self.start_btn.clicked.connect(self._start_terminals)
        self._starting = False
        help_btn = QPushButton("Help")
        help_btn.clicked.connect(lambda: QMessageBox.information(self, "Help", HELP_TEXT))
        buttons = QHBoxLayout()
        buttons.addStretch()
        buttons.addWidget(help_btn)
        buttons.addWidget(self.start_btn)
        buttons.addWidget(configure)

        root = QWidget()
        lay = QVBoxLayout(root)
        lay.setContentsMargins(18, 14, 18, 14)
        lay.addLayout(header)
        lay.addWidget(log_title)
        lay.addWidget(self.log_view, 1)
        lay.addWidget(term_title)
        lay.addWidget(self.table)
        lay.addLayout(buttons)
        self.setCentralWidget(root)

        tg.connection_changed.connect(self._on_connection)
        tg.message_received.connect(self._on_message)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._poll_terminals)
        self.timer.start(1000)
        self._accounts: dict[str, str] = {}
        self._reported_waiting: set[str] = set()
        self._refresh_table()
        self._warned_dirs: set[str] = set()
        self.scan_timer = QTimer(self)
        self.scan_timer.timeout.connect(self._check_unassigned_eas)
        self.scan_timer.start(20000)
        QTimer.singleShot(3000, self._check_unassigned_eas)
        self.log("muted", f"{APP_NAME} {APP_VERSION} started.")

    # ------------------------------------------------------------------
    def log(self, level: str, text: str) -> None:
        color = LEVEL_COLORS.get(level, style.TEXT)
        stamp = time.strftime("%H:%M:%S")
        self.log_view.append(f"<span style='color:{style.MUTED}'>{stamp}</span> "
                             f"<span style='color:{color}; white-space:pre'>{html.escape(text)}</span>")

    async def startup(self) -> None:
        creds = self.config.api_credentials()
        if creds:
            self.tg.configure(*creds)
            if await self.tg.start():
                if not self.config.terminals:
                    self.log("warn", "No terminal is copying any channel yet: click Configure MetaTrader.")
                return
        QTimer.singleShot(0, self._ask_sign_in)

    def _ask_sign_in(self) -> None:
        answer = QMessageBox.question(self, "Telegram account", "No Telegram account detected. Sign in now?")
        if answer == QMessageBox.Yes:
            self._sign_in()

    def _sign_in(self) -> None:
        if LoginDialog(self.config, self.tg, self).exec() and not self.config.terminals:
            QTimer.singleShot(0, self._open_terminals)

    def _telegram_clicked(self) -> None:
        if self.tg.authorized:
            if QMessageBox.question(self, "Telegram", "Sign out of Telegram?") == QMessageBox.Yes:
                self._logout()
        else:
            self._sign_in()

    @asyncSlot()
    async def _logout(self) -> None:
        await self.tg.logout()

    def _on_connection(self, ok: bool, text: str) -> None:
        self.tg_status.setText(text)
        self.tg_status.setProperty("status", "ok" if ok else "warn")
        self.tg_status.style().unpolish(self.tg_status)
        self.tg_status.style().polish(self.tg_status)
        self.tg_btn.setText("Sign out" if ok else "Sign in")
        self.log("ok" if ok else "warn", text)

    def _on_message(self, msg: IncomingMessage) -> None:
        try:
            entries: list[LogEntry] = self.router.handle(msg)
        except Exception as e:  # never let one odd message stop the copier
            entries = [LogEntry("error", f"Error handling message {msg.msg_id}: {e}")]
        for e in entries:
            self.log(e.level, e.text)

    def _open_settings(self) -> None:
        if SettingsDialog(self.config, self).exec():
            self.router.reload()
            self.log("muted", "Settings saved.")

    def _open_terminals(self) -> None:
        if TerminalDialog(self.config, self.tg, self).exec():
            self._refresh_table()
            for t in self.config.terminals:
                titles = ", ".join(self.config.channel_title(c) for c in t.channels)
                self.log("muted", f"{t.name}: copying {titles}")

    def _stopped_terminals(self) -> list:
        return [t for t in self.config.terminals if t.enabled and not bridge_for(t.data_dir).status().online]

    @asyncSlot()
    async def _start_terminals(self) -> None:
        stopped = self._stopped_terminals()
        if not stopped or self._starting:
            return
        names = "\n".join(f"  \u2022 {self.display_name(t)}" for t in stopped)
        if QMessageBox.question(
                self, "Start MetaTrader",
                f"Start the copier in:\n{names}\n\nIf that MT5 is already open, it is closed and reopened, which "
                "pauses its other EAs for about a minute. Algo Trading is turned on.") != QMessageBox.Yes:
            return
        self._starting = True
        self.start_btn.setEnabled(False)
        self.configure_btn.setEnabled(False)
        try:
            for t in stopped:
                name = self.display_name(t)
                self.log("muted", f"  [{name}] starting MetaTrader...")
                term = terminal_from_path(t.data_dir)
                if not term:
                    self.log("error", f"  [{name}] this MT5 was not found any more. Open Configure MetaTrader.")
                    continue
                result = await asyncio.to_thread(set_up, term, t.auto_attached)
                t.auto_attached = result.attached or (t.auto_attached and not result.ok)
                self.config.save()
                self.log("ok" if result.ok else "warn", f"  [{name}] " + " ".join(result.message.split()))
        except Exception as e:
            self.log("error", f"Could not start MetaTrader: {e}")
        finally:
            self._starting = False
            self.configure_btn.setEnabled(True)
            self._refresh_table()

    def _check_unassigned_eas(self) -> None:
        """The EA is running in a terminal that has no channels assigned: tell the user."""
        configured = {t.data_dir for t in self.config.terminals if t.channels}
        try:
            terms = find_terminals()
        except OSError:
            return
        for term in terms:
            if term.data_dir in configured or term.data_dir in self._warned_dirs:
                continue
            if bridge_for(term.data_dir).status().online:
                self._warned_dirs.add(term.data_dir)
                self.log("warn", f"The EA is running in '{term.label.strip()}' but no channels are assigned to that "
                                 "terminal. Open Configure MetaTrader, select it and tick its channels.")

    # ------------------------------------------------------------------
    def display_name(self, t) -> str:
        """Terminal name plus account number, so two 'MetaTrader 5' installs can be told apart."""
        if t.data_dir not in self._accounts:
            from pathlib import Path
            from ..terminals import read_account
            self._accounts[t.data_dir] = read_account(Path(t.data_dir))[0]
        acct = bridge_for(t.data_dir).status().values.get("login") or self._accounts[t.data_dir]
        return f"{t.name} ({acct})" if acct and acct not in t.name else t.name

    def _poll_terminals(self) -> None:
        now = time.time()
        for t in self.config.terminals:
            bridge = bridge_for(t.data_dir)
            name = self.display_name(t)
            for ack in bridge.poll_acks():
                level = "ok" if ack.ok else "warn"
                for line in ack.lines or ["(no details)"]:
                    self.log(level, f"  [{name}] {line}")
                    if "Unknown action 'OPEN_APP'" in line:
                        self.log("error", f"  [{name}] signal NOT traded: the EA is too old for the trade settings in "
                                          "the app. Open Configure MetaTrader and click Set up.")
            self._check_waiting(t, bridge, name, now)
        self._refresh_table()

    def _check_waiting(self, t, bridge, name: str, now: float) -> None:
        """Explain commands that sit in a terminal's inbox instead of being executed."""
        try:
            waiting = [p for p in bridge.inbox.glob("*.cmd") if now - p.stat().st_mtime > 6]
        except OSError:
            return
        new = [p for p in waiting if p.name not in self._reported_waiting]
        if not new:
            return
        self._reported_waiting.update(p.name for p in new)
        st = bridge.status(now)
        if not st.online:
            self.log("warn", f"  [{name}] {len(new)} command(s) waiting: the EA is not running in this terminal. "
                             "Click Start MetaTrader, or untick this terminal's channels.")
        elif not st.trade_allowed:
            self.log("warn", f"  [{name}] {len(new)} command(s) waiting: Algo Trading is OFF in this terminal.")
        elif st.values.get("waiting") is None:
            self.log("warn", f"  [{name}] the EA is running but did not take the command. It is an old EA version: "
                             "open Configure MetaTrader and click Set up.")
        elif st.values.get("waiting", "0") == "0":
            self.log("error", f"  [{name}] the EA cannot see the command files. The EA reads "
                              f"{st.values.get('data_path', '?')}\\MQL5\\Files\\TG2MT5\\inbox, the app writes "
                              f"{bridge.inbox}. Please send this line to support.")
        else:
            self.log("error", f"  [{name}] the EA sees {st.values.get('waiting')} command(s) but did not execute them. "
                              "Check MT5 Toolbox > Experts for TG2MT5 messages.")

    def _refresh_table(self) -> None:
        terms = self.config.terminals
        self.start_btn.setEnabled(not self._starting and bool(self._stopped_terminals()))
        self.table.setRowCount(max(1, len(terms)))
        if not terms:
            self.table.setSpan(0, 0, 1, 4)
            item = QTableWidgetItem("No terminal configured yet. Click Configure MetaTrader.")
            item.setForeground(Qt.gray)
            self.table.setItem(0, 0, item)
            return
        self.table.clearSpans()
        for row, t in enumerate(terms):
            st = bridge_for(t.data_dir).status()
            v = st.values
            account = f"{v.get('login', '')} • {v.get('balance', '')} {v.get('currency', '')}" if st.online else "-"
            ea = st.summary() if t.enabled else "Disabled"
            if t.enabled and not st.online:
                ea = "EA not running in this terminal"
            if st.online and v.get("positions"):
                ea += f" • {v.get('positions')} pos / {v.get('orders', '0')} pending"
            if st.online:
                ea += f" \u2022 v{v.get('version', '?')}"
            cells = [self.display_name(t), account, ea, ", ".join(self.config.channel_title(c) for c in t.channels)]
            tip = "\n".join(f"{k}: {v.get(k)}" for k in ("version", "processed", "waiting", "last", "data_path") if v.get(k))
            for col, text in enumerate(cells):
                item = QTableWidgetItem(text)
                item.setToolTip(tip or t.data_dir)
                if col == 2:
                    ok = st.online and st.trade_allowed and t.enabled
                    item.setForeground(Qt.green if ok else Qt.yellow)
                self.table.setItem(row, col, item)
