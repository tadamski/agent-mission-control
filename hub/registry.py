# -*- coding: utf-8 -*-
"""Agent Attention Hub — Session Registry & State Persistence.

Maintains session metadata and correlated wait sets.
Persists atomically to registry.json with POSIX mode 0600.
"""
import os
import time
import json
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional
from . import config

@dataclass
class WaitItem:
    correlation_id: str
    wait_type: str           # "permission" | "answer" | "form"
    tool_name: Optional[str]
    summary: str
    created_ts: float
    debounce_active: bool = True
    notified: bool = False

@dataclass
class RegisteredSession:
    id: str
    pid: int
    kind: str                # "agent" | "manual" | "shell-command"
    agent_kind: Optional[str]
    group: Optional[str]
    name: str
    cwd: str
    tty: Optional[str]
    ptyxis_tab: Optional[str]
    scope: Optional[str]
    kitty_window_id: Optional[int] = None
    x11_win_id: Optional[int] = None
    status: str = "WORKING"  # "WORKING" | "WAITING" | "TURN_DONE" | "IDLE" | "UNMONITORED"
    last_event_ts: float = 0.0
    outstanding_waits: Dict[str, List[dict]] = field(default_factory=dict)

    def total_waits_count(self) -> int:
        return sum(len(items) for items in self.outstanding_waits.values())

    def get_oldest_wait(self) -> Optional[dict]:
        oldest = None
        for items in self.outstanding_waits.values():
            for item in items:
                if oldest is None or item.get("created_ts", 0) < oldest.get("created_ts", 0):
                    oldest = item
        return oldest

class SessionRegistry:
    def __init__(self):
        self.sessions: Dict[str, RegisteredSession] = {}
        os.makedirs(config.HUB_RUNTIME_DIR, exist_ok=True)

    def get_or_create(self, session_id: str, pid: int, agent_kind: str, cwd: str,
                      name: Optional[str] = None,
                      tty: Optional[str] = None, scope: Optional[str] = None,
                      ptyxis_tab: Optional[str] = None, group: Optional[str] = None,
                      kitty_window_id: Optional[int] = None,
                      x11_win_id: Optional[int] = None,
                      kind: str = "agent") -> RegisteredSession:
        if not name or not name.strip():
            name = session_id if not session_id.isdigit() else (os.path.basename(cwd) if cwd else f"{agent_kind}-{pid}")
        name = name.strip()

        if session_id not in self.sessions:
            self.sessions[session_id] = RegisteredSession(
                id=session_id,
                pid=pid,
                kind=kind,
                agent_kind=agent_kind,
                group=group,
                name=name,
                cwd=cwd,
                tty=tty,
                ptyxis_tab=ptyxis_tab,
                scope=scope,
                kitty_window_id=kitty_window_id,
                x11_win_id=x11_win_id,
                status="WORKING",
                last_event_ts=time.time(),
                outstanding_waits={}
            )
        else:
            s = self.sessions[session_id]
            s.pid = pid
            s.last_event_ts = time.time()
            if name: s.name = name
            if cwd: s.cwd = cwd
            if tty: s.tty = tty
            if scope: s.scope = scope
            if ptyxis_tab: s.ptyxis_tab = ptyxis_tab
            if group: s.group = group
            if kitty_window_id: s.kitty_window_id = kitty_window_id
            if x11_win_id: s.x11_win_id = x11_win_id
        return self.sessions[session_id]

    def remove_session(self, session_id: str):
        if session_id in self.sessions:
            del self.sessions[session_id]
            self.save_to_disk()

    def save_to_disk(self):
        try:
            data = {
                "saved_at": time.time(),
                "sessions": {k: asdict(v) for k, v in self.sessions.items()}
            }
            tmp_path = config.REGISTRY_PATH + ".tmp"
            fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with open(fd, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2)
            os.replace(tmp_path, config.REGISTRY_PATH)
        except Exception as e:
            print(f"[Registry] Error saving state: {e}")

    def load_from_disk(self):
        if not os.path.exists(config.REGISTRY_PATH):
            return
        try:
            with open(config.REGISTRY_PATH, "r", encoding="utf-8") as f:
                data = json.load(f)
            raw_sessions = data.get("sessions", {})
            for sid, sdata in raw_sessions.items():
                pid = sdata.get("pid")
                # Verify process liveness via /proc/<pid>
                if pid and os.path.exists(f"/proc/{pid}"):
                    self.sessions[sid] = RegisteredSession(**sdata)
                else:
                    print(f"[Registry] Discarding stale session {sid} (PID {pid} not running)")
            print(f"[Registry] Restored {len(self.sessions)} active sessions from disk")
        except Exception as e:
            print(f"[Registry] Error loading state from disk: {e}")
