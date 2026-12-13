# Task Specification: Multi-Card Rectangle Selection & Group Dragging

**Target Components**: `hud/window.py`, `hud/main.py`, `hud/canvas_store.py`, `lab/test_canvas_v3.py`  
**Role**: Architectural Specification for Implementation Squad  
**Status**: Ready for Implementation  
**Standing Rules**: Reference [`agents/AGENT-RULES.md`](AGENT-RULES.md:1)  

---

## 1. Problem Statement & User Goal

Users managing multiple active AI coding agents (Bob, Claude Code, Shells) across the 2D spatial canvas need the ability to organize clusters of cards simultaneously. Currently, cards can only be dragged individually one at a time.

### Objectives:
1. **Marquee (Rubberband) Selection**: Dragging on empty canvas space draws a visual semi-transparent selection rectangle and selects all enclosed/intersecting cards.
2. **Multi-Card Group Dragging**: Dragging any card in the selected set moves all selected cards together, preserving their relative spatial offsets.
3. **Click & Modifier Toggles**:
   - Single-click on card: selects card (or opens if clicked on action buttons).
   - `Shift` / `Ctrl` + click on card: toggles card in/out of the selection set.
   - Click on empty canvas or `Escape` key: clears selection.
4. **Coordinate Bounding**: When dragging a group, clamp movement so no card in the cluster moves into negative canvas coordinates (`x < 0` or `y < 0`).
5. **Persistence**: On drag release, atomically persist all updated coordinates to `canvas.json`.

---

## 2. Interaction Design & State Machine

```mermaid
stateDiagram-v2
    [*] --> Idle

    state Idle {
        [*] --> Unselected
        Unselected --> Selected: Click card / Rubberband
        Selected --> Unselected: Click empty canvas / Escape
        Selected --> Selected: Shift+Click toggle
    }

    Idle --> RubberbandDrag: Pointer drag begins on empty canvas
    state RubberbandDrag {
        [*] --> DrawingMarquee: Drag distance >= 4px
        DrawingMarquee --> HitTestingCards: Update marquee bounds
        HitTestingCards --> DrawingMarquee: Intersection highlight
    }
    RubberbandDrag --> Idle: Pointer release (apply selection)

    Idle --> GroupDrag: Pointer drag begins on card
    state GroupDrag {
        [*] --> TranslatingGroup: Drag distance >= 4px
        TranslatingGroup --> ClampingBounds: dx, dy relative to origin
        ClampingBounds --> MovingWidgets: Move all Gtk.Fixed cards
    }
    GroupDrag --> Idle: Pointer release (save positions to canvas_store)
```

---

## 3. Detailed Technical Architecture

### 3.1 Selection State & Bounding Math (`hud/window.py`)

In `HudWindow`:
- Add `self.selected_session_names: Set[str] = set()`
- Add `self._drag_mode: Optional[str] = None` (`"card_group"` or `"rubberband"`)
- Add `self._group_drag_origins: Dict[str, Tuple[int, int]] = {}` (mapping `session_name -> (start_x, start_y)`)
- Add `self._marquee_start: Tuple[int, int] = (0, 0)`
- Add `self.marquee_widget: Optional[Gtk.Box] = None` (styled selection overlay placed on `self.canvas`)

#### Marquee Bounding Box Intersection Formula:
A card with top-left `(cx, cy)` and dimensions `(CARD_WIDTH, CARD_HEIGHT)` intersects a marquee rectangle `(rx1, ry1)` to `(rx2, ry2)` where `min_rx = min(rx1, rx2)`, `max_rx = max(rx1, rx2)`, `min_ry = min(ry1, ry2)`, `max_ry = max(ry1, ry2)` if and only if:
```python
def intersects(cx: int, cy: int, cw: int, ch: int, min_rx: int, max_rx: int, min_ry: int, max_ry: int) -> bool:
    return not (cx + cw < min_rx or cx > max_rx or cy + ch < min_ry or cy > max_ry)
```

#### Group Drag Boundary Clamping Formula:
When dragging a cluster of $N$ cards with starting coordinates $(x_i, y_i)$, the maximum allowable negative offset is constrained by the card closest to the canvas edges:
```python
min_start_x = min(x for x, y in self._group_drag_origins.values())
min_start_y = min(y for x, y in self._group_drag_origins.values())

effective_dx = int(max(-min_start_x, offset_x))
effective_dy = int(max(-min_start_y, offset_y))
```
Every card in the cluster moves to:
$$\text{new\_x}_i = x_i + \text{effective\_dx}$$
$$\text{new\_y}_i = y_i + \text{effective\_dy}$$

---

### 3.2 Visual Styling & CSS (`hud/main.py`)

Add the following CSS rules to `AMC_CSS`:

```css
/* Selection Marquee Box */
.selection-marquee {
    background-color: rgba(53, 132, 228, 0.15);
    border: 1.5px solid rgba(53, 132, 228, 0.75);
    border-radius: 4px;
}

/* Selected Card Highlight */
.spatial-card.card-selected {
    outline: 2px solid #3584e4;
    outline-offset: -1px;
    box-shadow: 0 4px 14px rgba(53, 132, 228, 0.25);
}

/* Multi-drag group active elevation */
.spatial-card.card-group-dragging {
    opacity: 0.90;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
}
```

---

### 3.3 Gestures & Event Handling Flow (`hud/window.py`)

#### 1. Drag Begin (`on_drag_begin`):
1. Hit-test cards in reverse Z-order (topmost first) at `(start_x, start_y)`.
2. **If a card is hit**:
   - Check modifier keys via `gesture.get_current_event().get_modifier_state()`.
   - If `Gdk.ModifierType.SHIFT_MASK` or `CONTROL_MASK`:
     - Toggle hit card in `self.selected_session_names`.
   - Else:
     - If hit card is **already** in `self.selected_session_names`, keep current selection intact.
     - If hit card is **not** in `self.selected_session_names`, replace selection: `self.selected_session_names = {hit_card.session_name}`.
   - Set `self._drag_mode = "card_group"`.
   - Record start positions for all selected cards:
     ```python
     self._group_drag_origins = {
         name: (self.card_widgets[name]._current_x, self.card_widgets[name]._current_y)
         for name in self.selected_session_names if name in self.card_widgets
     }
     ```
3. **If empty canvas is hit**:
   - If neither Shift nor Ctrl is held: clear `self.selected_session_names`.
   - Set `self._drag_mode = "rubberband"`.
   - Record `self._marquee_start = (int(start_x), int(start_y))`.
   - Update all card widget visual styles (`card.set_selected(name in self.selected_session_names)`).

#### 2. Drag Update (`on_drag_update`):
1. **If `_drag_mode == "card_group"`**:
   - Check distance threshold (`hypot(offset_x, offset_y) >= 4.0`).
   - Claim sequence: `gesture.set_state(Gtk.EventSequenceState.CLAIMED)`.
   - Compute `effective_dx, effective_dy` with non-negative canvas bounds clamping.
   - For each card in `_group_drag_origins`:
     ```python
     card = self.card_widgets[name]
     card.add_css_class("card-group-dragging")
     nx = orig_x + effective_dx
     ny = orig_y + effective_dy
     self.canvas.move(card, nx, ny)
     card._current_x = nx
     card._current_y = ny
     ```
2. **If `_drag_mode == "rubberband"`**:
   - Check distance threshold (`>= 4.0`).
   - Claim sequence: `gesture.set_state(Gtk.EventSequenceState.CLAIMED)`.
   - Calculate marquee rect `(min_x, max_x, min_y, max_y)`.
   - Update or attach `self.marquee_widget` to `self.canvas`:
     ```python
     mw = max(1, max_x - min_x)
     mh = max(1, max_y - min_y)
     self.marquee_widget.set_size_request(mw, mh)
     self.canvas.move(self.marquee_widget, min_x, min_y)
     ```
   - Dynamically highlight intersecting cards in real time.

#### 3. Drag End (`on_drag_end`):
1. **If `_drag_mode == "card_group"`**:
   - Remove `.card-group-dragging` CSS class from all selected cards.
   - If drag was claimed / moved:
     - Save updated coordinates for all moved cards:
       ```python
       for name in self._group_drag_origins:
           if name in self.card_widgets:
               c = self.card_widgets[name]
               self.canvas_store.save_position(name, c._current_x, c._current_y)
       self._recompute_canvas_size()
       ```
2. **If `_drag_mode == "rubberband"`**:
   - Remove `self.marquee_widget` from `self.canvas`.
   - Finalize `self.selected_session_names` to all cards enclosed/intersected by the marquee.
   - Refresh `.card-selected` CSS class on all cards.
3. Reset `_drag_mode = None`, `_group_drag_origins.clear()`.

#### 4. Keyboard Controller (`Escape` Key):
- Bind `Escape` to clear `self.selected_session_names` and refresh card styles.

---

### 3.4 Card Widget Integration (`hud/window.py`)

In `SpatialCardWidget`:
- Add method `set_selected(self, selected: bool)`:
  ```python
  def set_selected(self, selected: bool):
      self._is_selected = selected
      if selected:
          self.add_css_class("card-selected")
      else:
          self.remove_css_class("card-selected")
  ```

---

## 4. Implementation Steps for Implementers

1. **CSS Definitions**:
   In [`hud/main.py`](../hud/main.py), add `.selection-marquee`, `.spatial-card.card-selected`, and `.spatial-card.card-group-dragging` CSS rules.

2. **Selection Methods in Card Widget**:
   In [`hud/window.py`](../hud/window.py), add `set_selected()` to `SpatialCardWidget`.

3. **Marquee & Group Drag Implementation**:
   In `HudWindow._setup_canvas_drag()`, implement the two-mode drag controller handling rubberband marquee and multi-card translation.

4. **Keyboard Deselection**:
   Ensure `Escape` clears selection if no popovers/dialogs are open.

5. **Unit Tests**:
   Add test cases in [`lab/test_selection.py`](../lab/test_selection.py) validating:
   - Marquee rectangle intersection calculations.
   - Multi-card bounding box clamping against `(0, 0)`.
   - Multiple position persistence in `CanvasStore`.

6. **Process Verification**:
   Bounce AMC GUI (`kill -TERM <pid>; amc &`) and verify manual rubberband selection, group movement, and click toggling.

---

## 5. Acceptance Criteria

- [ ] Dragging on empty canvas displays a Libadwaita-accented marquee rectangle.
- [ ] Releasing the marquee selects all cards intersecting the rectangle.
- [ ] Shift+click toggles individual cards in and out of the selection.
- [ ] Dragging any card in the selection moves all selected cards together without altering relative offsets.
- [ ] No card in the group can be dragged into negative canvas space (`x < 0`, `y < 0`).
- [ ] Positions of all moved cards persist in `canvas.json` and survive AMC restarts.
- [ ] Single clicking on empty canvas or pressing `Escape` clears the selection.
- [ ] All automated tests pass (`python3 -m unittest discover -s lab -p "test_*.py"`).
