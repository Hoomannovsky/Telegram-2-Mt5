import re
import time
from pathlib import Path

import pytest

from tg2mt5 import mt5_setup
from tg2mt5.bridge import TerminalBridge
from tg2mt5.commands import parse_kv, with_trade_settings
from tg2mt5.config import AppConfig, TerminalConfig, TradeSettings
from tg2mt5.models import IncomingMessage
from tg2mt5.router import Router
from tg2mt5.store import SignalStore
from tg2mt5.terminals import Mt5Terminal, bundled_ea

SIGNAL = "GOLD BUY ZONE 3649 - 3643\nSL : 3638\nTP1 : 3654\nTP2 : 3659"


def test_each_terminal_gets_its_own_settings(tmp_path):
    cfg = AppConfig(terminals=[
        TerminalConfig(str(tmp_path / "A"), channels=[-1], trade=TradeSettings(layers=1, lot=0.05, tps=[2, 1])),
        TerminalConfig(str(tmp_path / "B"), channels=[-1], trade=TradeSettings(lot_mode="RISK", risk_percent=0.5)),
        TerminalConfig(str(tmp_path / "C"), channels=[-1]),  # old config: EA inputs stay in charge
    ])
    r = Router(lambda: cfg, SignalStore(), TerminalBridge)
    r.handle(IncomingMessage(-1, 1, SIGNAL, time.time()))
    r.handle(IncomingMessage(-1, 2, "close 20%", time.time(), reply_to=1))
    a, b, c = ([parse_kv(p.read_text()) for p in sorted(TerminalBridge(tmp_path / x).inbox.glob("*.cmd"))]
               for x in "ABC")
    assert (a[0]["action"], a[0]["set_layers"], a[0]["set_lot"], a[0]["set_tps"]) == ("OPEN_APP", "1", "0.05", "12")
    assert (b[0]["set_lot_mode"], b[0]["set_risk"]) == ("RISK", "0.5")
    assert c[0]["action"] == "OPEN" and not any(k.startswith("set_") for k in c[0])
    assert a[1]["action"] == "UPDATE" and "set_lot" not in a[1]


def test_config_roundtrip_and_old_config(tmp_path):
    p = tmp_path / "c.json"
    AppConfig(terminals=[TerminalConfig("X", channels=[1], trade=TradeSettings(layers=2), auto_attached=True)]).save(p)
    t = AppConfig.load(p).terminals[0]
    assert t.trade == TradeSettings(layers=2) and t.auto_attached
    old = AppConfig.from_dict({"terminals": [{"data_dir": "X", "channels": [1]}]})
    assert old.terminals[0].trade is None


def test_summary():
    assert TradeSettings().summary() == "Up to 15 orders per signal, 0.15 lots in total"
    assert TradeSettings(layers=1, tps=[1]).summary().startswith("Up to 1 order per signal")


def test_ea_reads_every_setting_the_app_sends():
    ea = bundled_ea().read_text(encoding="utf-8")
    sent = with_trade_settings({"action": "OPEN"}, TradeSettings())
    for key in (k for k in sent if k.startswith("set_")):
        assert re.search(rf'Arg\w*\("{key}"', ea), key
    assert '"OPEN_APP"' in ea


# --- one-click setup, with MT5 replaced by a fake ---------------------------
class FakeMt5:
    """on_chart: the user attached the EA by hand, so MT5 restores it at every start."""

    def __init__(self, data: Path, on_chart=False, running=False, closes=True, algo="1"):
        self.data, self.on_chart, self.is_running, self.closes, self.algo = data, on_chart, running, closes, algo
        self.starts = []

    def supported(self): return True
    def running(self): return self.is_running

    def close(self):
        if self.closes:
            self.is_running = False
        return self.closes

    def start(self, symbol):
        assert not self.is_running
        self.is_running = True
        self.starts.append(symbol)
        if symbol or self.on_chart:
            heartbeat(self.data, mt5_setup.bundled_version(), algo=self.algo)


def heartbeat(data, version, age=0, algo="1"):
    root = data / "MQL5" / "Files" / "TG2MT5"
    root.mkdir(parents=True, exist_ok=True)
    f = root / "status.txt"
    f.write_text(f"version={version}\ntime={int(time.time() - age)}\ntrade_allowed={algo}\nlogin=7\nsymbol=EURUSD.m\n")
    import os
    os.utime(f, (time.time() - age + 0.01, time.time() - age + 0.01))


@pytest.fixture
def term(tmp_path, monkeypatch):
    monkeypatch.setattr(mt5_setup, "ea_state", lambda d: "installed")
    for name in ("START_TIMEOUT", "RELOAD_TIMEOUT"):
        monkeypatch.setattr(mt5_setup, name, 0)
    return Mt5Terminal(str(tmp_path), "C:/MT5", "MT5", server="Broker-Demo")


def test_setup_first_time_opens_chart_with_brokers_symbol(term, tmp_path):
    (tmp_path / "bases" / "Broker-Demo" / "history" / "EURUSDm").mkdir(parents=True)
    mt5 = FakeMt5(tmp_path, running=True)
    r = mt5_setup.set_up(term, process=mt5)
    assert r.ok and r.attached and mt5.starts == ["EURUSDm"]


def test_setup_keeps_ea_the_user_attached(term, tmp_path):
    heartbeat(tmp_path, "1.0.2")  # old version running
    mt5 = FakeMt5(tmp_path, on_chart=True, running=True)
    r = mt5_setup.set_up(term, process=mt5)
    assert r.ok and not r.attached and mt5.starts == [None]


def test_setup_attaches_when_plain_start_brings_no_ea(term, tmp_path):
    heartbeat(tmp_path, "1.1.0", age=9999)
    mt5 = FakeMt5(tmp_path)
    r = mt5_setup.set_up(term, process=mt5)
    assert r.attached and mt5.starts == [None, "EURUSD.m"]
    heartbeat(tmp_path, "1.1.0", age=9999)
    mt5 = FakeMt5(tmp_path)
    mt5_setup.set_up(term, auto_attached=True, process=mt5)
    assert mt5.starts == ["EURUSD.m"]


def test_setup_does_not_restart_when_running(term, tmp_path):
    heartbeat(tmp_path, mt5_setup.bundled_version())
    mt5 = FakeMt5(tmp_path, running=True)
    assert mt5_setup.set_up(term, process=mt5).ok and mt5.starts == []


def test_setup_reports_problems(term, tmp_path):
    stuck = FakeMt5(tmp_path, running=True, closes=False)
    r = mt5_setup.set_up(term, process=stuck)
    assert not r.ok and "did not close" in r.message and stuck.starts == []
    r = mt5_setup.set_up(term, process=FakeMt5(tmp_path, algo="0"))
    assert not r.ok and r.attached and "Algo Trading" in r.message


def test_startup_config():
    text = mt5_setup.startup_config("EURUSD")
    assert "Expert=TG2MT5\\TG2MT5_Copier\r\n" in text and "Symbol=EURUSD\r\n" in text
    assert "[StartUp]" not in mt5_setup.startup_config(None)
