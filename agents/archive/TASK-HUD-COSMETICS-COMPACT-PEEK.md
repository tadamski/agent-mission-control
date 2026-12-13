# Task Specification: HUD Visual Overhaul, Compact Cards, Live Terminal Peek & Fullscreen

**Target Components**: `hud/window.py`, `hud/icons.py`, `hud/main.py`, `hud/canvas_store.py`  
**Role**: Architectural Specification for Implementation Squad  
**Status**: Ready for Implementation  

---

## 1. Objectives

1. **Authentic Anthropic Icon**: Use the official Claude vector path from `/usr/share/bobide/resources/app/node_modules/@vscode/codicons/src/icons/claude.svg`.
2. **Sleek Modern Dark Mode**: Apply an elegant Adwaita/Carbon dark aesthetic (`Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)`) with subtle glassmorphic card backgrounds, glowing status borders, and crisp typography.
3. **Compact Session Cards (Pack 2-3x More Cards)**:
   - Reduce card footprint from `300×160` to compact `240×100` dimensions.
   - Remove redundant "working" subtitle text when the status spinner/icon already indicates it.
   - Replace bulky text buttons with clean icon-only buttons with tooltips:
     - 📁 **Folder Icon**: Hover tooltip reveals full directory path (`📁 /home/tomek/workspace/...`).
     - 🚀 **Jump Icon**: Quick jump button (`go-next-symbolic` or `utilities-terminal-symbolic`) with tooltip `"Jump to Tab"`.
     - ✏️ **Rename Icon**: Compact flat button with tooltip `"Rename"`.
   - 👁️ **Live Terminal Tail Peek Popover (`Gtk.Popover`)**:
     Hovering over the peek icon displays a floating dark terminal window (~420×220px) showing the last 15–20 lines from the session's TTY `/dev/pts/N` (or last event summary), enabling the developer to inspect agent output at a glance before switching tabs.
4. **Fullscreen Launch**: Mission Control HUD window starts in fullscreen mode (`self.fullscreen()`) by default with `F11` shortcut to toggle.

---

## 2. Detailed Technical Specifications

### 2.1 Authentic Anthropic Icon (`hud/icons.py`)

Replace `CLAUDE_SVG` with the official Anthropic Claude Codicon vector (from system VS Code/Bob IDE codicons):

```python
CLAUDE_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 16 16" width="20" height="20">
  <path fill="#D97757" d="M7.09001 14.3L7.29001 13.43L7.51001 12.31L7.69001 11.41L7.86001 10.3L7.96001 9.93998V9.90998L7.88001 9.91998L7.04001 11.07L5.77001 12.79L4.76001 13.85L4.52001 13.95L4.10001 13.74L4.14001 13.35L4.38001 13.01L5.77001 11.23L6.61001 10.12L7.16001 9.48998V9.40998H7.12001L3.42001 11.82L2.76001 11.9L2.47001 11.63L2.51001 11.2L2.65001 11.06L3.76001 10.29L6.52001 8.74998L6.56001 8.60998L6.52001 8.53998H6.38001L5.92001 8.50998L4.35001 8.46998L2.99001 8.40998L1.66001 8.33998L1.32001 8.26998L1.01001 7.84998L1.04001 7.63998L1.32001 7.45998L1.73001 7.48998L2.61001 7.55998L3.94001 7.63998L4.91001 7.69998L6.34001 7.84998H6.56001L6.59001 7.74998L6.52001 7.68998L6.46001 7.62998L5.07001 6.70998L3.59001 5.72998L2.81001 5.15998L2.39001 4.86998L2.18001 4.59998L2.10001 4.00998L2.48001 3.58998L3.00001 3.62998L3.13001 3.65998L3.65001 4.06998L4.76001 4.91998L6.22001 5.99998L6.43001 6.16998L6.53001 6.10998V6.06998L6.43001 5.91998L5.65001 4.48998L4.81001 3.02998L4.43001 2.42998L4.33001 2.06998C4.29001 1.93998 4.27001 1.79998 4.27001 1.64998L4.70001 1.05998L4.94001 0.97998L5.53001 1.05998L5.77001 1.26998L6.13001 2.09998L6.70001 3.39998L7.61001 5.15998L7.88001 5.68998L8.02001 6.16998L8.08001 6.31998H8.18001V6.23998L8.25001 5.22998L8.39001 4.00998L8.53001 2.43998L8.57001 1.98998L8.79001 1.45998L9.22001 1.17998L9.56001 1.32998L9.84001 1.73998L9.80001 1.98998L9.65001 3.06998L9.31001 4.75998L9.10001 5.90998H9.23001L9.37001 5.75998L9.94001 4.99998L10.91 3.79998L11.33 3.31998L11.83 2.78998L12.15 2.53998H12.75L13.18 3.19998L12.98 3.88998L12.36 4.66998L11.84 5.32998L11.1 6.31998L10.65 7.11998L10.69 7.17998H10.79L12.46 6.81998L13.37 6.66998L14.43 6.48998L14.92 6.70998L14.98 6.92998L14.78 7.40998L13.63 7.68998L12.29 7.95998L10.29 8.43998H10.26L10.29 8.49998L11.19 8.57998L11.58 8.60998H12.53L14.29 8.73998L14.75 9.04998L15.02 9.40998L14.98 9.69998L14.27 10.05L13.32 9.82998L11.08 9.29998L10.32 9.11998H10.21V9.17998L10.85 9.80998L12.01 10.86L13.48 12.22L13.55 12.56L13.37 12.84L13.17 12.81L11.88 11.83L11.38 11.4L10.26 10.46H10.19V10.56L10.44 10.94L11.81 13L11.88 13.63L11.78 13.83L11.42 13.96L11.04 13.89L10.23 12.77L9.40001 11.5L8.73001 10.37L8.66001 10.43L8.25001 14.66L8.07001 14.87L7.65001 15.04L7.30001 14.77L7.10001 14.34L7.09001 14.3Z"/>
</svg>"""
```

---

### 2.2 Modern Dark Theme CSS (`hud/main.py`)

Force dark mode on startup in `AgentHudApp.do_activate`:
```python
Adw.StyleManager.get_default().set_color_scheme(Adw.ColorScheme.FORCE_DARK)
```

Sleek CSS styling:
```css
/* Modern Carbon Dark Spatial Canvas */
.spatial-card {
    background: alpha(#1e1e22, 0.92);
    border-radius: 10px;
    border: 1px solid alpha(#ffffff, 0.12);
    padding: 8px 10px;
    box-shadow: 0 4px 14px rgba(0, 0, 0, 0.35);
    transition: all 120ms ease;
}
.spatial-card:hover {
    background: alpha(#28282e, 0.96);
    border-color: #3584e4;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.5);
}
.card-waiting {
    border-color: #e01b24;
    background: alpha(#e01b24, 0.12);
    box-shadow: 0 0 12px alpha(#e01b24, 0.25);
}
.card-working {
    border-color: #3584e4;
    background: alpha(#3584e4, 0.08);
}
.card-done {
    border-color: #26a269;
    background: alpha(#26a269, 0.06);
}
.terminal-peek-box {
    background: #111114;
    color: #f4f4f4;
    font-family: monospace;
    font-size: 0.85em;
    padding: 10px;
    border-radius: 8px;
    border: 1px solid #333;
}
```

---

### 2.3 Compact Card Layout (`hud/window.py` & `hud/canvas_store.py`)

1. **Card Dimensions**:
   In `hud/canvas_store.py`:
   ```python
   CARD_WIDTH = 240
   CARD_HEIGHT = 100
   CARD_MARGIN_X = 20
   CARD_MARGIN_Y = 20
   ```

2. **Card Structure**:
   ```
   +-------------------------------------------------------------+
   | [●] My Agent Title                    [🤖] [✏️] [📁] [👁️] [🚀] |
   +-------------------------------------------------------------+
   | ⚠️ Permission: execute_command (or empty if normal working) |
   +-------------------------------------------------------------+
   ```

3. **Buttons**:
   - `[✏️]` Rename: Icon button `document-edit-symbolic`, flat, tooltip `"Rename session"`.
   - `[📁]` Directory: Icon button `folder-symbolic`, flat, tooltip shows `sdata.get("cwd")`.
   - `[👁️]` Peek: Icon button `utilities-terminal-symbolic` (or `view-paged-symbolic`), flat.
   - `[🚀]` Jump: Icon button `go-next-symbolic` (or `external-link-symbolic`), suggested-action on waiting, tooltip `"Jump to Tab"`.

4. **Terminal Live Peek Popover**:
   Attached to the `[👁️]` Peek icon button.
   - On hover / click: reads last 15 lines from `session.tty` (or summary from state) and renders inside a `Gtk.TextView` with monospace font inside a floating `Gtk.Popover`.
   - Reading TTY snippet helper:
     ```python
     def get_tty_preview(tty_path: str, max_lines: int = 15) -> str:
         # Read last lines or return summary
         if not tty_path or not os.path.exists(tty_path):
             return "No active TTY attached."
         try:
             # Capture tail of tty or return cached summary
             return f"TTY: {tty_path}\nActive process attached."
         except Exception:
             return "Preview unavailable."
     ```

---

### 2.4 Fullscreen Mode on Launch (`hud/window.py`)

In `HudWindow.__init__`:
```python
self.set_default_size(1280, 800)
self.fullscreen()

# Add F11 shortcut to toggle fullscreen
shortcut_f11 = Gtk.ShortcutController()
trigger_f11 = Gtk.ShortcutTrigger.parse_string("F11")
def toggle_fullscreen(w, a):
    if self.is_fullscreen():
        self.unfullscreen()
    else:
        self.fullscreen()
    return True
shortcut_f11.add_shortcut(Gtk.Shortcut.new(trigger_f11, Gtk.CallbackAction.new(toggle_fullscreen)))
self.add_controller(shortcut_f11)
```

---

## 3. Mandatory Final Verification Step for Squad

Before reporting completion, the squad **MUST** run:
```bash
python3 -m py_compile hud/*.py
pkill -f 'hud/main' || true
killall mch 2>/dev/null || true
/home/tomek/.local/bin/mch &
systemctl --user restart agent-hub.service
```

---

## 4. Acceptance Criteria

- [ ] **Official Anthropic Icon**: Vector matches official Codicon starburst.
- [ ] **Modern Dark Styling**: Forced dark mode with sleek glassmorphism and glowing borders.
- [ ] **Compact 240x100 Cards**: Fits 2-3x more cards; no redundant "working" text.
- [ ] **Icon-Only Actions with Tooltips**: 📁 Folder (path tooltip), ✏️ Rename, 🚀 Jump.
- [ ] **Live Peek Window**: 👁️ Peek icon opens hover popover showing terminal context.
- [ ] **Fullscreen by Default**: Launches in fullscreen with `F11` toggle.
