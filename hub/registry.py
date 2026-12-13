# -*- coding: utf-8 -*-
"""Agent Attention Hub — Session Registry & State Persistence.

Maintains session metadata and correlated wait sets.
Persists atomically to registry.json with POSIX mode 0600.
"""
import os
import time
import json
import re
from dataclasses import dataclass, field, asdict
from typing import Dict, List, Optional
from . import config

_TAB_UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
_BOB_TASK_ID_RE = re.compile(r"^[0-9a-f]{32}$", re.I)
_CLAUDE_SESSION_ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)

NAME_MAX = 80

def validate_resume_id(agent_kind: Optional[str], resume_id: Optional[str]) -> Optional[str]:
    """Validates resume_id format against agent kind. Returns normalized ID or None."""
    if not resume_id or not isinstance(resume_id, str):
        return None
    resume_id = resume_id.strip()
    k = (agent_kind or "").lower()
    if k == "bob":
        return resume_id.lower() if _BOB_TASK_ID_RE.match(resume_id) else None
    elif k == "claude":
        return resume_id.lower() if _CLAUDE_SESSION_ID_RE.match(resume_id) else None
    return None

def validate_name(name) -> str:
    """The user-chosen session name: non-empty, <= NAME_MAX chars, printable, no control chars/newlines.
    Raises ValueError with a message that is safe to show the user."""
    if not isinstance(name, str) or not name.strip():
        raise ValueError("name must not be empty")
    name = name.strip()
    if len(name) > NAME_MAX:
        raise ValueError(f"name is longer than {NAME_MAX} characters")
    if not name.isprintable():
        raise ValueError("name contains control or non-printable characters")
    return name

def is_tab_uuid(value) -> bool:
    """True only for a canonical lower-case UUID string. Gate for storing or passing a tab uuid anywhere."""
    return isinstance(value, str) and _TAB_UUID_RE.match(value) is not None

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
    name_locked: bool = False  # name chosen by the user (new-tab / rename): event-derived names never overwrite it
    summary: str = ""          # last one-line summary for non-agent rows (e.g. "finished (exit 0)")
    resume_id: Optional[str] = None
    closed_by_user: bool = False

    def has_terminal(self) -> bool:
        return bool(self.scope or self.tty or self.ptyxis_tab)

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
        # scope -> learned tab uuid. A cgroup scope lives exactly as long as its tab, so a row that is deleted and
        # recreated in the same tab (Bob SessionEnd+SessionStart on /new or resume) gets its uuid back.
        self.tab_memory: Dict[str, str] = {}
        config.ensure_runtime_dir()

    def get_or_create(self, session_id: str, pid: int, agent_kind: str, cwd: str,
                      name: Optional[str] = None,
                      tty: Optional[str] = None, scope: Optional[str] = None,
                      ptyxis_tab: Optional[str] = None, group: Optional[str] = None,
                      kitty_window_id: Optional[int] = None,
                      x11_win_id: Optional[int] = None,
                      kind: str = "agent",
                      name_locked: bool = False,
                      resume_id: Optional[str] = None,
                      closed_by_user: bool = False) -> RegisteredSession:
        if not name or not name.strip():
            name = session_id if not session_id.isdigit() else (os.path.basename(cwd) if cwd else f"{agent_kind}-{pid}")
        name = name.strip()
        if not is_tab_uuid(ptyxis_tab):
            ptyxis_tab = None

        if session_id not in self.sessions:
            if not ptyxis_tab and scope:
                ptyxis_tab = self.tab_memory.get(scope)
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
                outstanding_waits={},
                name_locked=name_locked,
                resume_id=validate_resume_id(agent_kind, resume_id),
                closed_by_user=closed_by_user
            )
        else:
            s = self.sessions[session_id]
            s.pid = pid
            s.last_event_ts = time.time()
            if agent_kind and agent_kind not in ("generic", "agent"):
                s.agent_kind = agent_kind
            if name_locked and not s.name_locked:   # the first lock wins; a repeated register never undoes a rename
                s.name, s.name_locked = name, True
            elif name and not s.name_locked and not s.name:
                s.name = name
            if cwd: s.cwd = cwd
            if tty: s.tty = tty
            if scope: s.scope = scope
            if ptyxis_tab: s.ptyxis_tab = ptyxis_tab
            if group: s.group = group
            if kitty_window_id: s.kitty_window_id = kitty_window_id
            if x11_win_id: s.x11_win_id = x11_win_id
            valid_res_id = validate_resume_id(s.agent_kind or agent_kind, resume_id)
            if valid_res_id:
                s.resume_id = valid_res_id
            if closed_by_user:
                s.closed_by_user = True
        return self.sessions[session_id]

    def find_superseded(self, session: RegisteredSession) -> List[str]:
        """Ids of OTHER sessions made stale by `session` (the survivor), always the same pid.

        - both rows have terminal info: same terminal (scope when both have one, else tty) and strictly older;
        - the other row has NO terminal info (scope/tty/ptyxis_tab): it is the same process seen without a
          terminal (e.g. a liveness-discovered row), so it goes, whether older or not.
        Different pids are never merged. The opposite case (`session` has no terminal info, another row does)
        is `find_terminal_row`.
        """
        stale = []
        for sid, other in self.sessions.items():
            if sid == session.id or other.pid != session.pid:
                continue
            if not other.has_terminal():
                if session.has_terminal() or other.last_event_ts <= session.last_event_ts:
                    stale.append(sid)
                continue
            if session.scope and other.scope:
                same_terminal = session.scope == other.scope
            elif session.tty and other.tty:
                same_terminal = session.tty == other.tty
            else:
                same_terminal = False
            if same_terminal and other.last_event_ts < session.last_event_ts:
                stale.append(sid)
        return stale

    def find_terminal_row(self, session: RegisteredSession) -> Optional[RegisteredSession]:
        """If `session` has no terminal info, the same-pid row that has it (the row to keep), else None."""
        if session.has_terminal():
            return None
        for sid, other in self.sessions.items():
            if sid != session.id and other.pid == session.pid and other.has_terminal():
                return other
        return None

    def remove_session(self, session_id: str):
        if session_id in self.sessions:
            self._update_tab_memory()
            del self.sessions[session_id]
            self.save_to_disk()

    def _update_tab_memory(self):
        for s in self.sessions.values():
            if s.scope and is_tab_uuid(s.ptyxis_tab):
                self.tab_memory[s.scope] = s.ptyxis_tab
        if os.path.isdir("/sys/fs/cgroup"):   # forget tabs that no longer exist
            for scope in [sc for sc in self.tab_memory if not os.path.exists("/sys/fs/cgroup" + sc)]:
                del self.tab_memory[scope]

    def save_to_disk(self):
        try:
            self._update_tab_memory()
            data = {
                "saved_at": time.time(),
                "sessions": {k: asdict(v) for k, v in self.sessions.items()},
                "tab_memory": self.tab_memory,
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
            mem = data.get("tab_memory", {})
            if isinstance(mem, dict):
                self.tab_memory = {k: v for k, v in mem.items()
                                   if isinstance(k, str) and is_tab_uuid(v) and f"ptyxis-spawn-{v}" not in k}
            for sid, sdata in raw_sessions.items():
                pid = sdata.get("pid")
                # Verify process liveness via /proc/<pid>
                if pid and os.path.exists(f"/proc/{pid}"):
                    sess = RegisteredSession(**sdata)
                    # Older hooks stored the cgroup scope uuid here; it is NOT the tab uuid (DECISIONS D1).
                    if sess.ptyxis_tab and (not is_tab_uuid(sess.ptyxis_tab) or f"ptyxis-spawn-{sess.ptyxis_tab}" in (sess.scope or "")):
                        sess.ptyxis_tab = None
                    self.sessions[sid] = sess
                else:
                    print(f"[Registry] Discarding stale session {sid} (PID {pid} not running)")
            print(f"[Registry] Restored {len(self.sessions)} active sessions from disk")
        except Exception as e:
            print(f"[Registry] Error loading state from disk: {e}")
