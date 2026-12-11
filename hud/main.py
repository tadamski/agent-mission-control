# -*- coding: utf-8 -*-
"""Agent Attention Hub — Mission Control HUD Application Entry Point.

Initializes Libadwaita Application, loads CSS theme styling, and presents the HUD window.
"""
import sys
import os

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
from gi.repository import Gtk, Gdk, Adw, Gio

from hud.state import HudStateClient
from hud.window import HudWindow

CUSTOM_CSS = b"""
.spatial-card {
    background-color: alpha(@card_bg_color, 0.95);
    border-radius: 12px;
    border: 2px solid alpha(@borders, 0.4);
    padding: 12px;
    box-shadow: 0 3px 10px rgba(0, 0, 0, 0.2);
    cursor: grab;
    transition: box-shadow 120ms ease, border-color 120ms ease;
}
.spatial-card:hover {
    border-color: alpha(var(--accent-bg-color, #3584e4), 0.7);
    box-shadow: 0 6px 18px rgba(0, 0, 0, 0.25);
}
.card-dragging {
    cursor: grabbing;
    opacity: 0.92;
    box-shadow: 0 14px 32px rgba(0, 0, 0, 0.4);
    border-color: var(--accent-bg-color, #3584e4);
}
.card-waiting {
    border-color: #e01b24;
    background-color: alpha(#e01b24, 0.08);
}
.card-working {
    border-color: #3584e4;
    background-color: alpha(#3584e4, 0.05);
}
.card-done {
    border-color: alpha(#26a269, 0.7);
    background-color: alpha(#26a269, 0.04);
}
.dim-caption {
    font-size: 0.82em;
    opacity: 0.75;
}
"""

class AgentHudApp(Adw.Application):
    def __init__(self):
        super().__init__(
            application_id="org.agent.AttentionHub.HUD",
            flags=Gio.ApplicationFlags.DEFAULT_FLAGS
        )
        self.state_client = None
        self.window = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.state_client = HudStateClient()

        # Load Custom CSS
        provider = Gtk.CssProvider()
        provider.load_from_data(CUSTOM_CSS)
        Gtk.StyleContext.add_provider_for_display(
            Gdk.Display.get_default(),
            provider,
            Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION
        )

    def do_activate(self):
        if not self.window:
            self.window = HudWindow(self, self.state_client)
        self.window.present()

def main():
    app = AgentHudApp()
    return app.run(sys.argv)

if __name__ == "__main__":
    sys.exit(main())
