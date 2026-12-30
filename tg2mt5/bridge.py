"""File bridge between the app and the EA running inside one MT5 terminal.

Layout inside <terminal data folder>\\MQL5\\Files\\TG2MT5\\ :
    inbox\\<cmd>.cmd   commands written by the app (atomically: .tmp then rename)
    outbox\\<cmd>.ack  results written by the EA after executing a command
    status.txt        EA heartbeat (account, balance, trade permission...)
"""
from __future__ import annotations

import itertools
import os
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional

from .commands import PROTOCOL_VERSION, parse_kv, serialize

BRIDGE_DIR = "TG2MT5"
HEARTBEAT_TIMEOUT = 15  # seconds without a heartbeat -> EA considered offline

_last_id = 0


def next_command_id() -> str:
    """Monotonic, sortable id (zero padded so the EA can sort names as text)."""
    global _last_id
    _last_id = max(_last_id + 1, time.time_ns() // 1000)
    return f"{_last_id:020d}"


@dataclass
class Ack:
    cmd: str
    ok: bool
    sig: str
    lines: list[str] = field(default_factory=list)


@dataclass
class EaStatus:
    online: bool
    age: float
    values: dict
    updated: float = 0.0  # file time of the last heartbeat

    @property
    def trade_allowed(self) -> bool:
        return self.values.get("trade_allowed") == "1"

    def summary(self) -> str:
        if not self.online:
            return "EA offline"
        if not self.trade_allowed:
            return "EA online - Algo Trading OFF"
        return "EA online"


class TerminalBridge:
    def __init__(self, data_dir: str | Path):
        self.root = Path(data_dir) / "MQL5" / "Files" / BRIDGE_DIR
        self.inbox = self.root / "inbox"
        self.outbox = self.root / "outbox"

    def ensure_dirs(self) -> None:
        self.inbox.mkdir(parents=True, exist_ok=True)
        self.outbox.mkdir(parents=True, exist_ok=True)

    def send(self, command: dict) -> str:
        self.ensure_dirs()
        cmd_id = next_command_id()
        full = {"v": PROTOCOL_VERSION, "cmd": cmd_id, "ts": int(time.time()), **command}
        tmp = self.inbox / f"{cmd_id}.tmp"
        tmp.write_bytes(serialize(full).encode("ascii", "replace"))
        os.replace(tmp, self.inbox / f"{cmd_id}.cmd")
        return cmd_id

    def pending(self) -> int:
        return len(list(self.inbox.glob("*.cmd"))) if self.inbox.exists() else 0

    def poll_acks(self) -> list[Ack]:
        if not self.outbox.exists():
            return []
        acks = []
        for path in sorted(self.outbox.glob("*.ack")):
            try:
                data = parse_kv(path.read_bytes().decode("latin-1"))
                path.unlink()
            except OSError:
                continue  # still being written / locked; try next poll
            acks.append(Ack(cmd=data.get("cmd", path.stem), ok=data.get("ok") == "1",
                            sig=data.get("sig", ""), lines=[x for x in data.get("log", "").split("\n") if x]))
        return acks

    def status(self, now: Optional[float] = None) -> EaStatus:
        path = self.root / "status.txt"
        now = now or time.time()
        try:
            values = parse_kv(path.read_bytes().decode("latin-1"))
            mtime = path.stat().st_mtime
        except OSError:
            return EaStatus(False, float("inf"), {})
        try:
            age = now - float(values.get("time", "0"))
        except ValueError:
            age = float("inf")
        age = min(abs(age), now - mtime)  # tolerate a wrong PC time zone
        return EaStatus(age < HEARTBEAT_TIMEOUT, age, values, mtime)


_bridges: dict[str, TerminalBridge] = {}


def bridge_for(data_dir: str) -> TerminalBridge:
    if data_dir not in _bridges:
        _bridges[data_dir] = TerminalBridge(data_dir)
    return _bridges[data_dir]
