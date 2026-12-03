"""Command format shared with the EA.

Each command is a small text file of ``key=value`` lines (ASCII, CRLF). MQL5
has no JSON parser, and key=value is trivial to read with FileReadString.

OPEN keys:   sig, symbol, side, entry_lo, entry_hi, sl, tp1..tp5 (price or HOLD), order_type
UPDATE keys: sig, close_all, sl_hit, cancel_pending, close_pct, breakeven, new_sl, new_tp1..5, layer, tp_hit
Common:      v, cmd (sortable id), ts (unix seconds), action, channel
"""
from __future__ import annotations

from typing import Optional

from .models import HOLD, MAX_TP, SignalUpdate, TradeSignal, fmt_price

PROTOCOL_VERSION = 1


def ascii_text(s: str, limit: int = 60) -> str:
    cleaned = s.encode("ascii", "ignore").decode().replace("\r", " ").replace("\n", " ")
    return cleaned.strip()[:limit]


def open_command(sig: int, s: TradeSignal, channel: str = "") -> dict:
    cmd: dict = {"action": "OPEN", "sig": sig, "symbol": s.symbol, "side": s.side}
    if s.entry_lo is not None:
        cmd["entry_lo"] = fmt_price(s.entry_lo)
        cmd["entry_hi"] = fmt_price(s.entry_hi if s.entry_hi is not None else s.entry_lo)
    if s.sl is not None:
        cmd["sl"] = fmt_price(s.sl)
    for i, tp in enumerate(s.tps[:MAX_TP], start=1):
        cmd[f"tp{i}"] = HOLD if tp == HOLD else fmt_price(tp)
    if s.order_type:
        cmd["order_type"] = s.order_type
    if channel:
        cmd["channel"] = ascii_text(channel)
    return cmd


def update_command(sig: int, u: SignalUpdate, channel: str = "") -> dict:
    cmd: dict = {"action": "UPDATE", "sig": sig}
    if u.sl_hit:
        cmd["sl_hit"] = 1
    if u.close_all:
        cmd["close_all"] = 1
    if u.cancel_pending:
        cmd["cancel_pending"] = 1
    if u.close_pct:
        cmd["close_pct"] = fmt_price(u.close_pct)
    if u.breakeven:
        cmd["breakeven"] = 1
    if u.new_sl is not None:
        cmd["new_sl"] = fmt_price(u.new_sl)
    for idx, price in sorted(u.new_tps.items()):
        cmd[f"new_tp{idx}"] = fmt_price(price)
    if u.layer:
        cmd["layer"] = 1
    if u.tp_hit:
        cmd["tp_hit"] = u.tp_hit
    if channel:
        cmd["channel"] = ascii_text(channel)
    return cmd


def diff_levels(old: TradeSignal, new: TradeSignal) -> Optional[SignalUpdate]:
    """An edited signal message -> SL/TP modifications (None if nothing changed)."""
    u = SignalUpdate()
    if new.sl is not None and new.sl != old.sl:
        u.new_sl = new.sl
    for i, tp in enumerate(new.tps[:MAX_TP], start=1):
        old_tp = old.tps[i - 1] if i - 1 < len(old.tps) else None
        if tp != HOLD and tp != old_tp:
            u.new_tps[i] = tp
    return u if u.is_actionable() else None


def serialize(cmd: dict) -> str:
    return "".join(f"{k}={v}\r\n" for k, v in cmd.items())


def parse_kv(text: str) -> dict[str, str]:
    """Parse key=value lines; repeated keys (e.g. 'log') are joined with newlines."""
    out: dict[str, str] = {}
    for line in text.splitlines():
        if "=" not in line:
            continue
        k, v = line.split("=", 1)
        k = k.strip()
        out[k] = f"{out[k]}\n{v.strip()}" if k in out else v.strip()
    return out
