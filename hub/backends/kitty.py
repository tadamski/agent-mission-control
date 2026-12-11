# -*- coding: utf-8 -*-
"""Agent Attention Hub — Kitty Terminal Backend Driver.

Controls Kitty terminal instances via local Unix domain socket (mode 0600).
Supports exact window/tab jumping using KITTY_WINDOW_ID (inherited from environment) or PID.
"""
import os
import subprocess
from typing import Any, Optional
from hub.registry import RegisteredSession
from .base import TerminalBackend

class KittyBackend(TerminalBackend):
    name = "kitty"
    exact_tab = True
    requires_activation_context = False

    def __init__(self, sock_path: Optional[str] = None):
        runtime_dir = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        self.sock_path = sock_path or os.path.join(os.environ.get("AGENT_HUB_DIR") or os.path.join(runtime_dir, "agent-hub"), "kitty.sock")

    def locate(self, session: RegisteredSession) -> Any:
        # Prefer exact KITTY_WINDOW_ID reported by hook shim, fallback to pid
        return getattr(session, "kitty_window_id", None) or session.pid

    def focus(self, handle: Any, session: RegisteredSession, ctx: Optional[Any] = None) -> bool:
        if not handle:
            return False
        try:
            if isinstance(handle, int) and getattr(session, "kitty_window_id", None) == handle:
                match_arg = f"id:{handle}"
            else:
                match_arg = f"pid:{handle}"

            res = subprocess.run([
                "kitty", "@",
                "--to", f"unix:{self.sock_path}",
                "focus-window", "--match", match_arg
            ], capture_output=True, timeout=2)
            if res.returncode == 0:
                print(f"[KittyBackend] Successfully focused window matching {match_arg}")
                return True
            else:
                print(f"[KittyBackend] focus-window returned {res.returncode}: {res.stderr.decode('utf-8', errors='replace')}")
                return False
        except Exception as e:
            print(f"[KittyBackend] Error focusing Kitty window: {e}")
            return False
