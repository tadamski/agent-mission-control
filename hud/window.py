# -*- coding: utf-8 -*-
"""Agent Attention Hub — Mission Control HUD Window (GTK4 / Libadwaita).

Renders categorized session cards (Attention Required, Working, Done/Idle),
manages auto-approval / sound policies, and invokes pluggable terminal focus with GDK launch context.
"""
import os
import time
from typing import Dict, Any, List

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
from gi.repository import Gtk, Adw, Gdk, GLib

from hub import config as hub_config
from hub.backends import get_backend
from hub.registry import is_tab_uuid
from hub.registry import RegisteredSession
from .state import HudStateClient, auto_state, auto_caption

DURATION_OPTIONS = [
    ("15m", 15 * 60, "15 min"),
    ("30m", 30 * 60, "30 min"),
    ("1h", 60 * 60, "1 hour"),
    ("8h", 8 * 60 * 60, "8 hours"),
    ("inf", 0, "Until disarmed"),
]
DEFAULT_DURATION_INDEX = next(i for i, d in enumerate(DURATION_OPTIONS) if d[1] == hub_config.AUTO_APPROVE_DEFAULT_SECONDS)

NO_JUMP_REASON = "Tab not identified yet: it is recognised after a command finishes in it while its window is in the background"

class HudWindow(Adw.ApplicationWindow):
    def __init__(self, app, state_client: HudStateClient):
        super().__init__(application=app, title="Agent Mission Control")
        self.state_client = state_client
        self.backend = get_backend()
        self.set_default_size(720, 600)

        # Setup Toast Overlay
        self.toast_overlay = Adw.ToastOverlay()
        self.set_content(self.toast_overlay)

        # Main Layout Box
        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.toast_overlay.set_child(main_box)

        # Header Bar
        self.header_bar = Adw.HeaderBar()
        main_box.append(self.header_bar)

        self._build_header_controls()

        # Scrolled Content Area
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_vexpand(True)
        scrolled.set_hexpand(True)
        main_box.append(scrolled)

        self.cards_container = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        self.cards_container.set_margin_top(18)
        self.cards_container.set_margin_bottom(18)
        self.cards_container.set_margin_start(18)
        self.cards_container.set_margin_end(18)
        scrolled.set_child(self.cards_container)

        # Setup Ctrl+N Shortcut
        shortcut_ctrl = Gtk.ShortcutController()
        trigger = Gtk.ShortcutTrigger.parse_string("<Control>n")
        action = Gtk.CallbackAction.new(lambda w, a: (self._on_new_session_clicked(None), True)[1])
        shortcut_ctrl.add_shortcut(Gtk.Shortcut.new(trigger, action))
        self.add_controller(shortcut_ctrl)

        # Subscribe to state changes
        self.state_client.on_change = self.refresh_ui
        self.refresh_ui()
        self._auto_tick_id = GLib.timeout_add_seconds(5, self._on_auto_tick)
        self.connect("destroy", lambda w: GLib.source_remove(self._auto_tick_id))

    def _build_header_controls(self):
        # [+ New Session] Button
        self.new_btn = Gtk.Button()
        new_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        new_icon = Gtk.Image.new_from_icon_name("list-add-symbolic")
        new_label = Gtk.Label(label="New Session")
        new_box.append(new_icon)
        new_box.append(new_label)
        self.new_btn.set_child(new_box)
        self.new_btn.set_tooltip_text("Start a new Bob agent in ~tomek (Ctrl+N)")
        self.new_btn.add_css_class("suggested-action")
        self.new_btn.connect("clicked", self._on_new_session_clicked)
        self.header_bar.pack_start(self.new_btn)

        # Sound Toggle Button
        self.sound_btn = Gtk.Button()
        self.sound_btn.set_tooltip_text("Toggle Audio Notifications")
        self.sound_btn.connect("clicked", self._on_sound_toggled)
        self.header_bar.pack_start(self.sound_btn)

        # Auto-Approve Box
        auto_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        auto_box.set_valign(Gtk.Align.CENTER)

        self.auto_switch = Gtk.Switch()
        self._syncing_auto = False
        self.auto_switch.connect("state-set", self._on_auto_switch_changed)
        auto_box.append(self.auto_switch)

        self.auto_caption = Gtk.Label(label="Auto OFF")
        self.auto_caption.add_css_class("heading")
        auto_box.append(self.auto_caption)

        # Duration Dropdown
        dropdown_strings = [d[2] for d in DURATION_OPTIONS]
        string_list = Gtk.StringList.new(dropdown_strings)
        self.duration_dropdown = Gtk.DropDown.new(string_list, None)
        self.duration_dropdown.set_selected(DEFAULT_DURATION_INDEX)  # default 8h
        self.duration_dropdown.connect("notify::selected", self._on_duration_changed)
        auto_box.append(self.duration_dropdown)

        self.header_bar.pack_end(auto_box)

    def _on_new_session_clicked(self, btn):
        dlg = Adw.AlertDialog(
            heading="Start New Bob Session",
            body="Enter a distinctive name for this session (starts in ~/home/tomek):"
        )
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("start", "Start Agent")
        dlg.set_response_appearance("start", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("start")
        dlg.set_close_response("cancel")

        entry = Gtk.Entry()
        entry.set_placeholder_text("e.g. wildfly-auth or spike-http")
        entry.set_margin_top(12)
        entry.set_margin_bottom(12)
        entry.set_activates_default(True)
        dlg.set_extra_child(entry)

        def on_response(dialog, response_id):
            if response_id == "start":
                name = entry.get_text().strip()
                if not name:
                    name = f"bob-{time.strftime('%m%d-%H%M')}"
                from ctl.agent_launch_impl import launch_session
                win_id = launch_session(name=name, agent="bob", cwd=os.path.expanduser("~"))
                if not getattr(win_id, "hub_ok", True):
                    self.show_toast(f"Launched '{name}' but the hub is not reachable: it will NOT appear in HUD/tray")
                elif win_id:
                    self.show_toast(f"Started session '{name}' in dedicated window")
                else:
                    self.show_toast(f"Launched session '{name}'")

        dlg.connect("response", on_response)
        dlg.present(self)

    def _on_sound_toggled(self, btn):
        curr_sound = self.state_client.policy.get("sound_enabled", True)
        new_sound = not curr_sound
        self.state_client.set_sound_enabled(new_sound)
        self.show_toast(f"Sound alerts: {'Enabled 🔔' if new_sound else 'Muted 🔇'}")

    def _on_auto_switch_changed(self, switch, state):
        if self._syncing_auto:  # programmatic update from policy.json: never echo a control datagram
            return False
        duration_idx = self.duration_dropdown.get_selected()
        duration_secs = DURATION_OPTIONS[duration_idx][1] if state else 0
        self.state_client.set_auto_approve(state, duration_seconds=duration_secs)
        status_txt = f"Auto-approve enabled ({DURATION_OPTIONS[duration_idx][2]})" if state else "Auto-approve disabled"
        self.show_toast(status_txt)
        return False

    def _on_duration_changed(self, dropdown, param):
        if self.auto_switch.get_active():
            duration_idx = dropdown.get_selected()
            duration_secs = DURATION_OPTIONS[duration_idx][1]
            self.state_client.set_auto_approve(True, duration_seconds=duration_secs)
            self.show_toast(f"Auto-approve duration: {DURATION_OPTIONS[duration_idx][2]}")

    def show_toast(self, message: str):
        toast = Adw.Toast.new(message)
        toast.set_timeout(3)
        self.toast_overlay.add_toast(toast)

    def _update_auto_ui(self):
        # Switch + caption derive from expires_at, exactly as the hook judges it (never from `enabled` alone)
        pol = self.state_client.policy
        now = time.time()
        auto_on, _ = auto_state(pol, now)
        if self.auto_switch.get_active() != auto_on:
            self._syncing_auto = True
            try:
                self.auto_switch.set_active(auto_on)
            finally:
                self._syncing_auto = False
        self.auto_caption.set_text(auto_caption(pol, now))

    def _on_auto_tick(self):
        self._update_auto_ui()
        return GLib.SOURCE_CONTINUE

    def refresh_ui(self):
        # Update Header controls state from policy
        pol = self.state_client.policy
        sound_on = pol.get("sound_enabled", True)
        self.sound_btn.set_icon_name("audio-volume-high-symbolic" if sound_on else "audio-volume-muted-symbolic")

        self._update_auto_ui()

        # Clear existing cards
        while child := self.cards_container.get_first_child():
            self.cards_container.remove(child)

        sessions_dict = self.state_client.sessions
        if not sessions_dict:
            empty_page = Adw.StatusPage()
            empty_page.set_icon_name("utilities-terminal-symbolic")
            empty_page.set_title("No Active Sessions")
            empty_page.set_description("Start a Bob or Claude agent in any terminal to monitor it here.")
            self.cards_container.append(empty_page)
            return

        # Categorize sessions
        waiting_sessions = []
        working_sessions = []
        done_sessions = []

        for sid, s in sessions_dict.items():
            waits_count = sum(len(v) for v in s.get("outstanding_waits", {}).values())
            status = s.get("status", "WORKING")
            if status == "WAITING" or waits_count > 0:
                waiting_sessions.append(s)
            elif status in ("TURN_DONE", "IDLE"):
                done_sessions.append(s)
            else:
                working_sessions.append(s)

        # Render Sections
        if waiting_sessions:
            grp = Adw.PreferencesGroup(title=f"Attention Required ({len(waiting_sessions)})")
            grp.set_description("Agents waiting for permission or input")
            for s in waiting_sessions:
                grp.add(self._create_session_row(s, category="waiting"))
            self.cards_container.append(grp)

        if working_sessions:
            grp = Adw.PreferencesGroup(title=f"Working ({len(working_sessions)})")
            grp.set_description("Agents executing tool batches or thinking")
            for s in working_sessions:
                grp.add(self._create_session_row(s, category="working"))
            self.cards_container.append(grp)

        if done_sessions:
            grp = Adw.PreferencesGroup(title=f"Done / Idle ({len(done_sessions)})")
            grp.set_description("Completed turns or waiting for new prompt")
            for s in done_sessions:
                grp.add(self._create_session_row(s, category="done"))
            self.cards_container.append(grp)

    def _create_session_row(self, sdata: dict, category: str) -> Adw.ActionRow:
        row = Adw.ActionRow()
        row.set_use_markup(False)  # subtitles carry the user's command text
        agent_kind = sdata.get("agent_kind") or sdata.get("kind", "agent")
        name = sdata.get("name") or sdata.get("id", "agent")
        cwd = sdata.get("cwd", "")

        # Distinctive session name as the prominent card title
        row.set_title(f"[{agent_kind.upper()}] {name}")

        # Extract subtitle / summary with clean folder information
        summary = ""
        waits = sdata.get("outstanding_waits", {})
        for k, items in waits.items():
            for item in items:
                wtype = item.get("wait_type", "action")
                wsum = item.get("summary", "")
                summary = f"⚠️ [{wtype.upper()}] {wsum}"
                break
            if summary:
                break

        folder_str = f"📁 {cwd}" if cwd else ""
        if summary:
            row.set_subtitle(f"{summary}  ·  {folder_str}" if folder_str else summary)
        else:
            if category == "working":
                row.set_subtitle(f"Working in {folder_str}" if folder_str else "Executing tasks...")
            elif category == "done":
                row.set_subtitle(f"Turn completed in {folder_str}" if folder_str else "Turn completed")

        # Action Button: Jump to Console
        jump_btn = Gtk.Button(label="Jump to Console →")
        jump_btn.set_valign(Gtk.Align.CENTER)
        if category == "waiting":
            jump_btn.add_css_class("suggested-action")
            row.add_css_class("accent")
        else:
            jump_btn.add_css_class("flat")

        # Only offer a jump that can land in the right place; otherwise say why not.
        if sdata.get("x11_win_id") or is_tab_uuid(sdata.get("ptyxis_tab")):
            jump_btn.connect("clicked", lambda btn, s=sdata: self._on_jump_clicked(btn, s))
            row.set_activatable(True)
            row.connect("activated", lambda r, s=sdata: self._on_jump_clicked(r, s))
        else:
            jump_btn.set_sensitive(False)
            jump_btn.set_label("Jump unavailable")
            jump_btn.set_tooltip_text(NO_JUMP_REASON)
            sub = row.get_subtitle() or ""
            row.set_subtitle(f"{sub}\n{NO_JUMP_REASON}" if sub else NO_JUMP_REASON)

        row.add_suffix(jump_btn)
        return row

    def _on_jump_clicked(self, widget, sdata: dict):
        display = Gdk.Display.get_default()
        ctx = display.get_app_launch_context() if display else None

        # Create session object for backend
        session = RegisteredSession(
            id=sdata.get("id", ""),
            pid=int(sdata.get("pid", 0)),
            kind=sdata.get("kind", "agent"),
            agent_kind=sdata.get("agent_kind"),
            group=sdata.get("group"),
            name=sdata.get("name", ""),
            cwd=sdata.get("cwd", ""),
            tty=sdata.get("tty"),
            ptyxis_tab=sdata.get("ptyxis_tab"),
            scope=sdata.get("scope"),
            kitty_window_id=sdata.get("kitty_window_id"),
            x11_win_id=sdata.get("x11_win_id"),
            status=sdata.get("status", "WORKING"),
            last_event_ts=float(sdata.get("last_event_ts", 0.0)),
            outstanding_waits=sdata.get("outstanding_waits", {})
        )

        from hub.jump import jump_to_session
        success = jump_to_session(session, ctx=ctx)
        if success:
            self.show_toast(f"Focused session {session.name}")
        else:
            self.show_toast(f"Failed to focus session {session.name}")
