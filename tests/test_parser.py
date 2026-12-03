import pytest

from tg2mt5.models import HOLD
from tg2mt5.signal_parser import SignalParser

P = SignalParser()

GOLD_SETUP = """4. GOLD BUY SETUP

Gold Buy Zone 3649 - 3643

SL : 3638

TP1 : 3654
TP2 : 3659
TP3 : 3664
TP4 : Hold

🥷 Use our strategy with at least 5 layers of entry or more

🔑 Use suitable lot sizes based on your capital. Money management is key to long term success"""


def test_channel_signal_with_zone_and_hold_tp():
    r = P.parse(GOLD_SETUP)
    assert r.kind == "signal"
    s = r.signal
    assert (s.symbol, s.side) == ("XAUUSD", "BUY")
    assert (s.entry_lo, s.entry_hi) == (3643, 3649)  # the "4." numbering is not an entry
    assert s.sl == 3638
    assert s.tps == [3654, 3659, 3664, HOLD]


def test_tp_hit_with_partial_close_and_breakeven():
    r = P.parse("TP1 HIT ✅ +49PIPS\n\n🥷 Consider closing 20% of your Entry Layers + Move stop to BreakEven")
    assert r.kind == "update"
    u = r.update
    assert u.tp_hit == 1 and u.close_pct == 20 and u.breakeven
    assert not u.close_all and u.new_sl is None and not u.new_tps


def test_running_trade_partial_and_breakeven():
    u = P.parse("Trade active and running +65PIPS✅\n\n🥷 Trade is shakey consider closing 20% and moving SL to BreakEven").update
    assert u.close_pct == 20 and u.breakeven and not u.close_all and u.new_sl is None


def test_hit_sl():
    u = P.parse("Hit SL").update
    assert u.sl_hit and u.is_actionable()


@pytest.mark.parametrize("text,expected", [
    ("XAUUSD SELL NOW 3660\nSL 3668\nTP 3655\nTP 3650", ("SELL", "XAUUSD", 3660, 3660, 3668, [3655, 3650], "MARKET")),
    ("EUR/USD buy limit 1.0850 sl 1.0820 tp 1.0900", ("BUY", "EURUSD", 1.085, 1.085, 1.082, [1.09], "LIMIT")),
    ("𝐆𝐎𝐋𝐃 𝐒𝐄𝐋𝐋 3650/3655 SL 3660 TP 3640", ("SELL", "XAUUSD", 3650, 3655, 3660, [3640], None)),
    ("GBPJPY SELL @ 191.50\nStop loss: 192.20\nTake profit 1: 190.80\nTake profit 2: 190.00",
     ("SELL", "GBPJPY", 191.5, 191.5, 192.2, [190.8, 190.0], None)),
    ("Buy gold 2,350 - 2,345 sl 2,340 tp 2,360", ("BUY", "XAUUSD", 2345, 2350, 2340, [2360], None)),
])
def test_signal_formats(text, expected):
    s = P.parse(text).signal
    assert s is not None, P.parse(text).reason
    assert (s.side, s.symbol, s.entry_lo, s.entry_hi, s.sl, s.tps, s.order_type) == expected


def test_signal_without_entry_is_market():
    s = P.parse("GOLD BUY\nSL 3600\nTP 3700").signal
    assert s.entry_lo is None and s.sl == 3600 and s.tps == [3700]


def test_no_levels_is_not_a_signal():
    assert P.parse("Gold buy now").kind == "none"
    assert SignalParser(require_sl_or_tp=False).parse("Gold buy now").kind == "signal"


def test_wrong_side_sl_is_rejected():
    r = P.parse("GOLD BUY 3650 SL 3660 TP 3670")
    assert r.kind == "none" and "SL" in r.reason


def test_wrong_side_tps_are_dropped():
    s = P.parse("GOLD BUY 3650 SL 3640 TP1 3660 TP2 3630").signal
    assert s.tps == [3660]


@pytest.mark.parametrize("text,check", [
    ("Move SL to 3645", lambda u: u.new_sl == 3645),
    ("change TP2 to 3670", lambda u: u.new_tps == {2: 3670}),
    ("Close all gold trades now", lambda u: u.close_all),
    ("close now", lambda u: u.close_all),
    ("Close half", lambda u: u.close_pct == 50),
    ("secure 30% profits", lambda u: u.close_pct == 30),
    ("Take 50% profit and set SL to BE", lambda u: u.close_pct == 50 and u.breakeven),
    ("Cancel the pending orders", lambda u: u.cancel_pending and not u.close_all),
    ("Add another layer", lambda u: u.layer),
    ("TP2 reached ✅✅", lambda u: u.tp_hit == 2 and not u.is_actionable()),
])
def test_updates(text, check):
    r = P.parse(text)
    assert r.kind == "update", r.describe()
    assert check(r.update), r.describe()


def test_skip_keywords():
    from tg2mt5.config import Keywords
    p = SignalParser(Keywords(skip=["RISKY"]))
    assert p.parse("RISKY gold buy 3650 sl 3640 tp 3660").kind == "skip"


def test_custom_alias():
    from tg2mt5.config import DEFAULT_ALIASES
    p = SignalParser(aliases={**DEFAULT_ALIASES, "YELLOW METAL": "XAUUSD"})
    assert p.parse("Yellow metal sell 3650 sl 3660 tp 3640").signal.symbol == "XAUUSD"


def test_plain_chatter_is_ignored():
    for text in ["Good morning traders!", "Market is volatile today, be careful", "Will be a great week", ""]:
        assert P.parse(text).kind == "none", text
