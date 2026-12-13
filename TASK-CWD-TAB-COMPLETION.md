# Task Specification: In-Entry Directory Tab Completion for Mission Control HUD

**Target Component**: `hud/window.py` (`HudWindow._on_new_session_clicked`)  
**Role**: Architectural Specification for Implementation Squad  
**Status**: Ready for Implementation  

---

## 1. Objective

Provide shell-like (`cd <Tab>`) path completion inside the **Working Directory** text entry of the Mission Control HUD "New Session" dialog (`Ctrl+N`), allowing developers to quickly navigate and complete folder paths using the keyboard without needing the mouse or file picker dialog.

---

## 2. Requirements & Behavior

### 2.1 Trigger & Key Interception
- Attach a `Gtk.EventControllerKey` with propagation phase `CAPTURE` (or `TARGET`) to `cwd_entry`.
- Intercept `Gdk.KEY_Tab` and `Gdk.KEY_ISO_Left_Tab`.
- When `Tab` is pressed while focused inside `cwd_entry`:
  - If text is present, attempt directory completion and return `Gdk.EVENT_STOP` (preventing focus movement to the next widget).
  - If text is empty, fill with default `~/workspace/` (or `~/`) and return `Gdk.EVENT_STOP`.

### 2.2 Path Resolution & Expansion
- **Tilde Preservation**:
  - `~/work` expands internally to `/home/user/work*` for scanning, but the text displayed in the entry preserves the `~/` prefix.
- **Directory-Only Matches**:
  - Only folders (`entry.is_dir(follow_symlinks=True)`) are matched. Regular files, sockets, and broken links are filtered out.
- **Hidden Directory Guard**:
  - Folders starting with `.` (e.g. `.git/`, `.cache/`) are ignored unless the search token explicitly begins with `.`.
- **Trailing Slash Appending**:
  - A single unique folder match must automatically append a trailing `/` so that immediate subsequent `Tab` presses navigate into subdirectories.

### 2.3 Multiple Candidates (Longest Common Prefix)
- If multiple directories match the prefix (e.g., `~/workspace/EAP7-1` matches `EAP7-1051/`, `EAP7-1770/`, `EAP7-1824/`):
  - Complete the text to the **longest common prefix** (e.g. `~/workspace/EAP7-1`).
  - Move the cursor to the end of the entry (`entry.set_position(-1)`).

---

## 3. Implementation Blueprint

### Helper Function Structure (`hud/path_completion.py` or inline in `hud/window.py`):

```python
def complete_directory_path(current_text: str) -> Optional[str]:
    """Given a partial directory path string, returns the completed path.
    
    - Preserves ~/ prefix if present.
    - Appends trailing '/' on unique directory match.
    - Resolves to longest common prefix if multiple matches exist.
    """
    if not current_text:
        return "~/workspace/" if os.path.isdir(os.path.expanduser("~/workspace")) else "~/"

    has_tilde = current_text.startswith("~")
    expanded = os.path.expanduser(current_text)

    # Determine parent directory and search prefix
    if current_text.endswith(os.sep):
        parent_dir = expanded
        prefix = ""
    else:
        parent_dir = os.path.dirname(expanded) or "."
        prefix = os.path.basename(expanded)

    if not os.path.isdir(parent_dir):
        return None

    try:
        candidates = []
        for entry in os.scandir(parent_dir):
            if not entry.is_dir(follow_symlinks=True):
                continue
            name = entry.name
            if not prefix.startswith(".") and name.startswith("."):
                continue
            if name.startswith(prefix):
                candidates.append(name)
    except OSError:
        return None

    if not candidates:
        return None

    if len(candidates) == 1:
        completed_name = candidates[0] + os.sep
    else:
        # Longest common prefix among matches
        common = os.path.commonprefix(candidates)
        if not common or common == prefix:
            return None
        completed_name = common

    # Reconstruct path preserving tilde
    if current_text.endswith(os.sep):
        new_expanded = os.path.join(parent_dir, completed_name)
    else:
        new_expanded = os.path.join(parent_dir, completed_name)

    if has_tilde:
        home = os.path.expanduser("~")
        if new_expanded.startswith(home):
            return "~" + new_expanded[len(home):]

    return new_expanded
```

### Key Event Controller Wiring in `HudWindow._on_new_session_clicked`:

```python
key_ctrl = Gtk.EventControllerKey()

def on_key_pressed(controller, keyval, keycode, state):
    if keyval in (Gdk.KEY_Tab, Gdk.KEY_ISO_Left_Tab):
        text = cwd_entry.get_text()
        completed = complete_directory_path(text)
        if completed:
            cwd_entry.set_text(completed)
            cwd_entry.set_position(-1)
        return Gdk.EVENT_STOP  # Inhibit default focus shift
    return Gdk.EVENT_PROCEED

key_ctrl.connect("key-pressed", on_key_pressed)
cwd_entry.add_controller(key_ctrl)
```

---

## 4. Verification & Test Checklist

- [ ] **Tilde Expansion**: Typing `~/w` + `Tab` completes to `~/workspace/` without turning into `/home/tomek/...`.
- [ ] **Chained Traversal**: Typing `~/workspace/b` + `Tab` completes to `~/workspace/bob-notify-hub/`.
- [ ] **Ambiguous Matches**: Typing prefix matching multiple folders extends to their common prefix.
- [ ] **Trailing Slash**: Ensures trailing `/` is present for single directory match.
- [ ] **Empty Input**: Pressing `Tab` on blank input fills `~/workspace/` or `~/`.
- [ ] **Focus Safety**: Normal `Tab` navigation on other dialog fields (`Name`, `Type`, `Command`) still works unchanged.
