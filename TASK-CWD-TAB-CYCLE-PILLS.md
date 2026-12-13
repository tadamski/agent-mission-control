# Task Specification: Ambiguous Directory Tab Completion with Candidate Pill Bar & Cycling

**Target Component**: `hud/window.py` (`HudWindow._on_new_session_clicked`), `hud/path_completion.py`  
**Role**: Architectural Specification for Implementation Squad  
**Status**: Ready for Implementation  

---

## 1. Problem Statement

When a user types an ambiguous path prefix (e.g. `/home/tomek/workspace/bo` or `~/workspace/EAP7-`) and presses `Tab`:
1. If candidates share no further common prefix (`bob-notification-spike/`, `bob-notify-hub/`, `boms/`), the input text remains unchanged.
2. The user has no visibility into what folder candidates exist and is stuck without opening a separate shell.

---

## 2. Proposed Solution (Option C: Hybrid Pill Bar + Tab Cycling)

When `Tab` is pressed on an ambiguous path:
1. **Candidate Pill Bar**: A compact, horizontal scrollable badge row appears directly below `cwd_entry` showing the matching folder names:
   ```
   Matches (3): [bob-notification-spike/] [bob-notify-hub/] [boms/]
   ```
2. **Tab Cycling**:
   - First `Tab`: Completes to common prefix (if any). If already at common prefix, highlights candidate 0 and fills it in `cwd_entry`.
   - Subsequent `Tab` presses: Cycles forward through candidate 1, 2, ... wrapping around.
   - `Shift+Tab`: Cycles backward through candidates.
   - Active candidate pill receives highlighted styling (e.g. `suggested-action` or distinct border).
3. **Auto-Dismissal & Committing**:
   - Typing any new character, deleting text, clicking outside, or submitting the dialog dismisses the pill bar.
   - Clicking a pill directly with the mouse populates it into `cwd_entry` and updates the text.

---

## 3. Architecture & State Management

### 3.1 Completion Engine Return Schema (`hud/path_completion.py`)

Update `complete_directory_path` (or add `get_directory_completion_state`) to return structured data:

```python
@dataclass
class CompletionResult:
    completed_text: Optional[str]      # Full path string if unique or extended prefix found
    candidates: List[str]              # List of directory names (e.g. ["bob-notification-spike/", "bob-notify-hub/", "boms/"])
    parent_dir_display: str            # Display base prefix (e.g. "~/workspace/" or "/home/tomek/workspace/")
```

### 3.2 Cycle State Tracker (`hud/window.py`)

A state dictionary bound to `cwd_entry`:
```python
cycle_state = {
    "active": False,
    "base_text": "",                   # The initial text typed before cycling started (e.g. "~/workspace/bo")
    "parent_prefix": "",               # e.g. "~/workspace/"
    "candidates": [],                  # e.g. ["bob-notification-spike/", "bob-notify-hub/", "boms/"]
    "index": -1                        # Currently selected candidate index
}
```

### 3.3 UI Widget Structure

Directly beneath `cwd_box`, insert a collapsible `Gtk.Box` (or `Gtk.ScrolledWindow`):

```
+------------------------------------------------------------------------+
| cwd_box: [ Gtk.Entry: ~/workspace/bob-notify-hub/ ] [ 📁 Browse ]     |
+------------------------------------------------------------------------+
| pills_box (visible only when candidates > 1):                          |
| [pill 0: bob-notification-spike/]  [★ pill 1: bob-notify-hub/]  [pill 2: boms/] |
+------------------------------------------------------------------------+
```

Each pill is a `Gtk.Button` with CSS class `flat` (and `suggested-action` when selected).

---

## 4. Key Event Controller Logic

Inside the key event controller on `cwd_entry`:

```python
def on_cwd_key_pressed(controller, keyval, keycode, state):
    is_tab = keyval == Gdk.KEY_Tab
    is_shift_tab = keyval == Gdk.KEY_ISO_Left_Tab

    if is_tab or is_shift_tab:
        text = cwd_entry.get_text()

        # If already cycling candidates
        if cycle_state["active"] and cycle_state["candidates"]:
            delta = -1 if is_shift_tab else 1
            cycle_state["index"] = (cycle_state["index"] + delta) % len(cycle_state["candidates"])
            chosen = cycle_state["candidates"][cycle_state["index"]]
            new_path = cycle_state["parent_prefix"] + chosen
            cwd_entry.set_text(new_path)
            cwd_entry.set_position(-1)
            _update_pill_highlights()
            return Gdk.EVENT_STOP

        # New Tab press: query completion engine
        res = get_directory_completion_state(text)
        if not res or not res.candidates:
            _dismiss_pills()
            return Gdk.EVENT_STOP

        if len(res.candidates) == 1:
            # Unique match: fill and dismiss pills
            cwd_entry.set_text(res.parent_dir_display + res.candidates[0])
            cwd_entry.set_position(-1)
            _dismiss_pills()
            return Gdk.EVENT_STOP

        # Multiple candidates: check if common prefix extends text
        if res.completed_text and res.completed_text != text:
            cwd_entry.set_text(res.completed_text)
            cwd_entry.set_position(-1)

        # Show candidate pill bar and initialize cycle state
        cycle_state["active"] = True
        cycle_state["base_text"] = text
        cycle_state["parent_prefix"] = res.parent_dir_display
        cycle_state["candidates"] = res.candidates
        cycle_state["index"] = 0 if res.completed_text == text else -1

        _render_pills(res.candidates, cycle_state["index"])
        return Gdk.EVENT_STOP

    # Any other key press resets cycling and hides pills
    if cycle_state["active"] and keyval not in (Gdk.KEY_Shift_L, Gdk.KEY_Shift_R):
        _dismiss_pills()

    return Gdk.EVENT_PROCEED
```

---

## 5. Verification & Acceptance Checklist

- [ ] **Ambiguity Display**: Typing `~/workspace/bo` + `Tab` opens the pill bar showing `bob-notification-spike/`, `bob-notify-hub/`, `boms/`.
- [ ] **Forward Cycling**: Successive `Tab` presses cycle forward through the candidates, updating `cwd_entry` text in-place.
- [ ] **Reverse Cycling**: `Shift+Tab` cycles backwards through candidates.
- [ ] **Click Selection**: Clicking any candidate pill selects it and updates the entry.
- [ ] **Clean Dismissal**: Typing another character or backspacing automatically removes the pill bar.
- [ ] **Unique Match Bypass**: If a prefix matches only 1 folder (e.g. `~/workspace/bob-not`), it completes immediately with trailing `/` without showing pills.
