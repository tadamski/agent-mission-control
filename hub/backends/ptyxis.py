# -*- coding: utf-8 -*-
"""Agent Attention Hub — Ptyxis Terminal Backend Driver.

Presents Ptyxis terminal window on GNOME Wayland via GIO DesktopAppInfo with AppLaunchContext.
Supports exact tab switching when PTYXIS_TAB UUID action is supported (Ptyxis 52+).
"""
import os
import subprocess
from typing import Any, Dict, Optional
from hub.registry import RegisteredSession
from .base import TerminalBackend

class PtyxisBackend(TerminalBackend):
    name = "ptyxis"
    requires_activation_context = True

    @property
    def exact_tab(self) -> bool:
        # True only if Ptyxis supports focus-tab-by-uuid action (Ptyxis 52+)
        return False

    def locate(self, session: RegisteredSession) -> Dict[str, Any]:
        return {
            "pid": session.pid,
            "tty": session.tty,
            "ptyxis_tab": session.ptyxis_tab
        }

    def focus(self, handle: Any, session: RegisteredSession, ctx: Optional[Any] = None) -> bool:
        launched = False

        # 1. Wayland activation via GIO DesktopAppInfo with launch context
        try:
            import gi
            gi.require_version("Gio", "2.0")
            from gi.repository import Gio
            appinfo = Gio.DesktopAppInfo.new("org.gnome.Ptyxis.desktop")
            if appinfo:
                launched = appinfo.launch([], ctx)
        except Exception as e:
            print(f"[PtyxisBackend] GIO launch exception: {e}")

        # 2. Forward XDG activation token over D-Bus if available from context
        token = None
        if ctx:
            try:
                token = ctx.get_startup_notify_id(None, [])
            except Exception:
                pass

        if token:
            try:
                platform_data_str = f"{{'activation-token': <'{token}'>, 'desktop-startup-id': <'{token}'>}}"
                res = subprocess.run([
                    "gdbus", "call", "--session",
                    "--dest", "org.gnome.Ptyxis",
                    "--object-path", "/org/gnome/Ptyxis",
                    "--method", "org.gtk.Application.Activate",
                    platform_data_str
                ], capture_output=True, timeout=2)
                if res.returncode == 0:
                    launched = True
            except Exception as e:
                print(f"[PtyxisBackend] D-Bus token activation failed: {e}")

        # 3. Fallback standard D-Bus Activate or gtk4-launch
        if not launched:
            try:
                res = subprocess.run([
                    "gdbus", "call", "--session",
                    "--dest", "org.gnome.Ptyxis",
                    "--object-path", "/org/gnome/Ptyxis",
                    "--method", "org.gtk.Application.Activate",
                    "{}"
                ], capture_output=True, timeout=2)
                launched = (res.returncode == 0)
            except Exception:
                pass

        if not launched:
            try:
                res = subprocess.run(["gtk4-launch", "org.gnome.Ptyxis"], capture_output=True, timeout=2)
                launched = (res.returncode == 0)
            except Exception:
                pass

        # 4. If exact PTYXIS_TAB is known (Ptyxis 52+), switch to tab directly via Action
        tab_uuid = handle.get("ptyxis_tab") if isinstance(handle, dict) else getattr(session, "ptyxis_tab", None)
        if tab_uuid:
            try:
                subprocess.run([
                    "gdbus", "call", "--session",
                    "--dest", "org.gnome.Ptyxis",
                    "--object-path", "/org/gnome/Ptyxis",
                    "--method", "org.gtk.Actions.Activate",
                    "focus-tab-by-uuid", f"[<'{tab_uuid}'>]", "{}"
                ], capture_output=True, timeout=2)
            except Exception:
                pass

        return launched
