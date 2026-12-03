"""Turns Telegram message text into a new signal or an update command.

The parser is keyword driven (Settings -> Signal commands) so it can be tuned
per channel without code changes. It is deliberately conservative: a message
only becomes a NEW signal when it has a symbol, a direction and an SL or TP.
"""
from __future__ import annotations

import re
import unicodedata
from typing import Iterable, Optional

from .config import DEFAULT_ALIASES, Keywords
from .models import HOLD, MAX_TP, ParseResult, SignalUpdate, TradeSignal

NUM = r"\d+(?:\.\d+)?"
NUM_END = r"(?!\.?\d)(?![A-Z])"  # don't stop in the middle of a number / word
_B = r"(?<![A-Z0-9])"  # keyword boundary (works for keywords with spaces, '-' or '/')
_E = r"(?![A-Z0-9])"
_SEP = r"\s*(?:[:=@\-.)]\s*)*"

CURRENCIES = "EUR|GBP|USD|JPY|AUD|NZD|CAD|CHF|SGD|HKD|NOK|SEK|ZAR|MXN|TRY|PLN"
FOREX_RE = re.compile(rf"(?<![A-Z])({CURRENCIES})({CURRENCIES})(?![A-Z])")

SL_RE = re.compile(
    _B + r"(?:SL|S/L|S\.L\.?|STOP\s*-?\s*LOSS|STOPLOSS)" + _SEP
    + r"(?:(?:AT|TO)\s+)?(" + NUM + ")" + NUM_END
)
TP_RE = re.compile(
    _B + r"(?:TP|T/P|TAKE\s*-?\s*PROFIT)\s*(\d{1,2}(?![\d.]))?" + _SEP
    + r"(?:(?:AT|TO)\s+)?(?<=[\s:=@\-.)])(" + NUM + r"|OPEN|HOLD|RUNNER|RUNNING)" + NUM_END
)
TP_HIT_RE = re.compile(
    _B + r"TP\s*(\d)\s*(?:IS\s+|HAS\s+BEEN\s+)?(?:HIT|DONE|REACHED|SMASHED|ACHIEVED|SECURED|BOOKED)" + _E
    + r"|" + _B + r"(?:HIT|REACHED)\s+TP\s*(\d)" + _E
)
ORDER_TYPE_RE = re.compile(_B + r"(?:BUY|SELL)\s+(LIMIT|STOP)" + _E)
MARKET_RE = re.compile(_B + r"(?:NOW|MARKET|CMP|MARKET\s+EXECUTION)" + _E)
ENTRY_WORDS = ["ENTRY", "ENTRIES", "ENTER", "ZONE", "PRICE", "AT", "NOW", "LIMIT", "STOP", "MARKET"]
NUMBER_RE = re.compile(r"(?<![\d.])(" + NUM + r")(?!\.?\d)")

_DASHES = dict.fromkeys(map(ord, "‐‑‒–—―−"), "-")


def normalize(text: str) -> str:
    """NFKC (turns fancy bold unicode letters into ASCII), upper-case, unify dashes/numbers."""
    t = unicodedata.normalize("NFKC", text or "").translate(_DASHES).upper()
    t = re.sub(r"(?<=\d),(?=\d{3}(?!\d))", "", t)        # 3,649 -> 3649
    t = re.sub(r"(?<=\d),(?=\d{1,2}(?!\d))", ".", t)      # 3649,5 -> 3649.5
    t = re.sub(r"(?<![A-Z])([A-Z]{3})\s*/\s*([A-Z]{3})(?![A-Z])", r"\1\2", t)  # EUR/USD
    return t


def keyword_regex(words: Iterable[str]) -> Optional[re.Pattern]:
    cleaned = {w.strip().upper() for w in words if w and w.strip()}
    if not cleaned:
        return None
    parts = sorted((re.escape(w).replace(r"\ ", r"\s+") for w in cleaned), key=len, reverse=True)
    return re.compile(_B + "(?:" + "|".join(parts) + ")" + _E)


def _alt(words: Iterable[str]) -> str:
    cleaned = {w.strip().upper() for w in words if w and w.strip()}
    return "|".join(sorted((re.escape(w).replace(r"\ ", r"\s+") for w in cleaned), key=len, reverse=True))


class SignalParser:
    def __init__(self, keywords: Optional[Keywords] = None, aliases: Optional[dict[str, str]] = None,
                 require_sl_or_tp: bool = True):
        self.kw = keywords or Keywords()
        self.aliases = {k.upper(): v.upper() for k, v in (aliases or DEFAULT_ALIASES).items()}
        self.require_sl_or_tp = require_sl_or_tp

        self.buy_re = keyword_regex(self.kw.buy)
        self.sell_re = keyword_regex(self.kw.sell)
        self.close_re = keyword_regex(self.kw.close)
        self.be_re = keyword_regex(self.kw.breakeven)
        self.sl_hit_re = keyword_regex(self.kw.sl_hit)
        self.cancel_re = keyword_regex(self.kw.cancel)
        self.modify_re = keyword_regex(self.kw.modify)
        self.layer_re = keyword_regex(self.kw.layer)
        self.skip_re = keyword_regex(self.kw.skip)
        self.alias_re = keyword_regex(self.aliases.keys())
        self.entry_re = re.compile(
            r"@|" + _B + "(?:" + _alt(ENTRY_WORDS + self.kw.buy + self.kw.sell) + ")" + _E
        )
        pk = _alt(self.kw.partial_close)
        if pk:
            self.partial_re = re.compile(_B + "(?:" + pk + ")" + _E + r"[^%\n]{0,40}?(?<![\d.])(" + NUM + r")\s*%")
            self.partial_rev_re = re.compile(r"(?<![\d.])(" + NUM + r")\s*%[^%\n]{0,25}?" + _B + "(?:" + pk + ")" + _E)
            self.half_re = re.compile(_B + "(?:" + pk + ")" + _E + r"[^\n]{0,20}?" + _B + "HALF" + _E)
        else:
            self.partial_re = self.partial_rev_re = self.half_re = None

    # ------------------------------------------------------------------
    def parse(self, text: str) -> ParseResult:
        t = normalize(text)
        if not t.strip():
            return ParseResult("none", reason="empty message")
        if self.skip_re and (m := self.skip_re.search(t)):
            return ParseResult("skip", reason=f"skip keyword '{m.group(0)}'")

        signal, why = self._parse_signal(t)
        if signal:
            return ParseResult("signal", signal=signal)
        if why.startswith("!"):  # looked like a signal but the levels are inconsistent
            return ParseResult("none", reason=why[1:])

        update = self._parse_update(t)
        if update.is_actionable() or update.tp_hit:
            return ParseResult("update", update=update)
        return ParseResult("none", reason=why or "no signal or command found")

    # ------------------------------------------------------------------
    def find_side(self, t: str) -> Optional[str]:
        hits = []
        if self.buy_re and (m := self.buy_re.search(t)):
            hits.append((m.start(), "BUY"))
        if self.sell_re and (m := self.sell_re.search(t)):
            hits.append((m.start(), "SELL"))
        return min(hits)[1] if hits else None

    def find_symbol(self, t: str) -> Optional[str]:
        hits = []
        if self.alias_re:
            for m in self.alias_re.finditer(t):
                hits.append((m.start(), self.aliases[re.sub(r"\s+", " ", m.group(0))]))
                break
        for m in FOREX_RE.finditer(t):
            if m.group(1) != m.group(2):
                hits.append((m.start(), m.group(1) + m.group(2)))
                break
        return min(hits)[1] if hits else None

    @staticmethod
    def _find_tps(t: str) -> tuple[list, list[tuple[int, int]]]:
        found: dict[int, object] = {}
        spans = []
        for m in TP_RE.finditer(t):
            spans.append(m.span())
            raw = m.group(2)
            value = HOLD if raw in ("OPEN", "HOLD", "RUNNER", "RUNNING") else float(raw)
            idx = int(m.group(1)) if m.group(1) else (max(found) + 1 if found else 1)
            if 1 <= idx <= 10 and idx not in found:
                found[idx] = value
        return [found[i] for i in sorted(found)], spans

    def _parse_signal(self, t: str) -> tuple[Optional[TradeSignal], str]:
        side = self.find_side(t)
        symbol = self.find_symbol(t)
        if not side:
            return None, "no BUY/SELL keyword"
        if not symbol:
            return None, "no known symbol (add it in Settings -> Symbols)"

        sl_match = SL_RE.search(t)
        sl = float(sl_match.group(1)) if sl_match else None
        tps, tp_spans = self._find_tps(t)
        numeric = [tp for tp in tps if tp != HOLD]
        if self.require_sl_or_tp and sl is None and not numeric:
            return None, f"{side} {symbol} without SL/TP (not treated as a signal)"

        ref = sl if sl is not None else (numeric[0] if numeric else None)

        def plausible(x: float) -> bool:
            return ref is None or abs(x - ref) <= 0.15 * abs(ref)

        # Entry: numbers after the first entry keyword, on lines with SL/TP text removed.
        blanked = list(t)
        for a, b in tp_spans + ([sl_match.span()] if sl_match else []):
            blanked[a:b] = " " * (b - a)
        entry_lo = entry_hi = None
        for line in "".join(blanked).splitlines():
            m = self.entry_re.search(line)
            if not m:
                continue
            nums = [float(x) for x in NUMBER_RE.findall(line[m.end():])]
            nums = [x for x in nums if x > 0 and plausible(x)][:2]
            if nums:
                entry_lo, entry_hi = min(nums), max(nums)
                break

        order_type = None
        if m := ORDER_TYPE_RE.search(t):
            order_type = m.group(1)
        elif MARKET_RE.search(t):
            order_type = "MARKET"

        # Sanity checks: drop implausible TPs, reject inconsistent SL.
        tps = [tp for tp in tps if tp == HOLD or plausible(tp)]
        base_lo = entry_lo if entry_lo is not None else None
        base_hi = entry_hi if entry_hi is not None else None
        if sl is not None and base_lo is not None:
            if side == "BUY" and sl >= base_lo:
                return None, f"!BUY signal but SL {sl:g} is not below entry {base_lo:g}"
            if side == "SELL" and sl <= base_hi:
                return None, f"!SELL signal but SL {sl:g} is not above entry {base_hi:g}"
        anchor = base_hi if side == "BUY" else base_lo
        if anchor is None:
            anchor = sl
        if anchor is not None:
            tps = [tp for tp in tps if tp == HOLD or (tp > anchor if side == "BUY" else tp < anchor)]
        if self.require_sl_or_tp and sl is None and not [tp for tp in tps if tp != HOLD]:
            return None, f"!{side} {symbol}: TP levels are on the wrong side of the entry"

        return TradeSignal(symbol=symbol, side=side, entry_lo=entry_lo, entry_hi=entry_hi,
                           sl=sl, tps=tps[:MAX_TP], order_type=order_type), ""

    def parse_update(self, text: str) -> SignalUpdate:
        """Parse text as a follow-up command only (used for text appended to an edited post)."""
        return self._parse_update(normalize(text))

    def _parse_update(self, t: str) -> SignalUpdate:
        u = SignalUpdate()
        if m := TP_HIT_RE.search(t):
            u.tp_hit = int(m.group(1) or m.group(2))
        if self.sl_hit_re and self.sl_hit_re.search(t):
            u.sl_hit = True
            return u

        pct = None
        for rx in (self.partial_re, self.partial_rev_re):
            if rx and (m := rx.search(t)):
                pct = float(m.group(1))
                break
        if pct is None and self.half_re and self.half_re.search(t):
            pct = 50.0
        if pct is not None and 0 < pct < 100:
            u.close_pct = pct
        elif pct is not None and pct >= 100:
            u.close_all = True
        elif self.close_re and self.close_re.search(t):
            u.close_all = True
        if re.search(_B + r"CLOSE\s+(?:ALL|EVERYTHING|ALL\s+TRADES|REMAINING)" + _E, t):
            u.close_all, u.close_pct = True, None

        if self.cancel_re and self.cancel_re.search(t):
            u.cancel_pending = True
        if self.be_re and self.be_re.search(t):
            u.breakeven = True
        if self.layer_re and self.layer_re.search(t):
            u.layer = True

        if (self.modify_re and self.modify_re.search(t)) or re.search(_B + r"(?:SL|TP\s*\d?)\s+TO\s+\d", t):
            if m := SL_RE.search(t):
                u.new_sl = float(m.group(1))
            seq = 0
            for m in TP_RE.finditer(t):
                seq = int(m.group(1)) if m.group(1) else seq + 1  # "change TP2 to 3670" keeps index 2
                if m.group(2) not in ("OPEN", "HOLD", "RUNNER", "RUNNING") and 1 <= seq <= MAX_TP:
                    u.new_tps[seq] = float(m.group(2))
        if u.close_all:
            u.close_pct = None
        return u
