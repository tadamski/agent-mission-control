# -*- coding: utf-8 -*-
"""Agent Attention Hub — Pluggable Terminal Backend Interface.

Defines the abstract base class and contract for all terminal backends (Kitty, Ptyxis, etc.).
"""
from abc import ABC, abstractmethod
from typing import Any, Optional
from hub.registry import RegisteredSession

class TerminalBackend(ABC):
    @property
    @abstractmethod
    def name(self) -> str:
        """Name of backend (e.g. 'kitty', 'ptyxis')."""
        pass

    @property
    @abstractmethod
    def exact_tab(self) -> bool:
        """True if the backend can jump directly to a specific tab/window."""
        pass

    @property
    @abstractmethod
    def requires_activation_context(self) -> bool:
        """True if Wayland window presentation requires a Gdk.AppLaunchContext / activation token."""
        pass

    @abstractmethod
    def locate(self, session: RegisteredSession) -> Any:
        """Extracts backend-specific handle (window ID, PID, UUID) from the session."""
        pass

    @abstractmethod
    def focus(self, handle: Any, session: RegisteredSession, ctx: Optional[Any] = None) -> bool:
        """Raises the terminal window and brings the specific session to focus. Returns True on success."""
        pass
