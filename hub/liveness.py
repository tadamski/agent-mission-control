# -*- coding: utf-8 -*-
"""Agent Attention Hub — Process Liveness & Session Reconciler.

Polls /proc to verify active agent sessions, reads ~/.claude/sessions/*.json
to auto-discover running Claude sessions, and detects unmonitored sessions.
"""
import os
import glob
import json
import subprocess
from typing import Set, List, Dict, Callable
from hub.registry import SessionRegistry

def find_active_agent_pids() -> Dict[int, str]:
    """Scans running processes for primary AI coding agent CLI frontends."""
    found = {}
    try:
        res = subprocess.run(["pgrep", "-a", "-f", "(node.*bob|claude|codex)"],
                             capture_output=True, text=True, timeout=3)
        for line in res.stdout.splitlines():
            parts = line.strip().split(maxsplit=1)
            if len(parts) >= 1 and parts[0].isdigit():
                pid = int(parts[0])
                cmdline = parts[1] if len(parts) > 1 else ""
                # Avoid matching our own daemon, grep, or helper daemons
                if "hub" in cmdline or "pgrep" in cmdline or "python" in cmdline:
                    continue
                # Filter out Claude background workers and spares
                if "bg-pty-host" in cmdline or "bg-spare" in cmdline or "daemon run" in cmdline or "versions/" in cmdline:
                    continue
                # Filter out Bob internal connection servers
                if "w3-people" in cmdline or "propel-web-search" in cmdline or "connection" in cmdline:
                    continue

                if "bob" in cmdline:
                    found[pid] = "bob"
                elif "claude" in cmdline:
                    found[pid] = "claude"
                elif "codex" in cmdline:
                    found[pid] = "codex"
    except Exception:
        pass
    return found

def read_ppid(pid: int) -> int:
    """Parent pid from /proc/<pid>/stat (0 if unknown)."""
    try:
        with open(f"/proc/{pid}/stat", "r") as f:
            stat = f.read()
        return int(stat.rsplit(")", 1)[1].split()[1])
    except (OSError, ValueError, IndexError):
        return 0

def filter_unmonitored(active: Dict[int, str], monitored_pids: Set[int],
                       ppid_of: Callable[[int], int] = read_ppid) -> List[Dict]:
    """Pure filter: agent processes that are neither monitored nor a wrapper of one.

    A process is NOT reported if its pid is a monitored session pid, or it is an ancestor of a
    monitored session pid (the node wrapper that spawns the real bob process), or an ancestor of
    another detected agent process (wrapper of the same launch; only the leaf is reported).
    """
    def ancestors(pid: int) -> Set[int]:
        seen: Set[int] = set()
        cur = ppid_of(pid)
        while cur > 1 and cur not in seen and len(seen) < 32:
            seen.add(cur)
            cur = ppid_of(cur)
        return seen

    wrappers: Set[int] = set()
    for pid in set(monitored_pids) | set(active):
        wrappers |= ancestors(pid)

    return [{"pid": pid, "kind": kind} for pid, kind in active.items()
            if pid not in monitored_pids and pid not in wrappers]

def get_bob_active_tasks() -> Dict[int, str]:
    """Reads ~/.bob/db/bob.db to find PIDs and active task IDs of Bob instances holding task locks."""
    active_tasks: Dict[int, str] = {}
    db_path = os.path.expanduser("~/.bob/db/bob.db")
    if not os.path.exists(db_path):
        return active_tasks
    try:
        import sqlite3
        import time
        now_ms = int(time.time() * 1000)
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=0.5)
        try:
            cur = conn.cursor()
            cur.execute("SELECT id, locked_by, lock_lease_until FROM tasks WHERE locked_by IS NOT NULL;")
            for task_id, locked_by, lease_until in cur.fetchall():
                if lease_until is None or lease_until > now_ms:
                    for part in str(locked_by).split(":"):
                        if part.isdigit():
                            active_tasks[int(part)] = str(task_id)
        finally:
            conn.close()
    except Exception:
        pass
    return active_tasks

def get_bob_active_pids() -> Set[int]:
    """Reads ~/.bob/db/bob.db to find PIDs of Bob instances currently holding an active task lock."""
    return set(get_bob_active_tasks().keys())

def reconcile_liveness(registry: SessionRegistry) -> List[Dict]:
    """Cleans up dead sessions, discovers Claude sessions, reconciles Bob status, and returns unmonitored PIDs."""
    dead_sids = []
    registered_pids: Set[int] = set()

    for sid, s in registry.sessions.items():
        if not os.path.exists(f"/proc/{s.pid}"):
            dead_sids.append(sid)
        else:
            registered_pids.add(s.pid)

    for sid in dead_sids:
        registry.remove_session(sid)

    # Auto-discover Claude sessions from ~/.claude/sessions/*.json
    claude_sess_dir = os.path.expanduser("~/.claude/sessions")
    if os.path.exists(claude_sess_dir):
        for json_path in glob.glob(os.path.join(claude_sess_dir, "*.json")):
            try:
                with open(json_path, "r", encoding="utf-8") as f:
                    cdata = json.load(f)
                c_pid = cdata.get("pid")
                c_sid = cdata.get("sessionId")
                c_kind = cdata.get("kind", "interactive")
                c_cwd = cdata.get("cwd", os.getcwd())
                c_name = cdata.get("name") or os.path.basename(c_cwd)
                c_status = cdata.get("status", "idle")

                if c_pid and c_sid and os.path.exists(f"/proc/{c_pid}") and c_kind == "interactive":
                    registered_pids.add(c_pid)
                    # Reuse the row hooks/new-tab already made for this pid (it has the terminal info); only
                    # create a bare c_sid row when nothing else knows this process.
                    csess = next((s for s in registry.sessions.values() if s.pid == c_pid), None)
                    if csess is None:
                        csess = registry.get_or_create(
                            session_id=c_sid,
                            pid=c_pid,
                            agent_kind="claude",
                            cwd=c_cwd,
                            group=None,
                            kind="claude",
                            name=c_name,
                            name_locked=False,
                            resume_id=c_sid
                        )
                    else:
                        csess.agent_kind = "claude"
                        csess.kind = "claude"
                        csess.cwd = c_cwd
                        csess.resume_id = c_sid
                    # If no active hook waits, map status from registry file
                    if csess.total_waits_count() == 0:
                        if c_status == "busy":
                            csess.status = "WORKING"
                        elif c_status == "waiting":
                            csess.status = "WAITING"
                        elif c_status == "idle":
                            csess.status = "IDLE"
            except Exception:
                pass

    # Reconcile Bob sessions status with ~/.bob/db/bob.db task lock leases
    bob_active_tasks = get_bob_active_tasks()
    for s in registry.sessions.values():
        if s.agent_kind == "bob":
            matching_task_id = bob_active_tasks.get(s.pid)
            if not matching_task_id:
                for p, tid in bob_active_tasks.items():
                    if read_ppid(p) == s.pid:
                        matching_task_id = tid
                        break
            if matching_task_id:
                s.resume_id = matching_task_id
            if s.total_waits_count() == 0:
                if matching_task_id is not None:
                    s.status = "WORKING"
                else:
                    s.status = "IDLE"

    return filter_unmonitored(find_active_agent_pids(), registered_pids)
