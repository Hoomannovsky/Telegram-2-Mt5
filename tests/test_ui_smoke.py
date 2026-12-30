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


def _window_with_terminal(tmp_path, status: str | None):
    import time
    from tg2mt5.config import AppConfig, TerminalConfig
    from tg2mt5.store import SignalStore
    from tg2mt5.telegram_service import TelegramService
    from tg2mt5.ui.main_window import MainWindow
    data = tmp_path / "T"
    root = data / "MQL5" / "Files" / "TG2MT5"
    (root / "inbox").mkdir(parents=True)
    if status is not None:
        (root / "status.txt").write_text(f"time={int(time.time())}\ntrade_allowed=1\nlogin=464206497\n{status}")
    old = root / "inbox" / "00000000000000000001.cmd"
    old.write_text("action=OPEN\nsig=1\n")
    import os
    os.utime(old, (time.time() - 30, time.time() - 30))
    cfg = AppConfig(terminals=[TerminalConfig(data_dir=str(data), name="MetaTrader 5", channels=[-1])])
    return MainWindow(cfg, SignalStore(), TelegramService(tmp_path / "s"))


@pytest.mark.parametrize("status,expected", [
    (None, "EA is not running"),
    ("", "old EA version"),
    ("waiting=0\ndata_path=C:\\X\n", "cannot see the command files"),
    ("waiting=1\n", "sees 1 command(s)"),
])
def test_waiting_command_diagnostics(qapp, tmp_path, monkeypatch, status, expected):
    monkeypatch.setenv("TG2MT5_HOME", str(tmp_path))
    w = _window_with_terminal(tmp_path, status)
    w._poll_terminals()
    text = w.log_view.toPlainText()
    assert expected in text
    if status is not None:
        assert "MetaTrader 5 (464206497)" in text  # name shows the account
    w._poll_terminals()
    assert w.log_view.toPlainText().count(expected) == 1  # reported once


def test_trade_settings_panel(qapp, tmp_path, monkeypatch):
    monkeypatch.setenv("TG2MT5_HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    from tg2mt5.config import AppConfig, TerminalConfig, TradeSettings
    from tg2mt5.telegram_service import TelegramService
    from tg2mt5.ui import terminal_dialog
    dirs = [tmp_path / n for n in ("Old", "New")]
    for d in dirs:
        (d / "MQL5").mkdir(parents=True)
    old, new = map(str, dirs)
    cfg = AppConfig(terminals=[TerminalConfig(old, "Old", channels=[-1]),
                               TerminalConfig(new, "New", channels=[-1], trade=TradeSettings(), auto_attached=True)])
    d = terminal_dialog.TerminalDialog(cfg, TelegramService(tmp_path / "s"))
    rows = {t.data_dir: i for i, t in enumerate(d.terminals)}
    d.term_list.setCurrentRow(rows[old])
    assert not d.managed_box.isChecked() and not d.trade_fields.isEnabled()
    d.term_list.setCurrentRow(rows[new])
    d.layers.setValue(1)
    d.lot.setValue(0.02)
    assert d.trade_summary.text() == "Up to 3 orders per signal, 0.06 lots in total."

    warnings = []
    monkeypatch.setattr(terminal_dialog.QMessageBox, "warning", lambda *a: warnings.append(a[-1]))
    for box in d.tp_boxes:
        box.setChecked(False)
    d._save()
    assert "at least one take profit" in warnings[0] and cfg.terminal(new).trade.layers == 5
    d.tp_boxes[0].setChecked(True)
    d._save()
    assert cfg.terminal(old).trade is None  # existing terminals keep their MT5 inputs
    assert cfg.terminal(new).trade == TradeSettings(layers=1, lot=0.02, tps=[1]) and cfg.terminal(new).auto_attached


def test_setup_button_runs_in_background(qapp, tmp_path, monkeypatch):
    import asyncio
    from qasync import QEventLoop
    monkeypatch.setenv("TG2MT5_HOME", str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))
    from tg2mt5.config import AppConfig, TerminalConfig
    from tg2mt5.mt5_setup import SetupResult
    from tg2mt5.telegram_service import TelegramService
    from tg2mt5.ui import terminal_dialog
    (tmp_path / "T" / "MQL5").mkdir(parents=True)
    cfg = AppConfig(terminals=[TerminalConfig(str(tmp_path / "T"), "T", channels=[-1])])
    d = terminal_dialog.TerminalDialog(cfg, TelegramService(tmp_path / "s"))
    shown = []
    box = terminal_dialog.QMessageBox
    monkeypatch.setattr(box, "question", lambda *a: box.Yes)
    monkeypatch.setattr(box, "information", lambda *a: shown.append(a[-1]))
    monkeypatch.setattr(terminal_dialog, "set_up", lambda t, a: SetupResult(True, "running", True))
    loop = QEventLoop(qapp)
    asyncio.set_event_loop(loop)

    async def click():
        d.install_btn.click()
        await asyncio.sleep(0)
        assert d._busy and not d.split.isEnabled()
        while d._busy or not shown:
            await asyncio.sleep(0.01)

    with loop:
        loop.run_until_complete(asyncio.wait_for(click(), 5))
    assert shown == ["running"] and cfg.terminals[0].auto_attached and d.split.isEnabled()
