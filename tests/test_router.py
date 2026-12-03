from tg2mt5.bridge import TerminalBridge
from tg2mt5.commands import parse_kv
from tg2mt5.config import AppConfig, TerminalConfig
from tg2mt5.models import IncomingMessage
from tg2mt5.router import Router
from tg2mt5.store import SignalStore

NOW = 1_800_000_000.0
CHAT_A, CHAT_B = -1001, -1002
SIGNAL = "GOLD BUY ZONE 3649 - 3643\nSL : 3638\nTP1 : 3654\nTP2 : 3659\nTP3 : 3664\nTP4 : Hold"


def setup(tmp_path):
    cfg = AppConfig(terminals=[
        TerminalConfig(data_dir=str(tmp_path / "A"), name="MT5 A", channels=[CHAT_A]),
        TerminalConfig(data_dir=str(tmp_path / "B"), name="MT5 B", channels=[CHAT_B]),
    ])
    bridges = {}
    router = Router(lambda: cfg, SignalStore(), lambda d: bridges.setdefault(d, TerminalBridge(d)), clock=lambda: NOW)
    return cfg, router


def commands(tmp_path, term):
    inbox = tmp_path / term / "MQL5" / "Files" / "TG2MT5" / "inbox"
    return [parse_kv(p.read_text()) for p in sorted(inbox.glob("*.cmd"))] if inbox.exists() else []


def msg(chat, mid, text, reply=None, edited=False, age=5):
    return IncomingMessage(chat, mid, text, NOW - age, reply, edited)


def test_signal_goes_only_to_mapped_terminal(tmp_path):
    _, r = setup(tmp_path)
    r.handle(msg(CHAT_A, 10, SIGNAL))
    a = commands(tmp_path, "A")
    assert len(a) == 1 and commands(tmp_path, "B") == []
    c = a[0]
    assert c["action"] == "OPEN" and c["symbol"] == "XAUUSD" and c["side"] == "BUY"
    assert (c["entry_lo"], c["entry_hi"], c["sl"]) == ("3643", "3649", "3638")
    assert (c["tp1"], c["tp4"]) == ("3654", "HOLD")
    assert int(c["sig"]) >= 1 and c["v"] == "1"


def test_unwatched_chat_is_ignored(tmp_path):
    _, r = setup(tmp_path)
    assert r.handle(msg(-999, 1, SIGNAL)) == []


def test_reply_update_links_to_signal(tmp_path):
    _, r = setup(tmp_path)
    r.handle(msg(CHAT_A, 10, SIGNAL))
    r.handle(msg(CHAT_A, 11, "TP1 HIT ✅ +49PIPS\nConsider closing 20% of your Entry Layers + Move stop to BreakEven", reply=10))
    upd = commands(tmp_path, "A")[1]
    assert upd["action"] == "UPDATE" and upd["sig"] == commands(tmp_path, "A")[0]["sig"]
    assert upd["close_pct"] == "20" and upd["breakeven"] == "1" and upd["tp_hit"] == "1"


def test_non_reply_update_uses_latest_signal(tmp_path):
    _, r = setup(tmp_path)
    r.handle(msg(CHAT_A, 10, SIGNAL))
    r.handle(msg(CHAT_A, 20, SIGNAL.replace("3649", "3650")))
    r.handle(msg(CHAT_A, 21, "Hit SL"))
    cmds = commands(tmp_path, "A")
    assert cmds[2]["sl_hit"] == "1" and cmds[2]["sig"] == cmds[1]["sig"]


def test_update_without_signal_is_not_sent(tmp_path):
    _, r = setup(tmp_path)
    logs = r.handle(msg(CHAT_A, 5, "Hit SL"))
    assert commands(tmp_path, "A") == [] and "no open signal" in logs[-1].text


def test_old_messages_are_ignored(tmp_path):
    _, r = setup(tmp_path)
    r.handle(msg(CHAT_A, 10, SIGNAL, age=3600))
    assert commands(tmp_path, "A") == []


def test_duplicate_message_is_processed_once(tmp_path):
    _, r = setup(tmp_path)
    r.handle(msg(CHAT_A, 10, SIGNAL))
    r.handle(msg(CHAT_A, 10, SIGNAL))
    assert len(commands(tmp_path, "A")) == 1


def test_edited_signal_sends_modify(tmp_path):
    _, r = setup(tmp_path)
    r.handle(msg(CHAT_A, 10, SIGNAL))
    r.handle(msg(CHAT_A, 10, SIGNAL.replace("SL : 3638", "SL : 3635"), edited=True))
    cmds = commands(tmp_path, "A")
    assert len(cmds) == 2 and cmds[1]["new_sl"] == "3635" and "new_tp1" not in cmds[1]


def test_edit_appending_tp_hit_text(tmp_path):
    _, r = setup(tmp_path)
    r.handle(msg(CHAT_A, 10, SIGNAL))
    r.handle(msg(CHAT_A, 10, SIGNAL + "\n\nTP1 HIT ✅ close 20% and move SL to breakeven", edited=True))
    cmds = commands(tmp_path, "A")
    assert len(cmds) == 2 and cmds[1]["close_pct"] == "20" and cmds[1]["breakeven"] == "1"


def test_unchanged_edit_does_nothing(tmp_path):
    _, r = setup(tmp_path)
    r.handle(msg(CHAT_A, 10, SIGNAL))
    r.handle(msg(CHAT_A, 10, SIGNAL, edited=True))
    assert len(commands(tmp_path, "A")) == 1


def test_implausible_new_sl_dropped(tmp_path):
    _, r = setup(tmp_path)
    r.handle(msg(CHAT_A, 10, SIGNAL))
    r.handle(msg(CHAT_A, 11, "Move SL to 5", reply=10))
    assert len(commands(tmp_path, "A")) == 1


def test_one_channel_to_two_terminals(tmp_path):
    cfg, r = setup(tmp_path)
    cfg.terminals[1].channels.append(CHAT_A)
    r.handle(msg(CHAT_A, 10, SIGNAL))
    assert len(commands(tmp_path, "A")) == 1 and len(commands(tmp_path, "B")) == 1
