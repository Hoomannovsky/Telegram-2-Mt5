"""Plain data structures shared by the parser, router and bridge."""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Optional, Union

HOLD = "HOLD"  # a TP level with no price ("TP4: Hold" / "open")
MAX_TP = 5     # the EA supports TP1..TP5

TpValue = Union[float, str]  # a price, or HOLD


def fmt_price(value: float) -> str:
    return format(value, ".10g")


@dataclass
class TradeSignal:
    symbol: str
    side: str  # "BUY" or "SELL"
    entry_lo: Optional[float] = None
    entry_hi: Optional[float] = None
    sl: Optional[float] = None
    tps: list[TpValue] = field(default_factory=list)  # index 0 = TP1
    order_type: Optional[str] = None  # MARKET / LIMIT / STOP, if the message says so

    def numeric_tps(self) -> list[float]:
        return [tp for tp in self.tps if tp != HOLD]

    def describe(self) -> str:
        parts = [f"{self.side} {self.symbol}"]
        if self.order_type:
            parts.append(self.order_type)
        if self.entry_lo is not None:
            if self.entry_hi is not None and self.entry_hi != self.entry_lo:
                parts.append(f"zone {fmt_price(self.entry_lo)}-{fmt_price(self.entry_hi)}")
            else:
                parts.append(f"@ {fmt_price(self.entry_lo)}")
        else:
            parts.append("@ market")
        parts.append(f"SL {fmt_price(self.sl)}" if self.sl is not None else "no SL")
        for i, tp in enumerate(self.tps, start=1):
            parts.append(f"TP{i} {tp if tp == HOLD else fmt_price(tp)}")
        if not self.tps:
            parts.append("no TP")
        return ", ".join(parts)

    def to_dict(self) -> dict:
        return {
            "symbol": self.symbol, "side": self.side, "entry_lo": self.entry_lo,
            "entry_hi": self.entry_hi, "sl": self.sl, "tps": list(self.tps),
            "order_type": self.order_type,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "TradeSignal":
        return cls(
            symbol=d["symbol"], side=d["side"], entry_lo=d.get("entry_lo"),
            entry_hi=d.get("entry_hi"), sl=d.get("sl"), tps=list(d.get("tps") or []),
            order_type=d.get("order_type"),
        )


@dataclass
class SignalUpdate:
    """A follow-up message about an existing signal."""

    close_all: bool = False
    sl_hit: bool = False
    cancel_pending: bool = False
    close_pct: Optional[float] = None
    breakeven: bool = False
    new_sl: Optional[float] = None
    new_tps: dict[int, float] = field(default_factory=dict)  # {1: 3660.0}
    layer: bool = False
    tp_hit: Optional[int] = None  # informational ("TP1 HIT")

    def is_actionable(self) -> bool:
        return bool(
            self.close_all or self.sl_hit or self.cancel_pending or self.close_pct
            or self.breakeven or self.new_sl is not None or self.new_tps or self.layer
        )

    def describe(self) -> str:
        parts = []
        if self.tp_hit:
            parts.append(f"TP{self.tp_hit} hit")
        if self.sl_hit:
            parts.append("SL hit -> close remaining")
        if self.close_all:
            parts.append("close all")
        if self.cancel_pending:
            parts.append("cancel pending orders")
        if self.close_pct:
            parts.append(f"close {fmt_price(self.close_pct)}%")
        if self.breakeven:
            parts.append("move SL to breakeven")
        if self.new_sl is not None:
            parts.append(f"new SL {fmt_price(self.new_sl)}")
        for idx, price in sorted(self.new_tps.items()):
            parts.append(f"new TP{idx} {fmt_price(price)}")
        if self.layer:
            parts.append("add layer")
        return ", ".join(parts) or "no action"


@dataclass
class ParseResult:
    kind: str  # "signal" | "update" | "skip" | "none"
    signal: Optional[TradeSignal] = None
    update: Optional[SignalUpdate] = None
    reason: str = ""

    def describe(self) -> str:
        if self.kind == "signal" and self.signal:
            return f"NEW SIGNAL: {self.signal.describe()}"
        if self.kind == "update" and self.update:
            return f"UPDATE: {self.update.describe()}"
        if self.kind == "skip":
            return f"SKIPPED: {self.reason}"
        return f"IGNORED: {self.reason}"


@dataclass
class IncomingMessage:
    chat_id: int
    msg_id: int
    text: str
    date: float  # unix time of the message (or of the edit)
    reply_to: Optional[int] = None
    edited: bool = False
    chat_title: str = ""
