# -*- coding: utf-8 -*-
"""Agent Attention Hub — Mission Control HUD Window (GTK4 / Libadwaita).

Freeform 2D Spatial Canvas with draggable session cards, persistent coordinates,
live state styling, and 1-click native tab jumping.
"""
import os
import time
import math
from typing import Dict, Any, List, Optional, Tuple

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
from .canvas_store import CanvasStore, CARD_WIDTH, CARD_HEIGHT, CARD_MARGIN_X, CARD_MARGIN_Y

DURATION_OPTIONS = [
    ("15m", 15 * 60, "15 min"),
    ("30m", 30 * 60, "30 min"),
    ("1h", 60 * 60, "1 hour"),
    ("8h", 8 * 60 * 60, "8 hours"),
    ("inf", 0, "Until disarmed"),
]
DEFAULT_DURATION_INDEX = next(i for i, d in enumerate(DURATION_OPTIONS) if d[1] == hub_config.AUTO_APPROVE_DEFAULT_SECONDS)

NO_JUMP_REASON = "Tab not identified yet: it is recognised after a command finishes in it while its window is in the background"

class SpatialCardWidget(Gtk.Box):
    def __init__(self, session_name: str, sdata: dict, on_jump_cb, on_rename_cb):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        self.session_name = session_name
        self.sdata = sdata
        self.on_jump_cb = on_jump_cb
        self.on_rename_cb = on_rename_cb

        self.set_size_request(CARD_WIDTH, CARD_HEIGHT)
        self.add_css_class("spatial-card")

        self._current_x = 0
        self._current_y = 0

        self._build_ui()
        self.update_data(sdata)

    def _build_ui(self):
        # Header Row
        header_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.append(header_box)

        # State Indicator
        self.indicator_bin = Gtk.Box()
        self.indicator_bin.set_can_target(False)
        header_box.append(self.indicator_bin)

        # Session Name Label
        self.title_label = Gtk.Label()
        self.title_label.set_halign(Gtk.Align.START)
        self.title_label.set_hexpand(True)
        self.title_label.set_ellipsize(3) # PANGO_ELLIPSIZE_END
        self.title_label.add_css_class("heading")
        self.title_label.set_can_target(False)
        header_box.append(self.title_label)

        # Agent Kind Badge
        self.kind_label = Gtk.Label()
        self.kind_label.add_css_class("dim-caption")
        self.kind_label.set_can_target(False)
        header_box.append(self.kind_label)

        # Rename Button
        self.rename_btn = Gtk.Button.new_from_icon_name("document-edit-symbolic")
        self.rename_btn.add_css_class("flat")
        self.rename_btn.set_tooltip_text("Rename session")
        self.rename_btn.connect("clicked", lambda b: self.on_rename_cb(b, self.sdata))
        header_box.append(self.rename_btn)

        # Summary / Status Subtitle
        self.summary_label = Gtk.Label()
        self.summary_label.set_halign(Gtk.Align.START)
        self.summary_label.set_valign(Gtk.Align.START)
        self.summary_label.set_vexpand(True)
        self.summary_label.set_wrap(True)
        self.summary_label.set_max_width_chars(32)
        self.summary_label.set_lines(2)
        self.summary_label.set_ellipsize(3)
        self.summary_label.add_css_class("dim-caption")
        self.summary_label.set_can_target(False)
        self.append(self.summary_label)

        # Bottom Row
        bottom_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        bottom_box.set_valign(Gtk.Align.END)
        self.append(bottom_box)

        # Folder / CWD label
        self.folder_label = Gtk.Label()
        self.folder_label.set_halign(Gtk.Align.START)
        self.folder_label.set_hexpand(True)
        self.folder_label.set_ellipsize(3)
        self.folder_label.add_css_class("dim-caption")
        self.folder_label.set_can_target(False)
        bottom_box.append(self.folder_label)

        # Jump Button
        self.jump_btn = Gtk.Button(label="Jump to Tab →")
        self.jump_btn.set_valign(Gtk.Align.CENTER)
        self.jump_btn.connect("clicked", lambda b: self.on_jump_cb(b, self.sdata))
        bottom_box.append(self.jump_btn)

    def update_data(self, sdata: dict):
        self.sdata = sdata
        name = sdata.get("name") or sdata.get("id", "agent")
        self.session_name = name
        agent_kind = sdata.get("agent_kind") or sdata.get("kind", "agent")
        cwd = sdata.get("cwd", "")
        summary_text = sdata.get("summary") or ""

        self.title_label.set_text(name)
        self.kind_label.set_text(f"[{agent_kind.upper()}]")
        self.folder_label.set_text(f"📁 {os.path.basename(cwd)}" if cwd else "")

        # Categorize state
        waits_count = sum(len(v) for v in sdata.get("outstanding_waits", {}).values())
        status = sdata.get("status", "WORKING")

        if status == "WAITING" or waits_count > 0:
            category = "waiting"
        elif status in ("TURN_DONE", "IDLE"):
            category = "done"
        else:
            category = "working"

        # Update CSS classes
        for cls in ("card-waiting", "card-working", "card-done"):
            self.remove_css_class(cls)
        self.add_css_class(f"card-{category}")

        # Update Indicator Icon
        while child := self.indicator_bin.get_first_child():
            self.indicator_bin.remove(child)

        if category == "working":
            spinner = Gtk.Spinner()
            spinner.start()
            self.indicator_bin.append(spinner)
        else:
            icon_name = ("dialog-warning-symbolic" if category == "waiting"
                         else "dialog-error-symbolic" if summary_text.startswith("failed")
                         else "emblem-ok-symbolic")
            img = Gtk.Image.new_from_icon_name(icon_name)
            self.indicator_bin.append(img)

        # Extract Subtitle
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

        if not summary and summary_text and sdata.get("kind", "agent") != "agent":
            summary = summary_text

        if summary:
            self.summary_label.set_text(summary)
        else:
            if category == "working":
                self.summary_label.set_text("Working...")
            elif category == "done":
                self.summary_label.set_text("Turn completed / Idle")

        # Jump Button configuration
        if category == "waiting":
            self.jump_btn.add_css_class("suggested-action")
            self.jump_btn.remove_css_class("flat")
        else:
            self.jump_btn.add_css_class("flat")
            self.jump_btn.remove_css_class("suggested-action")

        has_jump_target = bool(sdata.get("x11_win_id") or is_tab_uuid(sdata.get("ptyxis_tab")))
        if has_jump_target:
            self.jump_btn.set_sensitive(True)
            self.jump_btn.set_label("Jump to Tab →")
            self.jump_btn.set_tooltip_text("Activate Ptyxis tab")
        else:
            self.jump_btn.set_sensitive(False)
            self.jump_btn.set_label("Jump unavailable")
            self.jump_btn.set_tooltip_text(NO_JUMP_REASON)


class HudWindow(Adw.ApplicationWindow):
    def __init__(self, app, state_client: HudStateClient):
        super().__init__(application=app, title="Agent Mission Control")
        self.state_client = state_client
        self.backend = get_backend()
        self.canvas_store = CanvasStore()
        self.card_widgets: Dict[str, SpatialCardWidget] = {}
        self._dragging_name: Optional[str] = None

        self.set_default_size(960, 700)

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

        # Scrolled Canvas Area
        self.scrolled = Gtk.ScrolledWindow()
        self.scrolled.set_vexpand(True)
        self.scrolled.set_hexpand(True)
        self.scrolled.set_kinetic_scrolling(False)  # Let canvas handle freeform pointer drag
        main_box.append(self.scrolled)

        # Gtk.Fixed 2D Canvas
        self.canvas = Gtk.Fixed()
        self.scrolled.set_child(self.canvas)

        # Attach Unified Canvas Drag Controller (stationary parent space = zero jitter)
        self._setup_canvas_drag()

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
        self.new_btn.set_tooltip_text("Open a new named session tab (Ctrl+N)")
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

    def _setup_canvas_drag(self):
        self._drag_target: Optional[SpatialCardWidget] = None
        self._drag_start_card_x: int = 0
        self._drag_start_card_y: int = 0
        self._drag_claimed: bool = False

        drag = Gtk.GestureDrag()

        def on_drag_begin(gesture, start_x, start_y):
            self._drag_target = None
            self._drag_claimed = False
            # Hit-test cards in reverse order (topmost first)
            for card in reversed(list(self.card_widgets.values())):
                cx = card._current_x
                cy = card._current_y
                if cx <= start_x <= cx + CARD_WIDTH and cy <= start_y <= cy + CARD_HEIGHT:
                    self._drag_target = card
                    self._drag_start_card_x = cx
                    self._drag_start_card_y = cy
                    break

        def on_drag_update(gesture, offset_x, offset_y):
            if not self._drag_target:
                return

            if not self._drag_claimed:
                dist = math.hypot(offset_x, offset_y)
                if dist >= 4.0:
                    gesture.set_state(Gtk.EventSequenceState.CLAIMED)
                    self._drag_claimed = True
                    self._dragging_name = self._drag_target.session_name
                    self._drag_target.add_css_class("card-dragging")

            if self._drag_claimed:
                new_x = max(0, int(self._drag_start_card_x + offset_x))
                new_y = max(0, int(self._drag_start_card_y + offset_y))
                if new_x != self._drag_target._current_x or new_y != self._drag_target._current_y:
                    self.canvas.move(self._drag_target, new_x, new_y)
                    self._drag_target._current_x = new_x
                    self._drag_target._current_y = new_y

        def on_drag_end(gesture, offset_x, offset_y):
            if self._drag_target:
                self._drag_target.remove_css_class("card-dragging")
                if self._drag_claimed:
                    self.canvas_store.save_position(
                        self._drag_target.session_name,
                        self._drag_target._current_x,
                        self._drag_target._current_y
                    )
                    self._recompute_canvas_size()
            self._drag_target = None
            self._dragging_name = None
            self._drag_claimed = False

        drag.connect("drag-begin", on_drag_begin)
        drag.connect("drag-update", on_drag_update)
        drag.connect("drag-end", on_drag_end)
        self.canvas.add_controller(drag)

    def _on_new_session_clicked(self, btn):
        from ctl.agent_launch_impl import (new_tab, known_agents, validate_name, name_in_use, NewTabError)
        agents = known_agents()
        types = [f"Agent: {k}" for k in agents] + ["Command", "Shell"]

        dlg = Adw.AlertDialog(heading="New Session", body="Opens a named tab in your Ptyxis window.")
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("start", "Open Tab")
        dlg.set_response_appearance("start", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("start")
        dlg.set_close_response("cancel")

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        name_entry = Gtk.Entry(placeholder_text="Name (required), e.g. Outside cluster spike")
        name_entry.set_activates_default(True)
        type_dd = Gtk.DropDown.new(Gtk.StringList.new(types), None)
        cmd_entry = Gtk.Entry(placeholder_text="Command, e.g. sleep 30; false")
        cmd_entry.set_visible(False)
        cmd_entry.set_activates_default(True)

        def on_type_changed(dd, param):
            chosen = types[dd.get_selected()]
            cmd_entry.set_visible(chosen == "Command")

        type_dd.connect("notify::selected", on_type_changed)

        box.append(name_entry)
        box.append(type_dd)
        box.append(cmd_entry)
        dlg.set_extra_child(box)

        def on_response(dialog, response_id):
            if response_id != "start":
                return
            raw_name = name_entry.get_text()
            try:
                name = validate_name(raw_name)
            except NewTabError as e:
                self.show_toast(f"Not created: {e}")
                return
            if name_in_use(name):
                self.show_toast(f"Not created: a session named '{name}' is already active")
                return

            chosen = types[type_dd.get_selected()]
            if chosen == "Command":
                agent = "manual"
                cmd = cmd_entry.get_text().strip()
                if not cmd:
                    self.show_toast("Not created: command cannot be empty")
                    return
            elif chosen == "Shell":
                agent = "manual"
                cmd = None
            else:
                agent = chosen.split("Agent: ", 1)[1]
                cmd = None

            try:
                new_tab(name=name, agent=agent, command=cmd)
                self.show_toast(f"Opened tab '{name}'")
            except NewTabError as e:
                self.show_toast(f"Could not open tab: {e}")

        dlg.connect("response", on_response)
        dlg.present(self)

    def _on_rename_clicked(self, btn, sdata: dict):
        from ctl.agent_launch_impl import validate_name, NewTabError
        sid = sdata.get("id") or sdata.get("name")
        dlg = Adw.AlertDialog(heading="Rename Session", body="The name is kept; automatic names will not replace it.")
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("rename", "Rename")
        dlg.set_response_appearance("rename", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("rename")
        dlg.set_close_response("cancel")
        entry = Gtk.Entry()
        entry.set_text(sdata.get("name") or sid)
        entry.set_activates_default(True)
        dlg.set_extra_child(entry)

        def on_response(dialog, response_id):
            if response_id != "rename":
                return
            try:
                new = validate_name(entry.get_text())
            except NewTabError as e:
                self.show_toast(f"Not renamed: {e}")
                return
            if any(o.get("name") == new for k, o in self.state_client.sessions.items() if k != sid):
                self.show_toast(f"Not renamed: '{new}' is already used")
                return
            self.state_client.send_control("rename", session_id=sid, name=new)
            self.show_toast(f"Renamed to '{new}'")

        dlg.connect("response", on_response)
        dlg.present(self)

    def _on_sound_toggled(self, btn):
        curr_sound = self.state_client.policy.get("sound_enabled", True)
        new_sound = not curr_sound
        self.state_client.set_sound_enabled(new_sound)
        self.show_toast(f"Sound alerts: {'Enabled 🔔' if new_sound else 'Muted 🔇'}")

    def _on_auto_switch_changed(self, switch, state):
        if self._syncing_auto:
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

    def _recompute_canvas_size(self):
        max_x = 0
        max_y = 0
        for card in self.card_widgets.values():
            max_x = max(max_x, card._current_x + CARD_WIDTH)
            max_y = max(max_y, card._current_y + CARD_HEIGHT)
        req_w = max(1920, max_x + 120)
        req_h = max(1080, max_y + 120)
        self.canvas.set_size_request(req_w, req_h)

    def refresh_ui(self):
        # Update Header controls state from policy
        pol = self.state_client.policy
        sound_on = pol.get("sound_enabled", True)
        self.sound_btn.set_icon_name("audio-volume-high-symbolic" if sound_on else "audio-volume-muted-symbolic")

        self._update_auto_ui()

        sessions_dict = self.state_client.sessions
        live_names = set()
        existing_placed = {c.session_name: (c._current_x, c._current_y) for c in self.card_widgets.values()}

        for sid, s in sessions_dict.items():
            name = s.get("name") or s.get("id", "agent")
            live_names.add(name)

            if name in self.card_widgets:
                card = self.card_widgets[name]
                if name != self._dragging_name:
                    card.update_data(s)
            else:
                # Create and place new card
                card = SpatialCardWidget(
                    session_name=name,
                    sdata=s,
                    on_jump_cb=self._on_jump_clicked,
                    on_rename_cb=self._on_rename_clicked
                )
                pos = self.canvas_store.allocate_slot_for_session(name, existing_placed)
                card._current_x = pos[0]
                card._current_y = pos[1]
                existing_placed[name] = pos

                self.canvas.put(card, pos[0], pos[1])
                self.card_widgets[name] = card

        # Remove cards for dead sessions (unless currently dragging)
        for dead_name in list(self.card_widgets.keys()):
            if dead_name not in live_names and dead_name != self._dragging_name:
                card = self.card_widgets.pop(dead_name)
                self.canvas.remove(card)

        self._recompute_canvas_size()

    def _on_jump_clicked(self, widget, sdata: dict):
        display = Gdk.Display.get_default()
        ctx = display.get_app_launch_context() if display else None

        sid = sdata.get("id") or sdata.get("name")
        sess = RegisteredSession(
            id=sid,
            pid=sdata.get("pid", 0),
            kind=sdata.get("kind", "agent"),
            agent_kind=sdata.get("agent_kind"),
            group=sdata.get("group"),
            name=sdata.get("name", sid),
            cwd=sdata.get("cwd", ""),
            tty=sdata.get("tty"),
            ptyxis_tab=sdata.get("ptyxis_tab"),
            scope=sdata.get("scope"),
            kitty_window_id=sdata.get("kitty_window_id"),
            x11_win_id=sdata.get("x11_win_id")
        )

        ok = self.backend.focus(None, sess, ctx=ctx)
        if ok:
            self.show_toast(f"Switched to '{sess.name}'")
        else:
            self.show_toast(f"Could not focus '{sess.name}'")
