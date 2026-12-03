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
    assert win.table.item(0, 2).text() == "EA not running in this terminal"

    s = SettingsDialog(cfg, win)
    s.test_in.setPlainText("GOLD BUY ZONE 3649 - 3643\nSL 3638\nTP1 3654")
    s._run_test()
    assert "NEW SIGNAL" in s.test_out.toPlainText() and "entry_lo=3643" in s.test_out.toPlainText()
    s._save()

    LoginDialog(cfg, tg, win)
    d = TerminalDialog(cfg, tg, win)
    assert d.chat_list.count() == 1


def test_login_needs_only_phone_with_builtin_key(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("TG2MT5_HOME", str(tmp_path))
    monkeypatch.setenv("TG2MT5_API_ID", "12345")
    monkeypatch.setenv("TG2MT5_API_HASH", "a" * 32)
    from tg2mt5.config import AppConfig, builtin_api
    from tg2mt5.telegram_service import TelegramService
    from tg2mt5.ui.login_dialog import LoginDialog
    assert builtin_api() == (12345, "a" * 32)
    cfg = AppConfig()
    assert cfg.api_credentials() == (12345, "a" * 32)
    d = LoginDialog(cfg, TelegramService(tmp_path / "s"))
    assert not d.api_visible and d.phone.isVisibleTo(d) and not d.api_id.isVisibleTo(d)
    d._set_api_visible(True)
    assert d.api_id.isVisibleTo(d)


def test_login_asks_api_without_builtin_key(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("TG2MT5_HOME", str(tmp_path))
    monkeypatch.delenv("TG2MT5_API_ID", raising=False)
    from tg2mt5.config import AppConfig, builtin_api
    from tg2mt5.telegram_service import TelegramService
    from tg2mt5.ui.login_dialog import LoginDialog
    if builtin_api():
        pytest.skip("build has an embedded key")
    d = LoginDialog(AppConfig(), TelegramService(tmp_path / "s"))
    assert d.api_visible and not d.advanced.isVisibleTo(d)


def test_terminal_list_shows_running_ea(qapp, tmp_path, monkeypatch):
    import time
    monkeypatch.setenv("TG2MT5_HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    from tg2mt5.config import AppConfig, TerminalConfig
    from tg2mt5.telegram_service import TelegramService
    from tg2mt5.ui.terminal_dialog import TerminalDialog
    data = tmp_path / "Vantage"
    (data / "MQL5" / "Files" / "TG2MT5").mkdir(parents=True)
    (data / "MQL5" / "Files" / "TG2MT5" / "status.txt").write_text(f"time={int(time.time())}\ntrade_allowed=1\nlogin=7\n")
    cfg = AppConfig(terminals=[TerminalConfig(data_dir=str(data), name="Vantage", channels=[-1])])
    d = TerminalDialog(cfg, TelegramService(tmp_path / "s"))
    assert "EA running" in d.term_list.item(0).text()
    d.term_list.setCurrentRow(0)
    assert d.ea_status.text() == "EA running on account 7"
