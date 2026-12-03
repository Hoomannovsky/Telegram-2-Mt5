"""Builds every window offscreen to catch wiring errors (no Telegram connection made)."""
import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6.QtWidgets")


@pytest.fixture(scope="module")
def qapp():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_windows_build(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("TG2MT5_HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path))
    from tg2mt5.config import AppConfig, TerminalConfig
    from tg2mt5.store import SignalStore
    from tg2mt5.telegram_service import TelegramService
    from tg2mt5.ui.login_dialog import LoginDialog
    from tg2mt5.ui.main_window import MainWindow
    from tg2mt5.ui.settings_dialog import SettingsDialog
    from tg2mt5.ui.style import STYLESHEET
    from tg2mt5.ui.terminal_dialog import TerminalDialog

    qapp.setStyleSheet(STYLESHEET)
    cfg = AppConfig(terminals=[TerminalConfig(data_dir=str(tmp_path / "T"), name="MT5 A", channels=[-1])],
                    channel_titles={"-1": "Gold VIP"})
    tg = TelegramService(tmp_path / "s")
    win = MainWindow(cfg, SignalStore(), tg)
    win._poll_terminals()
    assert win.table.item(0, 2).text() == "EA offline"

    s = SettingsDialog(cfg, win)
    s.test_in.setPlainText("GOLD BUY ZONE 3649 - 3643\nSL 3638\nTP1 3654")
    s._run_test()
    assert "NEW SIGNAL" in s.test_out.toPlainText() and "entry_lo=3643" in s.test_out.toPlainText()
    s._save()

    LoginDialog(cfg, tg, win)
    d = TerminalDialog(cfg, tg, win)
    assert d.chat_list.count() == 1
