# -*- coding: utf-8 -*-
"""Agent Attention Hub — HUD State Synchronization & Hub Client.

Monitors registry.json and policy.json using GLib/Gio directory monitoring (WATCH_MOVES).
Sends control datagrams to hub.sock so the daemon remains the sole policy writer.
"""
import os
import math
import json
import time
import socket
from typing import Dict, Any, Callable, Optional

import gi
gi.require_version("Gio", "2.0")
gi.require_version("GLib", "2.0")
from gi.repository import Gio, GLib

XDG_RUNTIME_DIR = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
HUB_RUNTIME_DIR = os.environ.get("AGENT_HUB_DIR") or os.path.join(XDG_RUNTIME_DIR, "agent-hub")
REGISTRY_PATH = os.path.join(HUB_RUNTIME_DIR, "registry.json")
POLICY_PATH = os.path.join(HUB_RUNTIME_DIR, "policy.json")
SOCKET_PATH = os.path.join(HUB_RUNTIME_DIR, "hub.sock")

def auto_state(policy: dict, now: float) -> tuple:
    """Pure: (active, seconds_left) as the hook would judge it. seconds_left: -1 = indefinite, 0 = inactive."""
    exp = float(policy.get("expires_at", 0) or 0)
    if not policy.get("enabled", False) or (exp != 0 and now >= exp):
        return (False, 0)
    return (True, -1) if exp == 0 else (True, math.ceil(exp - now))

def auto_caption(policy: dict, now: float) -> str:
    """Pure: 'ON · 12 min left' | 'ON · 20 s left' | 'ON · indefinite' | 'OFF · expired' | 'OFF'."""
    active, left = auto_state(policy, now)
    if active:
        if left < 0:
            return "ON · indefinite"
        return f"ON · {left} s left" if left < 60 else f"ON · {(left + 59) // 60} min left"
    exp = float(policy.get("expires_at", 0) or 0)
    return "OFF · expired" if exp != 0 and now >= exp else "OFF"

class HudStateClient:
    def __init__(self, on_change: Optional[Callable[[], None]] = None):
        self.on_change = on_change
        self.sessions: Dict[str, Any] = {}
        self.policy: Dict[str, Any] = {}
        self.monitor: Optional[Gio.FileMonitor] = None
        self._reload_all()
        self._setup_monitor()

    def _load_json(self, path: str) -> dict:
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                pass
        return {}

    def _reload_all(self):
        reg = self._load_json(REGISTRY_PATH)
        self.sessions = reg.get("sessions", {})
        self.policy = self._load_json(POLICY_PATH)

    def _setup_monitor(self):
        os.makedirs(HUB_RUNTIME_DIR, mode=0o700, exist_ok=True)
        gfile = Gio.File.new_for_path(HUB_RUNTIME_DIR)
        try:
            self.monitor = gfile.monitor_directory(Gio.FileMonitorFlags.WATCH_MOVES, None)
            self.monitor.connect("changed", self._on_dir_changed)
        except Exception as e:
            print(f"[HudState] Could not setup file monitor: {e}")

    def _on_dir_changed(self, monitor, file, other_file, event_type):
        basename = file.get_basename()
        if basename in ("registry.json", "policy.json", "registry.json.tmp", "policy.json.tmp"):
            # Schedule idle reload on main loop to allow file replace to settle
            GLib.idle_add(self._trigger_reload)

    def _trigger_reload(self):
        self._reload_all()
        if self.on_change:
            self.on_change()
        return False

    def send_control(self, action: str, **kwargs):
        """Sends a control datagram to hub.sock (mode 0600)."""
        payload = {
            "schema_version": 2,
            "ts": time.time(),
            "event": {
                "type": "control",
                "action": action,
                **kwargs
            }
        }
        try:
            sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            sock.setblocking(False)
            data = json.dumps(payload).encode("utf-8")
            sock.sendto(data, SOCKET_PATH)
            sock.close()
        except Exception as e:
            print(f"[HudState] Error sending control datagram: {e}")

    def set_auto_approve(self, enabled: bool, duration_seconds: int = 1800):
        self.send_control("set_auto", enabled=enabled, duration=duration_seconds)

    def set_sound_enabled(self, enabled: bool):
        self.send_control("set_sound", enabled=enabled)
