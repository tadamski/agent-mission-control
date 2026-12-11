# -*- coding: utf-8 -*-
"""Agent Attention Hub — Pluggable Terminal Backends Package."""
import os
import shutil
from typing import Optional
from .base import TerminalBackend
from .x11 import X11Backend
from .kitty import KittyBackend
from .ptyxis import PtyxisBackend

_BACKENDS = {
    "x11": X11Backend,
    "kitty": KittyBackend,
    "ptyxis": PtyxisBackend,
}

def get_backend(name: Optional[str] = None) -> TerminalBackend:
    """Returns the requested or auto-detected terminal backend driver.
    
    If name is not explicitly passed, checks:
    1. AGENT_HUB_TERMINAL environment variable
    2. 'x11' if DISPLAY is set and xdotool is installed (Preferred exact jump driver)
    3. 'kitty' if KITTY_WINDOW_ID is set
    4. Defaults to 'ptyxis' (non-exact application raise fallback)
    """
    if not name:
        name = os.environ.get("AGENT_HUB_TERMINAL")

    if not name:
        if os.environ.get("DISPLAY") and shutil.which("xdotool"):
            name = "x11"
        elif os.environ.get("KITTY_WINDOW_ID"):
            name = "kitty"
        else:
            name = "ptyxis"

    cls = _BACKENDS.get(name.lower(), X11Backend)
    return cls()
