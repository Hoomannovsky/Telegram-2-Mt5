"""Find MetaTrader 5 terminals on this PC and install the EA into them.

MT5 keeps each terminal's data (MQL5 folder, logs, settings) in
%APPDATA%\\MetaQuotes\\Terminal\\<hash>\\ ; origin.txt there holds the install
path. Portable installs ("/portable") keep MQL5 next to terminal64.exe.
"""
from __future__ import annotations

import configparser
import hashlib
import os
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Optional

EA_NAME = "TG2MT5_Copier"
EA_SUBDIR = "TG2MT5"


@dataclass
class Mt5Terminal:
    data_dir: str
    install_dir: str = ""
    name: str = ""
    login: str = ""
    server: str = ""
    portable: bool = False

    @property
    def label(self) -> str:
        acct = f"  [{self.login} @ {self.server}]" if self.login else ""
        return f"{self.name or Path(self.data_dir).name}{acct}"


def read_text_any(path: Path) -> str:
    raw = path.read_bytes()
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")) or raw[1:2] == b"\x00":
        return raw.decode("utf-16", errors="ignore").lstrip("﻿")
    for enc in ("utf-8-sig", "cp1252"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            pass
    return raw.decode("latin-1")


def read_account(data_dir: Path) -> tuple[str, str]:
    ini = data_dir / "config" / "common.ini"
    if not ini.exists():
        return "", ""
    parser = configparser.ConfigParser(strict=False, interpolation=None)
    try:
        parser.read_string(read_text_any(ini))
        sect = parser["Common"] if parser.has_section("Common") else {}
        return sect.get("Login", "") or "", sect.get("Server", "") or ""
    except (configparser.Error, OSError):
        return "", ""


def _make(data_dir: Path, install_dir: str, portable: bool) -> Mt5Terminal:
    login, server = read_account(data_dir)
    name = PureWindowsPath(install_dir).name if install_dir else data_dir.name
    return Mt5Terminal(str(data_dir), install_dir, name, login, server, portable)


def _origin(data_dir: Path) -> str:
    try:
        return read_text_any(data_dir / "origin.txt").strip()
    except OSError:
        return ""


def terminals_root(appdata: Optional[str] = None) -> Path:
    return Path(appdata or os.environ.get("APPDATA", "")) / "MetaQuotes" / "Terminal"


def find_terminals(appdata: Optional[str] = None, program_dirs: Optional[list[str]] = None) -> list[Mt5Terminal]:
    found: dict[str, Mt5Terminal] = {}
    root = terminals_root(appdata)
    if root.is_dir():
        for d in sorted(root.iterdir()):
            if d.is_dir() and (d / "MQL5").is_dir():
                install = _origin(d)
                if install and not (Path(install) / "terminal64.exe").exists() and sys.platform == "win32":
                    continue  # stale data folder of an uninstalled terminal
                found[os.path.normcase(str(d))] = _make(d, install, False)

    # Portable installs: <Program Files>\<name>\terminal64.exe + MQL5 next to it
    if program_dirs is None:
        program_dirs = [os.environ.get(v, "") for v in ("ProgramFiles", "ProgramFiles(x86)")]
    for base in filter(None, program_dirs):
        base_p = Path(base)
        if not base_p.is_dir():
            continue
        try:
            children = list(base_p.iterdir())
        except OSError:
            continue
        for d in children:
            if (d / "terminal64.exe").exists() and (d / "MQL5").is_dir():
                found.setdefault(os.path.normcase(str(d)), _make(d, str(d), True))
    return list(found.values())


def terminal_from_path(path: str, appdata: Optional[str] = None) -> Optional[Mt5Terminal]:
    """For the Browse button: accepts an install folder or a data folder."""
    p = Path(path)
    if (p / "MQL5").is_dir():
        install = _origin(p) or (str(p) if (p / "terminal64.exe").exists() else "")
        return _make(p, install, (p / "terminal64.exe").exists())
    if (p / "terminal64.exe").exists():
        root = terminals_root(appdata)
        if root.is_dir():
            for d in root.iterdir():
                if os.path.normcase(os.path.normpath(_origin(d) or "?")) == os.path.normcase(os.path.normpath(str(p))):
                    return _make(d, str(p), False)
    return None


# ---------------------------------------------------------------------------
# EA installation
# ---------------------------------------------------------------------------

def resource_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS"))
    return Path(__file__).resolve().parent.parent


def bundled_ea() -> Path:
    return resource_dir() / "ea" / f"{EA_NAME}.mq5"


def ea_paths(data_dir: str) -> tuple[Path, Path]:
    folder = Path(data_dir) / "MQL5" / "Experts" / EA_SUBDIR
    return folder / f"{EA_NAME}.mq5", folder / f"{EA_NAME}.ex5"


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else ""


def ea_state(data_dir: str, source: Optional[Path] = None) -> str:
    mq5, ex5 = ea_paths(data_dir)
    if not mq5.exists() and not ex5.exists():
        return "not installed"
    source = source or bundled_ea()
    if source.exists() and _digest(mq5) != _digest(source):
        return "update available"
    if not ex5.exists() or ex5.stat().st_mtime < mq5.stat().st_mtime:
        return "not compiled"
    return "installed"


def install_ea(term: Mt5Terminal, source: Optional[Path] = None, compile_timeout: int = 120) -> tuple[bool, str]:
    source = source or bundled_ea()
    if not source.exists():
        return False, f"EA source not found: {source}"
    mq5, ex5 = ea_paths(term.data_dir)
    mq5.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(source, mq5)
    os.utime(mq5, None)

    editor = Path(term.install_dir) / "metaeditor64.exe" if term.install_dir else None
    if not editor or not editor.exists() or sys.platform != "win32":
        return True, (f"EA copied to {mq5}. Open it in MetaEditor and press F7 (Compile), "
                      "then attach it to one chart.")
    log = mq5.with_suffix(".log")
    started = time.time()
    cmd = f'"{editor}" /compile:"{mq5}" /log:"{log}"'
    try:
        subprocess.run(cmd, timeout=compile_timeout, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as e:
        return False, f"EA copied but compiling failed to run: {e}"
    log_text = read_text_any(log) if log.exists() else ""
    if ex5.exists() and ex5.stat().st_mtime >= started - 2:
        return True, (f"EA installed and compiled in {term.name}.\n\nIn THIS terminal: Navigator > Expert Advisors > "
                      "TG2MT5 > TG2MT5_Copier, drag it onto ONE chart and enable Algo Trading.")
    tail = "\n".join(line for line in log_text.splitlines() if "error" in line.lower())[-1500:]
    return False, "EA copied but did not compile.\n" + (tail or log_text[-1500:] or "No compiler log found.")
