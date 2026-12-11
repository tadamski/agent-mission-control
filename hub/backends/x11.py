# -*- coding: utf-8 -*-
"""Agent Attention Hub — X11 (XWayland) Terminal Backend Driver.

Manages window-per-session terminal instances (Ptyxis under GDK_BACKEND=x11, Alacritty, etc.).
Raises exact agent windows via `xdotool windowactivate <win_id>` with zero Wayland race conditions.
"""
import os
import subprocess
from typing import Any, Optional, List
from hub.registry import RegisteredSession
from .base import TerminalBackend

def get_process_tree_pids(pid: int) -> List[int]:
    """Traverses up process tree to return [pid, ppid, pppid, ...] up to init."""
    pids = []
    curr = pid
    while curr > 1 and len(pids) < 10:
        pids.append(curr)
        try:
            with open(f"/proc/{curr}/stat", "r") as f:
                stat = f.read().split()
                # 4th field is PPID (index 3)
                curr = int(stat[3])
        except Exception:
            break
    return pids

class X11Backend(TerminalBackend):
    name = "x11"
    exact_tab = True  # Window-per-session: exact window IS exact session
    requires_activation_context = False

    def locate(self, session: RegisteredSession) -> Optional[int]:
        # 1. Direct window ID reported by launcher/shim environment
        direct_id = getattr(session, "x11_win_id", None)
        if direct_id and direct_id > 0:
            return direct_id

        # 2. Search by deterministic window title: agent:<name> or agent:<session_id>
        for title_pattern in (f"^agent:{session.name}$", f"agent:{session.name}", f"^agent:{session.id}$"):
            try:
                res = subprocess.run(
                    ["xdotool", "search", "--name", title_pattern],
                    capture_output=True, text=True, timeout=2
                )
                if res.returncode == 0 and res.stdout.strip():
                    lines = res.stdout.strip().split()
                    if lines:
                        return int(lines[-1])
            except Exception:
                pass

        # 3. Search by process tree (agent PID or parent terminal PID)
        for p in get_process_tree_pids(session.pid):
            try:
                res = subprocess.run(
                    ["xdotool", "search", "--pid", str(p)],
                    capture_output=True, text=True, timeout=2
                )
                if res.returncode == 0 and res.stdout.strip():
                    lines = res.stdout.strip().split()
                    if lines:
                        return int(lines[-1])
            except Exception:
                pass

        return None

    def focus(self, handle: Any, session: RegisteredSession, ctx: Optional[Any] = None) -> bool:
        if not handle:
            handle = self.locate(session)

        if not handle:
            print(f"[X11Backend] Could not locate X11 window for session {session.id} (name: {session.name}, PID: {session.pid})")
            return False

        win_id = int(handle)
        try:
            res = subprocess.run(
                ["xdotool", "windowactivate", str(win_id)],
                capture_output=True, timeout=2
            )
            if res.returncode == 0:
                print(f"[X11Backend] Successfully activated window {win_id} for session {session.id}")
                return True
            else:
                print(f"[X11Backend] xdotool windowactivate returned {res.returncode}: {res.stderr.decode('utf-8', errors='replace')}")
                return False
        except Exception as e:
            print(f"[X11Backend] Error activating window {win_id}: {e}")
            return False
