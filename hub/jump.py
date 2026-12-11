# -*- coding: utf-8 -*-
"""Agent Attention Hub — Terminal Redirection & Jump Dispatcher.

Delegates exact window raising to X11Backend (xdotool), with fallbacks to Kitty/Ptyxis.
"""
from typing import Optional, Any
from hub.registry import RegisteredSession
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
    elif getattr(session, "kitty_window_id", None):
        drv = KittyBackend()
    else:
        drv = get_backend()

    handle = drv.locate(session)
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

    if success:
        print(f"[Jump] Successfully focused session {session.id} (PID: {session.pid}) via backend '{drv.name}' (exact: {drv.exact_tab})")
    else:
        print(f"[Jump] Failed to focus session {session.id} via backend '{drv.name}'")
    return success
