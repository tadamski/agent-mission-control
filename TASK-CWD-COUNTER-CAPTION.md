# Task Specification: Minimalist Shell Counter Caption for Directory Tab Cycling

**Target Component**: `hud/window.py` (`HudWindow._on_new_session_clicked`), `hud/path_completion.py`  
**Role**: Architectural Specification for Implementation Squad  
**Status**: Ready for Implementation  

---

## 1. Problem Statement

The previous horizontal pill bar caused severe UI blowout in directories with many folders (e.g. `~/workspace` with 30+ items), creating an excessively long, horizontally scrolled list that is tedious and unreadable.

---

## 2. Objective & Solution (Option 1: Shell Counter Caption)

Replace the multi-pill horizontal bar with a **single, compact caption label** directly underneath `cwd_entry`.

### Visual Appearance:
```
+------------------------------------------------------------------------+
| [ Gtk.Entry: ~/workspace/bob-notify-hub/ ] [ 📁 Browse ]               |
+------------------------------------------------------------------------+
| 🔍 [ 2 / 5 ]  bob-notify-hub/    (Tab: next · Shift+Tab: prev)        |
+------------------------------------------------------------------------+
```

### Key Behaviors:
1. **Zero UI Bloat**: Exactly one line of dim helper text below the entry. No buttons, no horizontal scrolling.
2. **Tab Cycling**:
   - `Tab`: Advances to next candidate, updates `cwd_entry` text in-place, and updates counter: `[ 3 / 5 ] boms/`.
   - `Shift+Tab`: Moves to previous candidate: `[ 1 / 5 ] bob-notification-spike/`.
   - Wraps around seamlessly (`5 -> 1` and `1 -> 5`).
3. **Auto-Dismissal**:
   - Typing any character, pressing `Backspace`, clicking outside, or submitting the dialog clears and hides the caption immediately.
4. **Unique Match Bypass**:
   - If a prefix resolves to a single unique folder, it completes immediately with trailing `/` without showing the caption.

---

## 3. Implementation Steps for Squad

### 3.1 UI Setup in `HudWindow._on_new_session_clicked`
Remove `pills_scroll` / `pills_box`. Replace with a single helper label:

```python
# Minimalist completion status label
hint_label = Gtk.Label()
hint_label.set_halign(Gtk.Align.START)
hint_label.add_css_class("dim-caption")
hint_label.set_visible(False)
box.append(hint_label)
```

### 3.2 Key Controller Logic (`on_cwd_key_pressed`)

```python
cycle_state = {
    "active": False,
    "parent_prefix": "",
    "candidates": [],
    "index": -1
}

def update_hint():
    if not cycle_state["active"] or not cycle_state["candidates"]:
        hint_label.set_visible(False)
        return
    idx = cycle_state["index"] + 1
    total = len(cycle_state["candidates"])
    curr = cycle_state["candidates"][cycle_state["index"]]
    hint_label.set_text(f"🔍 [ {idx} / {total} ]  {curr}    (Tab: next · Shift+Tab: prev)")
    hint_label.set_visible(True)

def dismiss_hint():
    cycle_state["active"] = False
    cycle_state["candidates"] = []
    cycle_state["index"] = -1
    hint_label.set_text("")
    hint_label.set_visible(False)

def on_cwd_key_pressed(controller, keyval, keycode, state):
    is_tab = keyval == Gdk.KEY_Tab
    is_shift_tab = keyval == Gdk.KEY_ISO_Left_Tab

    if is_tab or is_shift_tab:
        text = cwd_entry.get_text()

        # If already cycling through candidates
        if cycle_state["active"] and cycle_state["candidates"]:
            delta = -1 if is_shift_tab else 1
            cycle_state["index"] = (cycle_state["index"] + delta) % len(cycle_state["candidates"])
            chosen = cycle_state["candidates"][cycle_state["index"]]
            new_path = cycle_state["parent_prefix"] + chosen
            cwd_entry.set_text(new_path)
            cwd_entry.set_position(-1)
            update_hint()
            return Gdk.EVENT_STOP

        # First Tab press: evaluate matches
        res = get_directory_completion_state(text)
        if not res or not res.candidates:
            dismiss_hint()
            return Gdk.EVENT_STOP

        if len(res.candidates) == 1:
            cwd_entry.set_text(res.parent_dir_display + res.candidates[0])
            cwd_entry.set_position(-1)
            dismiss_hint()
            return Gdk.EVENT_STOP

        # Multiple candidates: extend common prefix if possible
        if res.completed_text and res.completed_text != text:
            cwd_entry.set_text(res.completed_text)
            cwd_entry.set_position(-1)

        # Initialize cycle state
        cycle_state["active"] = True
        cycle_state["parent_prefix"] = res.parent_dir_display
        cycle_state["candidates"] = res.candidates
        cycle_state["index"] = 0 if res.completed_text == text else 0

        # Fill first candidate if common prefix was already reached
        if res.completed_text == text:
            first_choice = res.parent_dir_display + res.candidates[0]
            cwd_entry.set_text(first_choice)
            cwd_entry.set_position(-1)

        update_hint()
        return Gdk.EVENT_STOP

    # Reset cycling on typing or non-shift key presses
    if cycle_state["active"] and keyval not in (Gdk.KEY_Shift_L, Gdk.KEY_Shift_R):
        dismiss_hint()

    return Gdk.EVENT_PROCEED
```

---

## 4. Acceptance Criteria & Test Checklist

- [ ] **No Horizontal Scrollbar**: Entire dialog remains compact with zero horizontal overflow.
- [ ] **Counter Accuracy**: Caption displays exact `[ 1 / N ]` index and candidate name.
- [ ] **Bidirectional Navigation**: `Tab` cycles forward, `Shift+Tab` cycles backward.
- [ ] **Clean Input Reset**: Typing any letter dismisses the caption immediately.
- [ ] **Unique Match**: Completes directly with `/` and displays no caption.
