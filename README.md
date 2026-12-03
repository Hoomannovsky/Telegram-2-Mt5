# TG2MT5 Copier

A Windows desktop app that reads trading signals from your Telegram channels and executes them in
MetaTrader 5 via a companion Expert Advisor (EA).

```
Telegram channel ──> TG2MT5 Copier app ──(command files)──> TG2MT5_Copier EA in MT5 A
   (your account)     parse + route per      MQL5\Files\TG2MT5   TG2MT5_Copier EA in MT5 B
                      terminal/channel
```

* Logs in with **your own Telegram account**, so it works with private/paid channels (no bot needed).
* Finds every MT5 installation on the PC. Each terminal can copy its **own channels**
  (MT5 A → channel AA, MT5 B → channel AB).
* Understands zones, multiple TPs, "Hold" TPs, and follow-up messages
  (`TP1 HIT… close 20% + move SL to breakeven`, `Hit SL`, `close all`, `move SL to …`, edits).
* Opens **entry layers** spread over the signal's zone, one order per TP, with fixed lots or risk %.

> ⚠️ Trading is risky. Run it on a **demo account** first and watch a few signals before going live.

## Setup

1. **Download** the latest build: GitHub → *Actions* → *Build Windows app* → artifact
   `TG2MT5Copier-windows` (contains `TG2MT5Copier.exe`).
2. **Run `TG2MT5Copier.exe`** → *Sign in* → enter your phone number → enter the code Telegram sends you
   (and your 2-step password if you have one). The app can then read every channel your account has joined.
3. *(Builds without a built-in key only)* the sign-in screen also asks for an API ID/hash. See
   [Built-in Telegram app key](#built-in-telegram-app-key).
4. **Configure MetaTrader** → pick a terminal → *Install / update EA* (copies and compiles the EA with that
   terminal's MetaEditor) → tick the channels it should copy → *Save*.
5. **In MT5**: open any chart → *Navigator → Expert Advisors → TG2MT5 → TG2MT5_Copier* → drag onto **one** chart.
   Set inputs (below), and make sure **Algo Trading** is on. The app's table should show *EA online*.
6. Use **Settings → Parser test** to paste messages from your channel and check how they're read.

Keep the app running while you want signals copied. MT5 must be running too.

## Recommended EA inputs for a "zone + 5 layers" gold channel

| Input | Value | Result |
|---|---|---|
| Entry layers per signal | 5 | 1 market order + 4 buy/sell limits spread across the zone |
| Signal TP mode | One order per TP | each layer gets a TP1, TP2 and TP3 order |
| TP1/TP2/TP3 open? | true, TP4 false | `TP4: Hold` is skipped (set *Open order for Hold TP* to keep a runner) |
| Lots per TP1/2/3 order | 0.01 | 5 layers × 3 TPs = 15 orders, 0.15 lots in total |
| Lot sizing mode | Risk % (alternative) | total loss at SL ≈ *Risk %* of equity, split over all orders |
| Follow partial close / breakeven | true | "close 20% + BE" closes 20% of the volume (TP1 orders first) and moves the rest to entry + offset |
| Delete unfilled layers on partial close / BE | true | pending layers are removed once the trade has moved |

The EA expects a **hedging** account. On netting accounts, layers merge into one position.

## How messages are handled

| Message | Action sent to the EA |
|---|---|
| New signal with symbol + BUY/SELL + SL or TP | `OPEN`: layers × TPs |
| Reply to a signal, or any update (linked to the channel's latest signal) | `UPDATE` |
| `close 20%`, `take 50% profit`, `close half` | partial close |
| `breakeven`, `SL to BE`, `move stop to BreakEven` | SL → entry (+ offset) |
| `Hit SL`, `SL hit`, `stopped out` | close what's left and delete pending layers |
| `close`, `close all`, `exit` | close everything for that signal |
| `move SL to 3645`, `change TP2 to 3670` | modify SL/TP |
| Signal message edited (new SL/TP) | modify |
| Text appended to the signal post (`TP1 HIT… close 20%`) | update |

All keywords are editable in *Settings*. Messages older than 3 minutes (configurable) are ignored so that
nothing old gets executed after a restart.

## Built-in Telegram app key

Every Telegram client program needs an "app key" (API ID + hash). It identifies the **program**, not a channel,
so it doesn't limit which channels you can read. Telegram Desktop has its own key built in. To make this app work
the same way (users only enter phone + code), add the key to the build once:

1. Log in at <https://my.telegram.org/apps> → create an application (any name, platform *Desktop*).
2. In this GitHub repository: *Settings → Secrets and variables → Actions → New repository secret*:
   `TG_API_ID` = the App api_id, `TG_API_HASH` = the App api_hash.
3. Re-run the *Build Windows app* workflow. The new `.exe` has the key built in.

A key entered under *Advanced: use my own API ID* on the sign-in screen overrides the built-in one.

## Development

```bash
python -m venv .venv
```

```bash
.venv\Scripts\activate
```

```bash
pip install -r requirements-dev.txt
```

```bash
python -m pytest
```

```bash
python run_app.py
```

Project layout: `tg2mt5/` (app: parser, router, bridge, Telegram, UI), `ea/TG2MT5_Copier.mq5` (EA),
`tests/`, `docs/ARCHITECTURE.md` (design and roadmap).

App data (settings, Telegram session, signal history) lives in `%APPDATA%\TG2MT5`. The Telegram session file
gives access to your account, so don't share it.
