# Task Specification: HUD Live Peek Overhaul — Larger Viewport, Interactive Scrolling & Monospace Typography

**Target Components**: `hud/window.py`, `hud/main.py`  
**Role**: Architectural Specification for Implementation Squad  
**Status**: Ready for Implementation  

---

## 1. Problem Statement & User Feedback

1. **Monospace Font Too Small**:
   - The `.terminal-peek-text` font size (`0.86em`) is too small to comfortably read terminal transcripts and dialogue.
2. **Artificial Text Truncation & Unscrollable Viewport**:
   - Assistant responses and tool outputs were truncated at ~240 characters (`[:240]`), cutting off essential messages.
   - `self.peek_popover.set_can_target(False)` blocked mouse scroll events, preventing the user from scrolling through long conversation turns.
3. **Viewport Size Too Small**:
   - The popover was constrained to `680×380px`. It needs to be expanded to a comfortable **`840×480px`** viewport.

---

## 2. Detailed Technical Specifications

### 2.1 CSS & Typography Updates (`hud/main.py`)

In `hud/main.py`, update `.terminal-peek-text` and `.terminal-peek-header`:

```css
.terminal-peek-header {
    font-family: "IBM Plex Mono", "Source Code Pro", monospace;
    font-size: 0.9em;
    font-weight: 600;
    color: #78a9ff;
    padding-bottom: 8px;
    border-bottom: 1px solid #22232a;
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
```

---

### 2.2 Unlocking Full Transcripts (`hud/window.py`)

In `_fetch_live_conversation(agent_kind, cwd, name)`:
- Remove harsh 240-char slices. Increase excerpt limits to **`2500`** characters for user prompts and assistant replies so complete context is visible.
- Tool outputs should show up to 12 trailing lines of output.

---

### 2.3 Interactive Scrolling & Geometry (`hud/window.py`)

In `SpatialCardWidget._build_peek_popover(self)`:

```python
    def _build_peek_popover(self):
        self.peek_popover = Gtk.Popover()
        self.peek_popover.set_parent(self.peek_btn)
        self.peek_popover.set_position(Gtk.PositionType.BOTTOM)
        self.peek_popover.set_autohide(True)
        self.peek_popover.set_can_target(True)

        self.peek_view = Gtk.TextView()
        self.peek_view.set_editable(False)
        self.peek_view.set_cursor_visible(False)
        self.peek_view.set_monospace(True)
        self.peek_view.add_css_class("terminal-peek-text")
        self.peek_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)

        self.peek_header = Gtk.Label()
        self.peek_header.set_xalign(0)
        self.peek_header.set_selectable(False)
        self.peek_header.add_css_class("terminal-peek-header")

        scroller = Gtk.ScrolledWindow()
        scroller.set_size_request(840, 480)
        scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scroller.set_child(self.peek_view)

        peek_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        peek_box.add_css_class("terminal-peek-window")
        peek_box.append(self.peek_header)
        peek_box.append(scroller)
        self.peek_popover.set_child(peek_box)

        # Hover & Click Controllers
        self.peek_btn.connect("clicked", lambda b: self._show_peek())
        
        btn_motion = Gtk.EventControllerMotion()
        btn_motion.connect("enter", lambda c, x, y: self._show_peek())
        self.peek_btn.add_controller(btn_motion)
```

---

## 3. Mandatory Verification & Process Bounce

1. `python3 -m py_compile hud/window.py hud/main.py`
2. `kill -15 $(pgrep -f 'bin/mch') 2>/dev/null || true; sleep 0.2; /home/tomek/.local/bin/mch &`
3. Verify:
   - Popover is large (`840×480px`).
   - Font is large and readable (`0.96em`).
   - Monospace conversation view is scrollable with mouse wheel.
   - Long assistant replies and user prompts are preserved without premature truncation.
