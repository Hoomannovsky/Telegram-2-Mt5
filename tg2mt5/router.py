"""Message -> parse -> link to a signal -> command file for each mapped terminal."""
from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Callable, Optional

from .bridge import TerminalBridge, bridge_for
from .commands import diff_levels, open_command, update_command, with_trade_settings
from .config import AppConfig, TerminalConfig
from .models import IncomingMessage, ParseResult, SignalUpdate
from .signal_parser import SignalParser
from .store import SignalStore, StoredSignal


@dataclass
class LogEntry:
    level: str  # "info" | "signal" | "update" | "warn" | "error"
    text: str


def _preview(text: str, n: int = 70) -> str:
    one = " ".join(text.split())
    return one if len(one) <= n else one[: n - 1] + "…"


class Router:
    def __init__(self, config: Callable[[], AppConfig], store: SignalStore,
                 bridges: Callable[[str], TerminalBridge] = bridge_for,
                 clock: Callable[[], float] = time.time,
                 name_of: Optional[Callable[[TerminalConfig], str]] = None):
        self._config = config
        self.store = store
        self._bridges = bridges
        self._clock = clock
        self._name_of = name_of or (lambda t: t.name or t.data_dir)
        self.parser: Optional[SignalParser] = None
        self.reload()

    @property
    def config(self) -> AppConfig:
        return self._config()

    def reload(self) -> None:
        cfg = self.config
        self.parser = SignalParser(cfg.keywords, cfg.aliases(), cfg.require_sl_or_tp)

    # ------------------------------------------------------------------
    def handle(self, msg: IncomingMessage) -> list[LogEntry]:
        cfg = self.config
        targets = cfg.terminals_for_chat(msg.chat_id)
        if not targets:
            return []
        title = msg.chat_title or cfg.channel_title(msg.chat_id)
        result = self.parser.parse(msg.text)
        logs = [LogEntry("info", f"[{title}] {'(edited) ' if msg.edited else ''}{_preview(msg.text)}")]

        if result.kind in ("none", "skip"):
            logs.append(LogEntry("info", f"  → {result.describe()}"))
            return logs
        if msg.edited:
            return logs + self._handle_edit(msg, result, targets, title)

        age = self._clock() - msg.date
        if age > cfg.max_signal_age_sec:
            logs.append(LogEntry("warn", f"  → {result.describe()} — ignored, message is {int(age)}s old"))
            return logs
        if result.kind == "signal":
            return logs + self._open(msg, result, targets, title)
        return logs + self._update(msg, result.update, targets, title)

    # ------------------------------------------------------------------
    def _open(self, msg, result: ParseResult, targets, title) -> list[LogEntry]:
        if self.store.get(msg.chat_id, msg.msg_id):
            return [LogEntry("warn", "  → already processed")]
        stored = self.store.add(msg.chat_id, msg.msg_id, result.signal, msg.text, created=self._clock())
        cmd = open_command(stored.sig, result.signal, title)
        return [LogEntry("signal", f"  → #{stored.sig} {result.signal.describe()}")] + self._send(targets, cmd)

    def _find_target_signal(self, msg: IncomingMessage) -> Optional[StoredSignal]:
        cfg = self.config
        stored = self.store.get(msg.chat_id, msg.reply_to) if msg.reply_to else None
        if stored is None and cfg.link_updates_to_last_signal:
            stored = self.store.last_for_chat(msg.chat_id, cfg.last_signal_max_age_hours * 3600, now=self._clock())
        return stored

    def _update(self, msg, update: SignalUpdate, targets, title) -> list[LogEntry]:
        stored = self._find_target_signal(msg)
        if stored is None:
            return [LogEntry("warn", f"  → {update.describe()} — no open signal to apply it to")]
        self._drop_implausible(update, stored)
        if not update.is_actionable():
            return [LogEntry("info", f"  → #{stored.sig}: {update.describe()} (info only)")]
        cmd = update_command(stored.sig, update, title)
        return [LogEntry("update", f"  → #{stored.sig} {stored.signal.side} {stored.signal.symbol}: "
                                   f"{update.describe()}")] + self._send(targets, cmd)

    def _handle_edit(self, msg, result: ParseResult, targets, title) -> list[LogEntry]:
        stored = self.store.get(msg.chat_id, msg.msg_id)
        if stored is None:
            # A message edited into a signal (e.g. "GOLD BUY NOW" later edited to add SL/TP).
            if result.kind == "signal" and self._clock() - msg.date <= self.config.max_signal_age_sec:
                return self._open(msg, result, targets, title)
            return [LogEntry("info", "  → edit ignored")]

        logs: list[LogEntry] = []
        if result.kind == "signal":
            changes = diff_levels(stored.signal, result.signal)
            if changes and result.signal.side == stored.signal.side and result.signal.symbol == stored.signal.symbol:
                logs.append(LogEntry("update", f"  → #{stored.sig} edited: {changes.describe()}"))
                logs += self._send(targets, update_command(stored.sig, changes, title))
            self.store.update(stored.sig, result.signal, msg.text)
        # Channels often append "TP1 HIT, close 20%..." to the original post.
        if msg.text.startswith(stored.text) and len(msg.text) > len(stored.text):
            appended = self.parser.parse_update(msg.text[len(stored.text):])
            self._drop_implausible(appended, stored)
            if appended.is_actionable():
                logs.append(LogEntry("update", f"  → #{stored.sig} edit added: {appended.describe()}"))
                logs += self._send(targets, update_command(stored.sig, appended, title))
            if result.kind != "signal":
                self.store.update(stored.sig, stored.signal, msg.text)
        return logs or [LogEntry("info", "  → edit: nothing to change")]

    @staticmethod
    def _drop_implausible(update: SignalUpdate, stored: StoredSignal) -> None:
        """Ignore 'new SL/TP' numbers that are nowhere near the signal's prices."""
        s = stored.signal
        ref = s.sl or s.entry_lo or (s.numeric_tps() or [None])[0]
        if not ref:
            return
        ok = lambda x: abs(x - ref) <= 0.15 * abs(ref)  # noqa: E731
        if update.new_sl is not None and not ok(update.new_sl):
            update.new_sl = None
        update.new_tps = {k: v for k, v in update.new_tps.items() if ok(v)}

    def _send(self, targets: list[TerminalConfig], cmd: dict) -> list[LogEntry]:
        logs = []
        for t in targets:
            name = self._name_of(t)
            try:
                self._bridges(t.data_dir).send(with_trade_settings(cmd, t.trade))
                logs.append(LogEntry("info", f"     sent to {name}"))
            except OSError as e:
                logs.append(LogEntry("error", f"     could not write command for {name}: {e}"))
        return logs
