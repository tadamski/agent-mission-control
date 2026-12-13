# Task Specification: Restore Spatial Card Dragging & Fix Peek Popover Dismissal / Toggle

**Target Components**: `hud/window.py`  
**Role**: Architectural Specification for Implementation Squad  
**Status**: Ready for Implementation  

---

## 1. Problem Statement & User Feedback

1. **Peek Popover is Clumsy & Hard to Dismiss**:
   - Automatic hover (`EventControllerMotion`) triggers the large 840×480 popover whenever the pointer accidentally brushes over `👁️`, covering the screen and getting in the way.
   - Clicking `👁️` does not toggle the popover off.
   - Missing an explicit close button (`✕`).
2. **Spatial Card Dragging is Blocked**:
   - Card widgets absorb pointer events, preventing the canvas `GestureDrag` from initiating drag sequences.
   - Need `Gtk.PropagationPhase.CAPTURE` and proper drag hit-testing so cards can be freely repositioned anywhere on the 2D canvas.

---

## 2. Detailed Technical Specifications

### 2.1 Peek Popover Controlled Toggle & Clean Dismissal (`hud/window.py`)

In `SpatialCardWidget._build_peek_popover(self)`:
1. **Remove Accidental Hover Trigger**: Drop `btn_motion.connect("enter", ...)` so the popover opens only on explicit click.
2. **Toggle on Click**:
   ```python
   def _on_peek_btn_clicked(self, _btn):
       if self.peek_popover.is_visible():
           self.peek_popover.popdown()
       else:
           self._show_peek()

   self.peek_btn.connect("clicked", self._on_peek_btn_clicked)
   ```
3. **Add Header Close Button**:
   In `peek_box`, put a header bar containing `self.peek_header` and a `✕` close button:
   ```python
   header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
   header_row.append(self.peek_header)
   self.peek_header.set_hexpand(True)

   close_btn = Gtk.Button(label="✕")
   close_btn.add_css_class("flat")
   close_btn.add_css_class("card-btn")
   close_btn.set_tooltip_text("Close Peek")
   close_btn.connect("clicked", lambda _: self.peek_popover.popdown())
   header_row.append(close_btn)
   ```

---

### 2.2 Restore Robust 2D Card Dragging (`hud/window.py`)

In `HudWindow._setup_canvas_drag(self)`:
1. Set propagation phase to capture:
   ```python
   drag = Gtk.GestureDrag()
   drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)
   ```
2. When `offset >= 4.0`, claim sequence and drag card:
   ```python
   if dist >= 4.0 and not self._drag_claimed:
       gesture.set_state(Gtk.EventSequenceState.CLAIMED)
       self._drag_claimed = True
       self._dragging_name = self._drag_target.session_name
       self._drag_target.add_css_class("card-dragging")
   ```
3. On `drag_end`: save position to `self.canvas_store.save_position(name, x, y)` and clean up dragging state.

---

## 3. Mandatory Verification & Process Bounce

1. `python3 -m py_compile hud/window.py hud/main.py`
2. `kill -15 $(pgrep -f 'bin/mch') 2>/dev/null || true; sleep 0.2; /home/tomek/.local/bin/mch &`
3. Verify:
   - Clicking `👁️` toggles the peek popover on/off cleanly.
   - Clicking `✕` closes the popover immediately.
   - Dragging session cards with the mouse moves them freely and saves coordinates persistently across restarts.
