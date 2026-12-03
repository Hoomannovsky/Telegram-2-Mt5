import time

from tg2mt5.bridge import TerminalBridge
from tg2mt5.config import AppConfig, TerminalConfig
from tg2mt5.terminals import ea_paths, ea_state, find_terminals, install_ea, terminal_from_path


def make_terminal(appdata, hash_, install, login="12345", server="Demo-Server"):
    install.mkdir(parents=True, exist_ok=True)
    (install / "terminal64.exe").write_bytes(b"")
    d = appdata / "MetaQuotes" / "Terminal" / hash_
    (d / "MQL5" / "Experts").mkdir(parents=True)
    (d / "origin.txt").write_bytes(str(install).encode("utf-16"))
    (d / "config").mkdir()
    (d / "config" / "common.ini").write_bytes(f"[Common]\r\nLogin={login}\r\nServer={server}\r\n".encode("utf-16"))
    return d


def test_find_terminals_reads_origin_and_account(tmp_path):
    make_terminal(tmp_path, "AAA", tmp_path / "Program Files" / "MetaTrader 5")
    make_terminal(tmp_path, "BBB", tmp_path / "Program Files" / "Broker MT5", login="999")
    # data folder of an uninstalled terminal is skipped on Windows
    stale = make_terminal(tmp_path, "CCC", tmp_path / "gone")
    (tmp_path / "gone" / "terminal64.exe").unlink()
    (tmp_path / "MetaQuotes" / "Terminal" / "Common").mkdir()  # not a terminal
    ts = sorted(find_terminals(str(tmp_path), program_dirs=[]), key=lambda t: t.data_dir)
    ts = [t for t in ts if t.data_dir != str(stale)]  # (only filtered on Windows)
    assert [t.name for t in ts] == ["MetaTrader 5", "Broker MT5"]
    assert ts[0].login == "12345" and ts[0].server == "Demo-Server"
    assert terminal_from_path(ts[1].data_dir).login == "999"


def test_install_ea_copies_source(tmp_path):
    d = make_terminal(tmp_path, "AAA", tmp_path / "nowhere")
    t = terminal_from_path(str(d))
    assert ea_state(t.data_dir) == "not installed"
    ok, message = install_ea(t)
    assert ok and ea_paths(t.data_dir)[0].exists()
    assert ea_state(t.data_dir) == "not compiled"


def test_bridge_send_ack_status(tmp_path):
    b = TerminalBridge(tmp_path)
    b.send({"action": "OPEN", "sig": 1})
    b.send({"action": "UPDATE", "sig": 1})
    files = sorted(b.inbox.glob("*.cmd"))
    assert len(files) == 2 and files[0].name < files[1].name
    assert b"action=OPEN\r\n" in files[0].read_bytes()
    assert not list(b.inbox.glob("*.tmp"))

    (b.outbox / "1.ack").write_bytes(b"cmd=1\r\nok=1\r\nsig=1\r\nlog=Placed 15/15 orders\r\nlog=done\r\n")
    acks = b.poll_acks()
    assert acks[0].ok and acks[0].lines == ["Placed 15/15 orders", "done"]
    assert b.poll_acks() == []

    assert not b.status().online
    (b.root / "status.txt").write_text(f"time={int(time.time())}\r\ntrade_allowed=1\r\nlogin=5\r\n")
    st = b.status()
    assert st.online and st.trade_allowed and st.summary() == "EA online"


def test_config_roundtrip(tmp_path):
    cfg = AppConfig(api_id=1, api_hash="x" * 32, symbol_aliases={"yellow": "xauusd"},
                    terminals=[TerminalConfig(data_dir="C:/x", name="A", channels=[-100])])
    cfg.keywords.skip = ["RISKY"]
    path = tmp_path / "c.json"
    cfg.save(path)
    back = AppConfig.load(path)
    assert back.api_id == 1 and back.keywords.skip == ["RISKY"] and back.terminals[0].channels == [-100]
    assert back.aliases()["YELLOW"] == "XAUUSD" and back.terminals_for_chat(-100)[0].name == "A"


def test_signal_ids_survive_database_reset(tmp_path):
    from tg2mt5.models import TradeSignal
    from tg2mt5.store import SignalStore
    s1 = SignalStore(tmp_path / "a.db")
    first = s1.add(1, 1, TradeSignal("XAUUSD", "BUY", sl=1.0)).sig
    second = s1.add(1, 2, TradeSignal("XAUUSD", "BUY", sl=1.0)).sig
    assert second == first + 1 and first > 1000
    s2 = SignalStore(tmp_path / "b.db")  # fresh database later
    assert s2.add(1, 1, TradeSignal("XAUUSD", "BUY", sl=1.0)).sig >= first
