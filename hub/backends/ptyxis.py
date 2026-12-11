# -*- coding: utf-8 -*-
"""Agent Attention Hub — Ptyxis Terminal Backend Driver.

Exact path (DECISIONS D2): with the REAL tab uuid, ONE argv-list gdbus call to
org.gtk.Actions.Activate focus-tab-by-uuid. Without a uuid: non-exact app activation (window only).
"""
import os
import re
import subprocess
from typing import Any, Dict, Optional
from hub.registry import RegisteredSession, is_tab_uuid
from .base import TerminalBackend

class PtyxisBackend(TerminalBackend):
    name = "ptyxis"
    requires_activation_context = True

    @property
    def exact_tab(self) -> bool:
        # Per-session: exact only when focus() was given a valid tab uuid (see hub/jump.py).
        return False

    def locate(self, session: RegisteredSession) -> Dict[str, Any]:
        return {
            "pid": session.pid,
            "tty": session.tty,
            "ptyxis_tab": session.ptyxis_tab
        }

    def _focus_tab(self, tab_uuid: str, token: Optional[str]) -> bool:
        """The single exact-jump call. rc==0 only means the call was delivered: an unknown uuid is a silent no-op."""
        platform = "{}"
        if token and re.fullmatch(r"[\w./:@+-]{1,256}", token):
            platform = f"{{'activation-token': <'{token}'>}}"
        try:
            res = subprocess.run([
                "gdbus", "call", "--session",
                "--dest", "org.gnome.Ptyxis",
                "--object-path", "/org/gnome/Ptyxis",
                "--method", "org.gtk.Actions.Activate",
                "focus-tab-by-uuid", f"[<'{tab_uuid}'>]", platform
            ], capture_output=True, timeout=2)
            return res.returncode == 0
        except Exception as e:
            print(f"[PtyxisBackend] focus-tab-by-uuid call failed: {type(e).__name__}")
            return False

    def focus(self, handle: Any, session: RegisteredSession, ctx: Optional[Any] = None) -> bool:
        tab_uuid = handle.get("ptyxis_tab") if isinstance(handle, dict) else getattr(session, "ptyxis_tab", None)
        if is_tab_uuid(tab_uuid):
            token = handle.get("activation_token") if isinstance(handle, dict) else None
            if not token and ctx:
                try:
                    token = ctx.get_startup_notify_id(None, [])
                except Exception:
                    token = None
            return self._focus_tab(tab_uuid, token)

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

        return launched
