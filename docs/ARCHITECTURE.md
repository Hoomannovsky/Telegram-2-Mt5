# Architecture and roadmap

## Components

| Part | Tech | Responsibility |
|---|---|---|
| `tg2mt5/telegram_service.py` | Telethon (MTProto user login) on the Qt loop via qasync | login, list channels, new/edited message events |
| `tg2mt5/signal_parser.py` | regex + keyword lists from Settings | message → `TradeSignal` or `SignalUpdate` |
| `tg2mt5/router.py` + `store.py` | SQLite | links replies/updates/edits to the original signal, routes per terminal |
| `tg2mt5/bridge.py` | files | writes command files, reads EA results + heartbeat |
| `tg2mt5/terminals.py` | filesystem | finds MT5 data folders, installs/compiles the EA with `metaeditor64.exe` |
| `tg2mt5/ui/` | PySide6 | main window, login, MetaTrader configuration, settings, parser test |
| `ea/TG2MT5_Copier.mq5` | MQL5 | all trade decisions: layers, TPs, lots, duplicates, BE, partial close, trailing |

**Split of responsibilities:** the app decides *what the channel said* and *which terminal gets it*.
The EA decides *how to trade it* (EA inputs), so each terminal/account can trade differently.

## Bridge protocol (v1)

Folder: `<terminal data folder>\MQL5\Files\TG2MT5\`

* `inbox\<20-digit id>.cmd`: written by the app (`.tmp`, then renamed, so the EA never reads half a file).
  ASCII `key=value` lines.
* `outbox\<id>.ack`: written by the EA after executing (`ok=1/0`, one `log=` line per message).
* `status.txt`: heartbeat every 3 s (`time`, `login`, `balance`, `trade_allowed`, `positions`…). The app shows
  *EA online* if it is less than 15 s old.

```
v=1                       v=1
cmd=…                     cmd=…
ts=1764770000             ts=…
action=OPEN               action=UPDATE
sig=12                    sig=12
symbol=XAUUSD             close_pct=20
side=BUY                  breakeven=1
entry_lo=3643             tp_hit=1
entry_hi=3649
sl=3638
tp1=3654 … tp4=HOLD
```

When a terminal's trade settings are managed in the app, the signal is sent as `action=OPEN_APP` with
`set_layers`, `set_lot_mode` (FIXED/RISK), `set_lot`, `set_risk`, `set_tps` (e.g. `123`) and `set_hold`. It is a separate
action so that an older EA refuses the signal instead of trading its own lot size.

`mt5_setup.py` starts MT5 with `/config:<file>` (`[StartUp]` opens a chart with the EA). That chart is not saved by MT5,
hence the *Start MetaTrader* button. `ea.lock` is held open by the active EA, so a second copy stays on standby.

Every order carries the comment `TGC|<sig>|<tp index>|<layer>` plus a terminal global variable keyed by
ticket (for brokers that rewrite comments). That's how updates find the right trades, even after a restart.

## Safety rules

* Messages older than *max signal age* (app, 180 s) and OPEN commands older than *InpMaxSignalAgeSec*
  (EA, 300 s) are rejected. Nothing stale executes after downtime, or while Algo Trading was off.
* A message is a new signal only with symbol + direction + SL or TP. A BUY with SL above entry is rejected.
* "New SL/TP" numbers that are far (>15%) from the signal's prices are ignored.
* The same signal id is never opened twice. The same symbol + direction within N minutes is treated as a duplicate.

## Roadmap

**Phase 1: MVP (this version)**
- [x] Telegram login, channel picker, per-terminal channel mapping
- [x] MT5 detection (`%APPDATA%\MetaQuotes\Terminal\*\origin.txt`, portable installs, Browse)
- [x] EA install + auto-compile via the terminal's MetaEditor
- [x] Parser: zones, TP1..TP5, Hold TP, order types, fancy unicode text, keyword settings, skip words, parser test
- [x] Updates: partial close %, breakeven, SL hit, close all, cancel pending, modify SL/TP, layer, edits
- [x] EA: layers across zone, one order per TP, fixed lots / risk %, SL/TP fallbacks, duplicates, max signals,
      pending expiry, TP-hit events, trailing SL, auto-close losing trades, symbol prefix/suffix detection
- [x] Windows `.exe` build on GitHub Actions

**Phase 2: after demo testing**
- [ ] Tune the parser with more real messages from your channels (per-channel templates if needed)
- [ ] Trade history panel in the app (from EA acks)
- [ ] Partial close on TP hit (in MT5), ATR / Parabolic SAR trailing
- [ ] Start with Windows, tray icon, notifications

**Phase 3: commercial (optional)**
- [ ] Licensing / activation, installer, auto-update
- [ ] Multi-language UI
