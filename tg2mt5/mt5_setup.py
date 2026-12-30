"""One-click setup: install the EA, (re)start MT5 with it attached, and check that it runs.

MT5 is started with a small config file (terminal64.exe /config:<file>). Its [StartUp]
section opens an extra chart with the EA on it, and [Experts] switches Algo Trading on.
MT5 does NOT save that extra chart when it closes, so an EA attached this way has to be
started from the app again ("Start MetaTrader"). An EA dragged onto a chart by hand is
saved by MT5 and comes back on its own.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from .bridge import EaStatus, bridge_for
from .config import app_data_dir
from .terminals import EA_NAME, EA_SUBDIR, Mt5Terminal, bundled_ea, ea_state, install_ea, read_text_any

CLOSE_TIMEOUT = 40
START_TIMEOUT = 75
RELOAD_TIMEOUT = 8
DEFAULT_SYMBOL = "EURUSD"

MANUAL_STEPS = ("To finish by hand, in MT5: Navigator > Expert Advisors > TG2MT5 > TG2MT5_Copier, drag it onto ONE "
                "chart and switch on Algo Trading.")


@dataclass
class SetupResult:
    ok: bool
    message: str
    attached: bool = False  # the EA runs on a temporary chart opened by the app


def bundled_version() -> str:
    m = re.search(r'#define\s+EA_VERSION\s+"([^"]+)"', read_text_any(bundled_ea()))
    return m.group(1) if m else ""


def is_ready(term: Mt5Terminal, since: float = 0.0) -> bool:
    """The current EA version is running (with a heartbeat newer than `since`)."""
    st = bridge_for(term.data_dir).status()
    return st.online and st.updated >= since and st.values.get("version") == bundled_version()


def chart_symbol(term: Mt5Terminal, status: Optional[EaStatus] = None) -> str:
    """A symbol name this broker really has (EURUSD may be called EURUSD.m there)."""
    known = (status or bridge_for(term.data_dir).status()).values.get("symbol")
    if known:
        return known
    bases = Path(term.data_dir) / "bases"
    folders = [bases / term.server / "history"] if term.server else []
    try:
        names = sorted(d.name for f in folders if f.is_dir() for d in f.iterdir() if d.is_dir())
    except OSError:
        names = []
    for wanted in ("EURUSD", "XAUUSD", "GOLD"):
        for name in names:
            if wanted in name.upper():
                return name
    return names[0] if names else DEFAULT_SYMBOL


def startup_config(symbol: Optional[str]) -> str:
    """symbol=None: only switch on Algo Trading, without opening an extra chart."""
    lines = ["[Experts]", "AllowLiveTrading=1", "Enabled=1"]
    if symbol:
        lines += ["[StartUp]", f"Expert={EA_SUBDIR}\\{EA_NAME}", f"Symbol={symbol}", "Period=H1"]
    return "\r\n".join(lines) + "\r\n"


class Mt5Process:
    """Start/stop one terminal. Only ever touches the terminal64.exe in its own install folder."""

    def __init__(self, term: Mt5Terminal):
        self.term = term
        self.exe = Path(term.install_dir) / "terminal64.exe" if term.install_dir else None

    def supported(self) -> bool:
        return sys.platform == "win32" and self.exe is not None and self.exe.exists()

    def _powershell(self, action: str) -> str:
        script = ("Get-Process terminal64 -ErrorAction SilentlyContinue | "
                  "Where-Object { $_.Path -eq $env:TG2MT5_EXE } | " + action)
        r = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                           capture_output=True, text=True, timeout=30,
                           env={**os.environ, "TG2MT5_EXE": os.path.normpath(str(self.exe))},
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        return r.stdout.strip()

    def running(self) -> bool:
        return bool(self._powershell("ForEach-Object { $_.Id }"))

    def close(self, timeout: float = CLOSE_TIMEOUT) -> bool:
        """Ask MT5 to close normally, as if its X was clicked. Never kills it."""
        self._powershell("ForEach-Object { [void]$_.CloseMainWindow() }")
        end = time.time() + timeout
        while time.time() < end:
            if not self.running():
                return True
            time.sleep(1)
        return False

    def start(self, symbol: Optional[str]) -> None:
        ini = app_data_dir() / "mt5_start.ini"
        ini.write_bytes(startup_config(symbol).encode("utf-16"))
        cmd = f'"{self.exe}" /config:"{ini}"' + (" /portable" if self.term.portable else "")
        subprocess.Popen(cmd, cwd=self.term.install_dir)


def _wait_ready(term: Mt5Terminal, since: float, timeout: float) -> bool:
    end = time.time() + timeout
    while True:
        if is_ready(term, since):
            return True
        if time.time() >= end:
            return False
        time.sleep(0.5)


def _done(term: Mt5Terminal, attached: bool) -> SetupResult:
    st = bridge_for(term.data_dir).status()
    msg = f"The copier is running in {term.name} on account {st.values.get('login', '?')}."
    if not st.trade_allowed:
        return SetupResult(False, msg + "\n\nOne step left: click the Algo Trading button in MT5 so it turns green.",
                           attached)
    if attached:
        msg += ("\n\nMT5 does not remember this chart when it closes. After restarting MT5 or the PC, click "
                "Start MetaTrader in the app.")
    return SetupResult(True, msg, attached)


def set_up(term: Mt5Terminal, auto_attached: bool = False, process: Optional[Mt5Process] = None) -> SetupResult:
    """Blocking (up to a few minutes); run it in a thread.

    auto_attached: the EA was last started by this function, not dragged onto a chart by hand."""
    proc = process or Mt5Process(term)
    if ea_state(term.data_dir) != "installed":
        ok, msg = install_ea(term)
        if not ok or ea_state(term.data_dir) != "installed":
            return SetupResult(False, msg)
    if is_ready(term):
        return _done(term, auto_attached)
    if not proc.supported():
        return SetupResult(False, "The EA is installed, but the app cannot start this MT5 itself.\n\n" + MANUAL_STEPS)

    before = bridge_for(term.data_dir).status()
    try:
        # An old version was running: MT5 may reload the freshly compiled EA by itself.
        if before.online and _wait_ready(term, time.time(), RELOAD_TIMEOUT):
            return _done(term, auto_attached)
        # The EA may sit on a chart the user set up (perhaps with their own F7 inputs). Then a plain
        # restart brings it back, and that must win over a new chart with default inputs.
        maybe_on_chart = not auto_attached and (before.online or (bool(before.values) and not proc.running()))
        for attach in ([False, True] if maybe_on_chart else [True]):
            if proc.running() and not proc.close():
                return SetupResult(False, "MT5 did not close. Close it yourself (check for an open message window in "
                                          "MT5), then click the button again.")
            started = time.time()
            proc.start(chart_symbol(term, before) if attach else None)
            if _wait_ready(term, started, START_TIMEOUT):
                return _done(term, attach)
    except (OSError, subprocess.SubprocessError) as e:
        return SetupResult(False, f"Could not restart MT5: {e}\n\n{MANUAL_STEPS}")
    return SetupResult(False, "The EA is installed and MT5 was started, but the EA did not report back. Check that MT5 is "
                              f"logged in to your account.\n\n{MANUAL_STEPS}")
