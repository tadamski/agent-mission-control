# -*- coding: utf-8 -*-
"""Agent Attention Hub — GNOME Notifications Sink (Gio.Notification)."""
import os
from typing import Optional, Callable

try:
    import gi
    gi.require_version("Gio", "2.0")
    from gi.repository import Gio, GLib
    GIO_AVAILABLE = True
except Exception:
    GIO_AVAILABLE = False

class NotificationManager:
    def __init__(self, app_id: str = "io.github.tadamski.AgentMissionControl", on_jump: Optional[Callable[[str, Optional[str]], None]] = None):
        self.app_id = app_id
        self.app: Optional[Gio.Application] = None
        self.on_jump = on_jump
        self.bus = None

        if GIO_AVAILABLE:
            try:
                self.app = Gio.Application.get_default()
                if not self.app:
                    self.app = Gio.Application(application_id=self.app_id,
                                               flags=Gio.ApplicationFlags.NON_UNIQUE)
                    self.app.register(None)

                # Register focus-session action
                action = Gio.SimpleAction.new("focus-session", GLib.VariantType.new("s"))
                action.connect("activate", self._on_focus_session_action)
                self.app.add_action(action)

                self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
                self._register_dbus_actions_override()
            except Exception as e:
                print(f"[Notifications] Error registering Gio.Application: {e}")

    def _register_dbus_actions_override(self):
        if not self.bus:
            return
        node_info = Gio.DBusNodeInfo.new_for_xml("""
        <node>
          <interface name="org.gtk.Actions">
            <method name="List">
              <arg type="as" name="list" direction="out"/>
            </method>
            <method name="Describe">
              <arg type="s" name="action_name" direction="in"/>
              <arg type="(bgav)" name="description" direction="out"/>
            </method>
            <method name="DescribeAll">
              <arg type="a{s(bgav)}" name="descriptions" direction="out"/>
            </method>
            <method name="Activate">
              <arg type="s" name="action_name" direction="in"/>
              <arg type="av" name="parameter" direction="in"/>
              <arg type="a{sv}" name="platform_data" direction="in"/>
            </method>
            <method name="SetState">
              <arg type="s" name="action_name" direction="in"/>
              <arg type="v" name="value" direction="in"/>
              <arg type="a{sv}" name="platform_data" direction="in"/>
            </method>
          </interface>
        </node>
        """)

        def method_call(conn, sender, object_path, interface_name, method_name, parameters, invocation):
            if method_name == "List":
                invocation.return_value(GLib.Variant("(as)", (["focus-session"],)))
            elif method_name == "Describe":
                invocation.return_value(GLib.Variant("((bgav))", ((True, "s", []),)))
            elif method_name == "DescribeAll":
                invocation.return_value(GLib.Variant("(a{s(bgav)})", ({"focus-session": (True, "s", [])},)))
            elif method_name == "Activate":
                args = parameters.unpack()
                action_name = args[0]
                params = args[1]
                platform_data = args[2] if len(args) > 2 else {}
                token = None
                if isinstance(platform_data, dict):
                    token = platform_data.get("activation-token") or platform_data.get("desktop-startup-id")

                session_id = None
                if params and len(params) > 0:
                    session_id = str(params[0])

                if action_name == "focus-session" and session_id and self.on_jump:
                    self.on_jump(session_id, token)

                invocation.return_value(None)
            else:
                invocation.return_value(None)

        try:
            self.bus.register_object(
                "/io/github/tadamski/AgentMissionControl",
                node_info.interfaces[0],
                method_call,
                None,
                None
            )
        except Exception as e:
            print(f"[Notifications] Warning registering D-Bus override: {e}")

    def _on_focus_session_action(self, action, parameter):
        if parameter and self.on_jump:
            session_id = parameter.get_string()
            self.on_jump(session_id, None)

    def post_wait_notification(self, session_id: str, title: str, body: str,
                               wait_type: str = "permission", ptyxis_tab: Optional[str] = None):
        if not GIO_AVAILABLE or not self.app:
            return

        notif_id = f"wait:{session_id}"
        notif = Gio.Notification.new(GLib.markup_escape_text(title))
        notif.set_body(GLib.markup_escape_text(body))
        notif.set_priority(Gio.NotificationPriority.HIGH)

        icon_name = "dialog-password" if wait_type == "permission" else "dialog-question"
        icon = Gio.ThemedIcon.new(icon_name)
        notif.set_icon(icon)

        # Default action triggers app.focus-session with session_id
        notif.set_default_action(f"app.focus-session('{session_id}')")

        self.app.send_notification(notif_id, notif)

    def post_notice(self, notif_id: str, title: str, body: str):
        """Plain informational notification: no default action, no focus-session."""
        if not GIO_AVAILABLE or not self.app:
            return
        notif = Gio.Notification.new(GLib.markup_escape_text(title))
        notif.set_body(GLib.markup_escape_text(body))
        notif.set_priority(Gio.NotificationPriority.HIGH)
        notif.set_icon(Gio.ThemedIcon.new("dialog-information"))
        self.app.send_notification(notif_id, notif)

    def withdraw_notification(self, session_id: str):
        if not GIO_AVAILABLE or not self.app:
            return
        notif_id = f"wait:{session_id}"
        self.app.withdraw_notification(notif_id)
