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
/* Soft Modern Dark Slate Canvas */
window.background {
    background-color: #1e1f26;
}

headerbar {
    background-color: #1a1b22;
    border-bottom: 1px solid rgba(255, 255, 255, 0.08);
}

/* Spatial Agent Cards */
.spatial-card {
    background: linear-gradient(145deg, #2b2c37, #23242e);
    border-radius: 12px;
    border: 1.5px solid rgba(255, 255, 255, 0.10);
    padding: 10px 12px;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.35);
    transition: background 120ms ease, box-shadow 120ms ease;
}
.spatial-card:hover {
    background: linear-gradient(145deg, #323340, #282935);
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.5);
}
.spatial-card:focus,
.spatial-card:focus-visible,
.spatial-card:focus-within {
    outline: none;
}
.spatial-card.card-group-dragging {
    opacity: 0.90;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.45);
}
.spatial-card.card-selected {
    background: linear-gradient(145deg, #3a3b4c, #2e2f3d);
    box-shadow: inset 0 0 0 1.5px rgba(255, 255, 255, 0.25), 0 8px 24px rgba(0, 0, 0, 0.55);
}
.selection-marquee {
    background-color: rgba(255, 255, 255, 0.06);
    border: 1.5px dashed rgba(255, 255, 255, 0.45);
    border-radius: 4px;
}
.card-waiting {
    border: 1.5px solid #e01b24;
    background: linear-gradient(145deg, rgba(224, 27, 36, 0.22), rgba(38, 22, 26, 0.95));
    box-shadow: 0 0 16px rgba(224, 27, 36, 0.35);
}
.card-waiting.card-selected {
    background: linear-gradient(145deg, rgba(224, 27, 36, 0.32), rgba(58, 28, 34, 0.95));
    box-shadow: inset 0 0 0 1.5px rgba(255, 255, 255, 0.25), 0 0 20px rgba(224, 27, 36, 0.45);
}
.card-working {
    border: 1.5px solid #3584e4;
    background: linear-gradient(145deg, rgba(53, 132, 228, 0.18), rgba(24, 30, 42, 0.95));
    box-shadow: 0 0 12px rgba(53, 132, 228, 0.25);
}
.card-working.card-selected {
    background: linear-gradient(145deg, rgba(53, 132, 228, 0.28), rgba(34, 42, 60, 0.95));
    box-shadow: inset 0 0 0 1.5px rgba(255, 255, 255, 0.25), 0 0 18px rgba(53, 132, 228, 0.35);
}
.card-done {
    border: 1.5px solid #26a269;
    background: linear-gradient(145deg, rgba(38, 162, 105, 0.15), rgba(22, 34, 28, 0.95));
}
.card-done.card-selected {
    background: linear-gradient(145deg, rgba(38, 162, 105, 0.25), rgba(30, 48, 38, 0.95));
    box-shadow: inset 0 0 0 1.5px rgba(255, 255, 255, 0.25), 0 0 14px rgba(38, 162, 105, 0.25);
}

/* Action Buttons */
.card-btn {
    min-width: 22px;
    min-height: 22px;
    border-radius: 6px;
    padding: 3px 6px;
    font-size: 0.9em;
}
.card-close-btn {
    min-width: 18px;
    min-height: 18px;
    border-radius: 6px;
    padding: 2px 4px;
    font-size: 0.78em;
    opacity: 0.55;
}
.card-close-btn:hover {
    opacity: 1.0;
    color: #e01b24;
    background-color: rgba(224, 27, 36, 0.18);
}
.jump-btn-urgent {
    background-color: #e01b24;
    color: #ffffff;
    font-weight: bold;
}
.jump-btn-urgent:hover {
    background-color: #c01c28;
}
.dim-caption {
    font-size: 0.82em;
    opacity: 0.75;
}

/* Rich Monospace Terminal Peek Popover */
.terminal-peek-window {
    background: #181920;
    border: 1px solid #323340;
    border-radius: 10px;
    box-shadow: 0 12px 32px rgba(0, 0, 0, 0.7);
    padding: 12px;
}
.terminal-peek-header {
    font-family: "IBM Plex Mono", "Source Code Pro", monospace;
    font-size: 0.9em;
    font-weight: 600;
    color: #78a9ff;
    padding-bottom: 8px;
    border-bottom: 1px solid #2d2e3a;
    margin-bottom: 10px;
}
.terminal-peek-text,
.terminal-peek-text text {
    font-family: "IBM Plex Mono", "Source Code Pro", monospace;
    font-size: 0.96em;
    line-height: 1.45;
    color: #e0e2e8;
    background: transparent;
}
"""

class AgentHudApp(Adw.Application):
    def __init__(self):
        super().__init__(
            application_id="io.github.tadamski.AgentMissionControl",
            flags=Gio.ApplicationFlags.FLAGS_NONE
        )
        self.state_client = None
        self.window = None

    def do_startup(self):
        Adw.Application.do_startup(self)
        self.hold()  # Keep daemon resident so the window and process persist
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
        Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
        if not self.window:
            self.window = HudWindow(self, self.state_client)
        self.window.present()

def main():
    app = AgentHudApp()
    return app.run(sys.argv)

if __name__ == "__main__":
    sys.exit(main())
