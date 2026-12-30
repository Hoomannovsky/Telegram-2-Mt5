"""App settings: keyword lists, symbol aliases, skip words, general options, parser test."""
from __future__ import annotations

from PySide6.QtWidgets import (QCheckBox, QDialog, QFormLayout, QHBoxLayout, QLabel, QPlainTextEdit,
                               QPushButton, QScrollArea, QSpinBox, QTabWidget, QVBoxLayout, QWidget)

from ..commands import open_command, serialize, update_command
from ..config import DEFAULT_ALIASES, AppConfig, Keywords
from ..signal_parser import SignalParser

KEYWORD_FIELDS = [
    ("buy", "Buy commands"),
    ("sell", "Sell commands"),
    ("close", "Close commands (close everything)"),
    ("partial_close", "Partial close words (used with a %, e.g. \"close 20%\")"),
    ("breakeven", "Breakeven commands"),
    ("sl_hit", "SL hit messages (close what is left + delete pending layers)"),
    ("cancel", "Cancel commands (delete unfilled pending orders)"),
    ("modify", "Modify commands (with a new SL/TP price)"),
    ("layer", "Layer commands"),
]


def _join(words: list[str]) -> str:
    return ", ".join(words)


def _split(text: str) -> list[str]:
    return [w.strip().upper() for w in text.replace("\n", ",").split(",") if w.strip()]


class SettingsDialog(QDialog):
    def __init__(self, config: AppConfig, parent=None):
        super().__init__(parent)
        self.config = config
        self.setWindowTitle("App settings")
        self.resize(820, 640)
        tabs = QTabWidget()

        # --- Signal commands
        self.kw_edits: dict[str, QPlainTextEdit] = {}
        inner = QWidget()
        inner.setObjectName("scrollInner")
        form = QVBoxLayout(inner)
        for key, label in KEYWORD_FIELDS:
            lab = QLabel(label)
            lab.setObjectName("section")
            edit = QPlainTextEdit(_join(getattr(config.keywords, key)))
            edit.setFixedHeight(54)
            form.addWidget(lab)
            form.addWidget(edit)
            self.kw_edits[key] = edit
        reset = QPushButton("Reset to defaults")
        reset.clicked.connect(self._reset_keywords)
        form.addWidget(reset)
        form.addStretch()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(inner)
        tabs.addTab(scroll, "Signal commands")

        # --- Symbols
        sym = QWidget()
        sl = QVBoxLayout(sym)
        h = QLabel("Extra symbol names, one per line: <b>NAME IN MESSAGE = SYMBOL</b> (e.g. <code>GOLD = XAUUSD</code>).<br>"
                   "Broker prefixes/suffixes such as XAUUSD.m or XAUUSDm are detected by the EA automatically.")
        h.setWordWrap(True)
        h.setObjectName("hint")
        self.alias_edit = QPlainTextEdit("\n".join(f"{k} = {v}" for k, v in config.symbol_aliases.items()))
        builtin = QLabel("Built in: " + ", ".join(f"{k}→{v}" for k, v in DEFAULT_ALIASES.items() if k != v)
                         + ". Forex pairs (EURUSD, EUR/USD...) are always recognised.")
        builtin.setWordWrap(True)
        builtin.setObjectName("hint")
        sl.addWidget(h)
        sl.addWidget(self.alias_edit, 1)
        sl.addWidget(builtin)
        tabs.addTab(sym, "Symbols")

        # --- Skip commands
        skip = QWidget()
        kl = QVBoxLayout(skip)
        sh = QLabel("Messages containing any of these words are ignored completely (comma separated).")
        sh.setObjectName("hint")
        self.skip_edit = QPlainTextEdit(_join(config.keywords.skip))
        kl.addWidget(sh)
        kl.addWidget(self.skip_edit, 1)
        tabs.addTab(skip, "Skip commands")

        # --- General
        gen = QWidget()
        gl = QFormLayout(gen)
        self.max_age = QSpinBox()
        self.max_age.setRange(10, 3600)
        self.max_age.setSuffix(" s")
        self.max_age.setValue(config.max_signal_age_sec)
        self.link_last = QCheckBox("Apply updates that are not a reply to the channel's latest signal")
        self.link_last.setChecked(config.link_updates_to_last_signal)
        self.last_age = QSpinBox()
        self.last_age.setRange(1, 24 * 30)
        self.last_age.setSuffix(" h")
        self.last_age.setValue(config.last_signal_max_age_hours)
        self.require = QCheckBox("Only treat a message as a new signal if it has an SL or TP")
        self.require.setChecked(config.require_sl_or_tp)
        gl.addRow("Ignore messages older than", self.max_age)
        gl.addRow(self.link_last)
        gl.addRow("… if that signal is newer than", self.last_age)
        gl.addRow(self.require)
        note = QLabel("Lot size, layers and TPs are set per terminal in Configure MetaTrader. Extras such as breakeven "
                      "offset and trailing stop are in the EA inputs inside MT5 (press F7 on the chart).")
        note.setWordWrap(True)
        note.setObjectName("hint")
        gl.addRow(note)
        tabs.addTab(gen, "General")

        # --- Parser test
        test = QWidget()
        tl = QVBoxLayout(test)
        tl.addWidget(QLabel("Paste a message from your channel to see how it will be understood:"))
        self.test_in = QPlainTextEdit()
        self.test_in.setPlaceholderText("GOLD BUY ZONE 3649 - 3643\nSL : 3638\nTP1 : 3654\nTP2 : 3659")
        self.test_out = QPlainTextEdit()
        self.test_out.setReadOnly(True)
        run = QPushButton("Test (uses the settings on the other tabs)")
        run.setObjectName("primary")
        run.clicked.connect(self._run_test)
        tl.addWidget(self.test_in, 1)
        tl.addWidget(run)
        tl.addWidget(self.test_out, 1)
        tabs.addTab(test, "Parser test")

        save = QPushButton("Save")
        save.setObjectName("primary")
        save.clicked.connect(self._save)
        cancel = QPushButton("Cancel")
        cancel.clicked.connect(self.reject)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(cancel)
        row.addWidget(save)
        lay = QVBoxLayout(self)
        lay.addWidget(tabs, 1)
        lay.addLayout(row)

    # ------------------------------------------------------------------
    def _reset_keywords(self) -> None:
        defaults = Keywords()
        for key, edit in self.kw_edits.items():
            edit.setPlainText(_join(getattr(defaults, key)))

    def _collect(self) -> tuple[Keywords, dict[str, str]]:
        kw = Keywords(**{key: _split(edit.toPlainText()) for key, edit in self.kw_edits.items()},
                      skip=_split(self.skip_edit.toPlainText()))
        aliases = {}
        for line in self.alias_edit.toPlainText().splitlines():
            if "=" in line:
                k, v = line.split("=", 1)
                if k.strip() and v.strip():
                    aliases[k.strip().upper()] = v.strip().upper()
        return kw, aliases

    def _run_test(self) -> None:
        kw, aliases = self._collect()
        merged = dict(DEFAULT_ALIASES)
        merged.update(aliases)
        parser = SignalParser(kw, merged, self.require.isChecked())
        result = parser.parse(self.test_in.toPlainText())
        out = [result.describe(), ""]
        if result.signal:
            out += ["Command sent to the EA:", serialize(open_command(1, result.signal))]
        elif result.update and result.update.is_actionable():
            out += ["Command sent to the EA (for the linked signal):", serialize(update_command(1, result.update))]
        self.test_out.setPlainText("\n".join(out))

    def _save(self) -> None:
        kw, aliases = self._collect()
        self.config.keywords = kw
        self.config.symbol_aliases = aliases
        self.config.max_signal_age_sec = self.max_age.value()
        self.config.link_updates_to_last_signal = self.link_last.isChecked()
        self.config.last_signal_max_age_hours = self.last_age.value()
        self.config.require_sl_or_tp = self.require.isChecked()
        self.config.save()
        self.accept()
