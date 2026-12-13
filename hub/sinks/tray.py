# -*- coding: utf-8 -*-
"""Agent Attention Hub — AppIndicator3 Top-Bar Tray.

Uses libappindicator (AppIndicator3) for GNOME / StatusNotifierItem compatibility.
Updates live badge text via ind.set_label(...) on state changes, and populates
active agent sessions dynamically into the dropdown menu for 1-click jump.
"""
import os
import subprocess
from typing import Callable, Optional, Dict

from hub import config
from hub.policy import format_auto

try:
    import gi
    gi.require_version("Gtk", "3.0")
    gi.require_version("AppIndicator3", "0.1")
    from gi.repository import Gtk, AppIndicator3
    APPINDICATOR_AVAILABLE = True
except Exception as e:
    APPINDICATOR_AVAILABLE = False
    print(f"[Tray] AppIndicator3 not available: {e}")

class TrayManager:
    def __init__(self, on_jump: Optional[Callable[[str], None]] = None,
                 on_toggle_auto: Optional[Callable[[bool], None]] = None,
                 on_toggle_sound: Optional[Callable[[bool], None]] = None,
                 on_open_mch: Optional[Callable[[], None]] = None):
        self.on_jump = on_jump
        self.on_toggle_auto = on_toggle_auto
        self.on_toggle_sound = on_toggle_sound
        self.on_open_mch = on_open_mch or self._default_open_mch
        self.indicator = None
        self.menu = None

        if APPINDICATOR_AVAILABLE:
            self._setup_indicator()

    def _default_open_mch(self):
        mch_bin = os.path.expanduser("~/.local/bin/mch")
        if not os.path.exists(mch_bin):
            mch_bin = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), "ctl", "mch")
        subprocess.Popen([mch_bin], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _setup_indicator(self):
        try:
            Gtk.init_check(None)
            hicolor_path = os.path.expanduser("~/.local/share/icons/hicolor")
            self.indicator = AppIndicator3.Indicator.new_with_path(
                "io.github.tadamski.AgentMissionControl",
                "io.github.tadamski.AgentMissionControl-symbolic",
                AppIndicator3.IndicatorCategory.APPLICATION_STATUS,
                hicolor_path
            )
            self.indicator.set_status(AppIndicator3.IndicatorStatus.ACTIVE)
            self.indicator.set_label("Auto-Approve OFF", "io.github.tadamski.AgentMissionControl")

            self.menu = Gtk.Menu()
            self._rebuild_menu({})
            self.indicator.set_menu(self.menu)
            print("[Tray] AppIndicator3 tray indicator initialized successfully.")
        except Exception as e:
            print(f"[Tray] Error initializing AppIndicator3: {e}")

    def _rebuild_menu(self, sessions_dict: Dict, auto_active: bool = False,
                      time_remaining: int = 0, sound_enabled: bool = True):
        if not self.menu:
            return

        # Clear existing menu items
        for child in self.menu.get_children():
            self.menu.remove(child)

        # Header item: Open Mission Control HUD
        item_open = Gtk.MenuItem(label="🚀 Open Mission Control (<Super>a)")
        item_open.connect("activate", lambda _: self.on_open_mch())
        self.menu.append(item_open)

        self.menu.append(Gtk.SeparatorMenuItem())

        # Section: Active Sessions
        if sessions_dict:
            for sid, s in sessions_dict.items():
                agent_kind = s.agent_kind if hasattr(s, "agent_kind") else s.get("agent_kind", "agent")
                name = s.name if hasattr(s, "name") else s.get("name", sid)
                st = s.status if hasattr(s, "status") else s.get("status", "WORKING")
                w_cnt = s.total_waits_count() if hasattr(s, "total_waits_count") else len(s.get("outstanding_waits", {}))

                if w_cnt > 0 or st == "WAITING":
                    icon_prefix = "⛔"
                    status_desc = "Attention Required"
                elif st in ("TURN_DONE", "IDLE"):
                    icon_prefix = "✓"
                    status_desc = "Done"
                else:
                    icon_prefix = "◐"
                    status_desc = "Working"

                kind_lower = str(agent_kind or "").lower()
                if "bob" in kind_lower:
                    kind_badge = "🤖 Bob"
                elif "claude" in kind_lower or "anthropic" in kind_lower:
                    kind_badge = "✳️ Claude"
                else:
                    kind_badge = "💻 Shell"

                label_text = f"{icon_prefix} {kind_badge}: {name}  ({status_desc})"
                item_session = Gtk.MenuItem(label=label_text)
                item_session.connect("activate", lambda _, target_sid=sid: self.on_jump(target_sid) if self.on_jump else None)
                self.menu.append(item_session)
        else:
            item_none = Gtk.MenuItem(label="(No active agent sessions)")
            item_none.set_sensitive(False)
            self.menu.append(item_none)

        self.menu.append(Gtk.SeparatorMenuItem())

        # Policy Controls
        auto_label = f"⚡ {format_auto(auto_active, time_remaining)} (click to {'disarm' if auto_active else f'arm {config.AUTO_APPROVE_DEFAULT_SECONDS // 3600}h'})"
        item_auto = Gtk.MenuItem(label=auto_label)
        item_auto.connect("activate", lambda _: self.on_toggle_auto(not auto_active) if self.on_toggle_auto else None)
        self.menu.append(item_auto)

        sound_label = f"🔔 Sound Alerts: {'ON' if sound_enabled else 'MUTED 🔇'}"
        item_sound = Gtk.MenuItem(label=sound_label)
        item_sound.connect("activate", lambda _: self.on_toggle_sound(not sound_enabled) if self.on_toggle_sound else None)
        self.menu.append(item_sound)

        self.menu.show_all()

    def update_badge(self, sessions_dict: Dict, auto_active: bool = False,
                      time_remaining: int = 0, sound_enabled: bool = True):
        if not self.indicator:
            return

        waiting_count = 0
        working_count = 0
        done_count = 0

        for s in sessions_dict.values():
            w_cnt = s.total_waits_count() if hasattr(s, "total_waits_count") else len(s.get("outstanding_waits", {}))
            st = s.status if hasattr(s, "status") else s.get("status", "")
            if w_cnt > 0 or st == "WAITING":
                waiting_count += 1
            elif st == "WORKING":
                working_count += 1
            elif st in ("TURN_DONE", "IDLE"):
                done_count += 1

        parts = []
        if waiting_count > 0:
            parts.append(f"{waiting_count} ⛔")
        if working_count > 0:
            parts.append(f"{working_count} ◐")
        if done_count > 0:
            parts.append(f"{done_count} ✓")
        if not sound_enabled:
            parts.append("🔇")
        parts.append(format_auto(auto_active, time_remaining))  # always present, never only an icon

        label_str = " · ".join(parts)

        if waiting_count > 0:
            target_icon = "io.github.tadamski.AgentMissionControl-attention-symbolic"
            icon_desc = "Agent Mission Control: Attention Required"
        elif working_count > 0:
            target_icon = "io.github.tadamski.AgentMissionControl-busy-symbolic"
            icon_desc = "Agent Mission Control: Working"
        else:
            target_icon = "io.github.tadamski.AgentMissionControl-symbolic"
            icon_desc = "Agent Mission Control: Idle"

        try:
            self.indicator.set_icon_full(target_icon, icon_desc)
            self.indicator.set_label(label_str, "io.github.tadamski.AgentMissionControl")
            self._rebuild_menu(sessions_dict, auto_active, time_remaining, sound_enabled)
        except Exception as e:
            print(f"[Tray] Error updating tray: {e}")
