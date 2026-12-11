# -*- coding: utf-8 -*-
"""Agent Attention Hub — Auto-Approve & Sound Policy Manager.

Manages scoped auto-approve rules and sound alert preferences.
Writes atomically to policy.json with mode 0600.
"""
import os
import time
import json
import math
from typing import Optional, List, Dict, Callable
from hub import config

def format_auto(active: bool, remaining: int) -> str:
    """Pure, shared by tray and HUD: 'Auto OFF' | 'Auto ON 7h12m' | 'Auto ON 42m' | 'Auto ON 20s' | 'Auto ON (no expiry)'.

    remaining: seconds left; <0 = no expiry. Never blank.
    """
    if not active:
        return "Auto OFF"
    if remaining < 0:
        return "Auto ON (no expiry)"
    if remaining < 60:
        return f"Auto ON {max(1, remaining)}s"
    minutes = (remaining + 59) // 60
    if minutes < 60:
        return f"Auto ON {minutes}m"
    return f"Auto ON {minutes // 60}h{minutes % 60:02d}m"

class PolicyManager:
    def __init__(self):
        # Called after every set_auto_approve(); the StateMachine uses it to (re)schedule the expiry timer.
        self.on_auto_changed: Optional[Callable[[], None]] = None
        self.policy: Dict = {
            "enabled": False,
            "mode": "guarded",
            "expires_at": 0,
            "scope": "global",
            "target": None,
            "sound_enabled": True,
            "allow_tools": ["execute_command", "Bash", "Write", "Edit"],
            "audit_log": []
        }
        self.load_from_disk()

    def set_auto_approve(self, enabled: bool, duration_seconds: int = config.AUTO_APPROVE_DEFAULT_SECONDS,
                         scope: str = "global", target: Optional[str] = None):
        self.policy["enabled"] = enabled
        self.policy["scope"] = scope
        self.policy["target"] = target
        if enabled:
            self.policy["expires_at"] = (time.time() + duration_seconds) if duration_seconds > 0 else 0
        else:
            self.policy["expires_at"] = 0
        self.save_to_disk()
        if self.on_auto_changed:
            self.on_auto_changed()

    def set_sound_enabled(self, enabled: bool):
        self.policy["sound_enabled"] = enabled
        self.save_to_disk()

    def is_sound_enabled(self) -> bool:
        return self.policy.get("sound_enabled", True)

    def is_active(self) -> bool:
        if not self.policy.get("enabled", False):
            return False
        exp = self.policy.get("expires_at", 0)
        if exp > 0 and time.time() >= exp:
            self.policy["enabled"] = False
            self.save_to_disk()
            return False
        return True

    def get_time_remaining(self) -> int:
        if not self.is_active():
            return 0
        exp = self.policy.get("expires_at", 0)
        return max(1, math.ceil(exp - time.time())) if exp > 0 else -1 # -1 = indefinite

    def record_audit(self, session_id: str, tool_name: str, summary: str):
        entry = {
            "ts": time.time(),
            "session_id": session_id,
            "tool": tool_name,
            "summary": (summary or "")[:120]
        }
        log = self.policy.setdefault("audit_log", [])
        log.append(entry)
        if len(log) > 100:
            log.pop(0)
        self.save_to_disk()

    def get_audit_log(self) -> List[Dict]:
        return list(self.policy.get("audit_log", []))

    def save_to_disk(self):
        try:
            tmp_path = config.POLICY_PATH + ".tmp"
            fd = os.open(tmp_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with open(fd, "w", encoding="utf-8") as f:
                json.dump(self.policy, f, indent=2)
            os.replace(tmp_path, config.POLICY_PATH)
        except Exception as e:
            print(f"[Policy] Error saving policy: {e}")

    def load_from_disk(self):
        if not os.path.exists(config.POLICY_PATH):
            self.save_to_disk()
            return
        try:
            with open(config.POLICY_PATH, "r", encoding="utf-8") as f:
                d = json.load(f)
                self.policy.update(d)
        except Exception:
            self.save_to_disk()
