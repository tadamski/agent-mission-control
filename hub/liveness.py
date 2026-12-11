# -*- coding: utf-8 -*-
"""Agent Attention Hub — Process Liveness & Session Reconciler.

Polls /proc to verify active agent sessions, reads ~/.claude/sessions/*.json
to auto-discover running Claude sessions, and detects unmonitored sessions.
"""
import os
import glob
import json
import subprocess
from typing import Set, List, Dict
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

def reconcile_liveness(registry: SessionRegistry) -> List[Dict]:
    """Cleans up dead sessions, discovers Claude sessions, and returns unmonitored PIDs."""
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
                    # Get or create session in registry
                    csess = registry.get_or_create(
                        session_id=c_sid,
                        pid=c_pid,
                        agent_kind="claude",
                        cwd=c_cwd,
                        group=None,
                        kind="agent"
                    )
                    csess.name = c_name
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

    active_pids = find_active_agent_pids()
    unmonitored = []
    for pid, kind in active_pids.items():
        if pid not in registered_pids:
            unmonitored.append({"pid": pid, "kind": kind})

    return unmonitored
