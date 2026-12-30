"""App settings, persisted as JSON in the user's app-data folder."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field, fields
from pathlib import Path
from typing import Optional

APP_NAME = "TG2MT5 Copier"
APP_VERSION = "0.2.0"
DATA_DIR_NAME = "TG2MT5"


def app_data_dir() -> Path:
    """%APPDATA%\\TG2MT5 on Windows (override with TG2MT5_HOME)."""
    if os.environ.get("TG2MT5_HOME"):
        path = Path(os.environ["TG2MT5_HOME"])
    elif os.environ.get("APPDATA"):
        path = Path(os.environ["APPDATA"]) / DATA_DIR_NAME
    else:
        path = Path.home() / ".tg2mt5"
    path.mkdir(parents=True, exist_ok=True)
    return path


# Symbol names used in messages -> canonical symbol sent to the EA.
# The EA then finds the broker's own name (prefix/suffix, GOLD vs XAUUSD...).
DEFAULT_ALIASES: dict[str, str] = {
    "GOLD": "XAUUSD", "XAU": "XAUUSD", "XAUUSD": "XAUUSD",
    "SILVER": "XAGUSD", "XAG": "XAGUSD", "XAGUSD": "XAGUSD",
    "BTC": "BTCUSD", "BITCOIN": "BTCUSD", "BTCUSD": "BTCUSD", "BTCUSDT": "BTCUSD",
    "ETH": "ETHUSD", "ETHUSD": "ETHUSD", "ETHUSDT": "ETHUSD",
    "US30": "US30", "DOW": "US30", "DJ30": "US30", "DOWJONES": "US30",
    "NAS100": "NAS100", "NASDAQ": "NAS100", "US100": "NAS100", "USTEC": "NAS100", "NAS": "NAS100",
    "US500": "US500", "SPX500": "US500", "SP500": "US500", "SPX": "US500",
    "GER40": "GER40", "DAX": "GER40", "DE40": "GER40", "GER30": "GER40",
    "UK100": "UK100", "FTSE": "UK100",
    "USOIL": "USOIL", "WTI": "USOIL", "OIL": "USOIL", "XTIUSD": "USOIL",
}


def builtin_api() -> Optional[tuple[int, str]]:
    """App API ID/hash baked into the build (tg2mt5/_build_keys.py, written by CI from
    repository secrets) or given via TG2MT5_API_ID / TG2MT5_API_HASH. Users then only
    sign in with phone + code."""
    try:
        from . import _build_keys  # type: ignore[attr-defined]
        if int(_build_keys.API_ID) and _build_keys.API_HASH:
            return int(_build_keys.API_ID), str(_build_keys.API_HASH)
    except (ImportError, AttributeError, ValueError):
        pass
    try:
        api_id, api_hash = int(os.environ.get("TG2MT5_API_ID", "0")), os.environ.get("TG2MT5_API_HASH", "")
    except ValueError:
        return None
    return (api_id, api_hash) if api_id and api_hash else None


def _kw(*words: str):
    return field(default_factory=lambda: list(words))


@dataclass
class Keywords:
    """Comma-separated keyword lists editable in Settings -> Signal commands."""

    buy: list[str] = _kw("BUY", "LONG")
    sell: list[str] = _kw("SELL", "SHORT")
    close: list[str] = _kw("CLOSE", "CLOSE ALL", "CLOSE NOW", "CUT", "EXIT")
    partial_close: list[str] = _kw("CLOSE", "CLOSING", "CUT", "SECURE", "SECURING",
                                   "TAKE", "TAKING", "BOOK", "BOOKING")
    breakeven: list[str] = _kw("BREAKEVEN", "BREAK EVEN", "BREAK-EVEN", "SL TO BE",
                               "STOP TO BE", "SL TO ENTRY", "RISK FREE")
    sl_hit: list[str] = _kw("HIT SL", "SL HIT", "SL HAS BEEN HIT", "STOPPED OUT",
                            "STOP LOSS HIT", "HIT STOP LOSS")
    cancel: list[str] = _kw("CANCEL", "DELETE PENDING", "REMOVE PENDING")
    modify: list[str] = _kw("MODIFY", "CHANGE", "MOVE", "MOVING", "NEW SL", "NEW TP",
                            "ADJUST", "UPDATE SL", "UPDATE TP")
    layer: list[str] = _kw("LAYER", "ADD LAYER", "RE-ENTER", "REENTER", "RE-ENTRY")
    skip: list[str] = _kw()

    @classmethod
    def from_dict(cls, d: dict) -> "Keywords":
        known = {f.name for f in fields(cls)}
        return cls(**{k: list(v) for k, v in (d or {}).items() if k in known})


@dataclass
class TradeSettings:
    """How much to trade per signal; sent to the EA with every new signal."""

    layers: int = 5
    lot_mode: str = "FIXED"  # FIXED: `lot` per order. RISK: `risk_percent` of equity per signal
    lot: float = 0.01
    risk_percent: float = 1.0
    tps: list[int] = field(default_factory=lambda: [1, 2, 3])
    hold_tp: bool = False    # keep a runner without TP when the signal says "TP4: Hold"

    def summary(self) -> str:
        per_layer = len(self.tps) + (1 if self.hold_tp else 0)
        orders = self.layers * per_layer
        size = (f"{self.risk_percent:g}% risk in total" if self.lot_mode == "RISK"
                else f"{orders * self.lot:.2f} lots in total")
        return f"Up to {orders} order{'s' if orders != 1 else ''} per signal, {size}"

    @classmethod
    def from_dict(cls, d: dict) -> "TradeSettings":
        known = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in known})


@dataclass
class TerminalConfig:
    data_dir: str
    name: str = ""
    install_dir: str = ""
    channels: list[int] = field(default_factory=list)
    enabled: bool = True
    trade: Optional[TradeSettings] = None  # None = use the EA inputs set in MT5 (F7)
    auto_attached: bool = False            # the app started the EA (MT5 won't restore it by itself)

    def __post_init__(self):
        if isinstance(self.trade, dict):
            self.trade = TradeSettings.from_dict(self.trade)


@dataclass
class AppConfig:
    api_id: int = 0
    api_hash: str = ""
    phone: str = ""
    keywords: Keywords = field(default_factory=Keywords)
    symbol_aliases: dict[str, str] = field(default_factory=dict)  # user additions
    max_signal_age_sec: int = 180
    link_updates_to_last_signal: bool = True
    last_signal_max_age_hours: int = 72
    require_sl_or_tp: bool = True
    terminals: list[TerminalConfig] = field(default_factory=list)
    channel_titles: dict[str, str] = field(default_factory=dict)

    # ---- helpers -------------------------------------------------------
    def api_credentials(self) -> Optional[tuple[int, str]]:
        """The user's own API ID/hash if entered (Advanced), else the built-in one."""
        if self.api_id and self.api_hash:
            return self.api_id, self.api_hash
        return builtin_api()

    def aliases(self) -> dict[str, str]:
        merged = dict(DEFAULT_ALIASES)
        merged.update({k.strip().upper(): v.strip().upper()
                       for k, v in self.symbol_aliases.items() if k.strip() and v.strip()})
        return merged

    def terminals_for_chat(self, chat_id: int) -> list[TerminalConfig]:
        return [t for t in self.terminals if t.enabled and chat_id in t.channels]

    def watched_chats(self) -> set[int]:
        return {c for t in self.terminals if t.enabled for c in t.channels}

    def terminal(self, data_dir: str) -> Optional[TerminalConfig]:
        key = os.path.normcase(os.path.normpath(data_dir))
        for t in self.terminals:
            if os.path.normcase(os.path.normpath(t.data_dir)) == key:
                return t
        return None

    def channel_title(self, chat_id: int) -> str:
        return self.channel_titles.get(str(chat_id), str(chat_id))

    # ---- persistence ---------------------------------------------------
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "AppConfig":
        d = dict(d or {})
        known = {f.name for f in fields(cls)}
        cfg = cls(**{k: v for k, v in d.items()
                     if k in known and k not in ("keywords", "terminals")})
        cfg.keywords = Keywords.from_dict(d.get("keywords") or {})
        tknown = {f.name for f in fields(TerminalConfig)}
        cfg.terminals = [TerminalConfig(**{k: v for k, v in t.items() if k in tknown})
                         for t in d.get("terminals") or [] if t.get("data_dir")]
        return cfg

    @classmethod
    def load(cls, path: Optional[Path] = None) -> "AppConfig":
        path = path or app_data_dir() / "config.json"
        if not path.exists():
            return cls()
        try:
            return cls.from_dict(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self, path: Optional[Path] = None) -> None:
        path = path or app_data_dir() / "config.json"
        tmp = path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.to_dict(), indent=2), encoding="utf-8")
        os.replace(tmp, path)
