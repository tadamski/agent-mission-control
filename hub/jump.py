# -*- coding: utf-8 -*-
"""Agent Attention Hub — Terminal Redirection & Jump Dispatcher.

Delegates exact window raising to X11Backend (xdotool), with fallbacks to Kitty/Ptyxis.
"""
from typing import Optional, Any
from hub.registry import RegisteredSession, is_tab_uuid
from hub.backends import get_backend, TerminalBackend
from hub.backends.x11 import X11Backend
from hub.backends.kitty import KittyBackend
from hub.backends.ptyxis import PtyxisBackend

def jump_to_session(session: RegisteredSession,
                    backend: Optional[TerminalBackend] = None,
                    ctx: Optional[Any] = None,
                    activation_token: Optional[str] = None) -> bool:
    """Raises the exact terminal window and brings the specific agent session to focus."""
    if not session:
        return False

    if backend:
        drv = backend
    elif getattr(session, "x11_win_id", None):
        drv = X11Backend()
    elif is_tab_uuid(getattr(session, "ptyxis_tab", None)):
        drv = PtyxisBackend()  # exact: focus-tab-by-uuid
    elif getattr(session, "kitty_window_id", None):
        drv = KittyBackend()
    else:
        drv = get_backend()

    handle = drv.locate(session)
    if activation_token and isinstance(handle, dict):
        handle["activation_token"] = activation_token
    success = drv.focus(handle, session, ctx=ctx)

    # Fallback to X11 if handle wasn't found initially
    if not success and not isinstance(drv, X11Backend):
        fallback = X11Backend()
        h = fallback.locate(session)
        if h:
            success = fallback.focus(h, session, ctx=ctx)
            if success:
                drv = fallback

    # Last resort fallback: Ptyxis application activate (non-exact)
    if not success and not isinstance(drv, PtyxisBackend):
        fallback = PtyxisBackend()
        success = fallback.focus(fallback.locate(session), session, ctx=ctx)
        if success:
            drv = fallback

    who = f"{session.name} (PID {session.pid})"
    if not success:
        print(f"[Jump] FAILED for {who}: no backend could focus it (last tried '{drv.name}')")
    elif drv.name == "ptyxis" and is_tab_uuid(session.ptyxis_tab):
        print(f"[Jump] {who}: focus-tab-by-uuid sent for tab {session.ptyxis_tab[:8]}; delivery not observable here, "
              f"an unknown tab uuid is a silent no-op")
    elif drv.name == "ptyxis":
        print(f"[Jump] {who}: Ptyxis app activated; tab NOT focused (no tab uuid known)")
    elif drv.name == "x11" and getattr(session, "x11_win_id", None):
        print(f"[Jump] {who}: window {session.x11_win_id} raised via x11 (exact window)")
    else:
        print(f"[Jump] {who}: '{drv.name}' raised its window; the specific tab is NOT focused")
    return success
