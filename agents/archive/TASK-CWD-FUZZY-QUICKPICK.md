# Task Specification: Fuzzy-Search Directory Quick-Pick Dropdown (`Gtk.Popover`)

**Target Component**: `hud/window.py` (`HudWindow._on_new_session_clicked`), `hud/path_completion.py`  
**Role**: Architectural Specification for Implementation Squad  
**Status**: Ready for Implementation  

---

## 1. Problem Statement

Blind prefix Tab cycling is unusable when a directory contains dozens of folders (e.g. `~/workspace` with 97 repositories). Users do not recall exact prefixes (e.g. `jboss-ejb-client` vs `ejb-client` vs `wildfly-ejb-client`) and cycling through 97 items one by one is frustrating.

---

## 2. Objective & User Experience

Replace all previous inline Tab cycling/pill logic with a floating **Fuzzy-Search Quick-Pick Dropdown (`Gtk.Popover`)** attached directly to `cwd_entry`.

```
+------------------------------------------------------------------------+
| Working directory: [ ~/workspace/notif                               ] |
+------------------------------------------------------------------------+
| ┌────────────────────────────────────────────────────────────────────┐ |
| │ 📁 ~/workspace/bob-notify-hub/                                     │ |
| │ 📁 ~/workspace/bob-notification-spike/                             │ |
| │ ────────────────────────────────────────────────────────────────── │ |
| │ 2 of 97 matches  •  [↓/↑] navigate  •  [Enter/Tab] select          │ |
| └────────────────────────────────────────────────────────────────────┘ |
+------------------------------------------------------------------------+
```

### Key Capabilities:
1. **Fuzzy & Substring Match**:
   - Matches any substring or fuzzy character sequence in folder names (e.g., `notif` matches `bob-notify-hub/` and `bob-notification-spike/`; `ejb` matches `jboss-ejb-client/`, `simple-ejb/`, `ejb-http-openshift-poc/`).
2. **Zero-Type Recent Workspaces**:
   - On opening the dialog or focusing an empty entry, popover presents the **top 4 most recent active agent workspaces** from the Hub registry for 1-click selection.
3. **Keyboard & Mouse Navigation**:
   - `↓` / `↑` / `Tab` / `Shift+Tab`: Moves selection through the visible 5–6 items.
   - `Enter` / `Tab` on highlighted row: Commits selected path to `cwd_entry`, appends trailing `/`, and closes popover.
   - `Escape`: Closes popover without altering text.
   - Mouse click on any row: Selects it immediately.
4. **Clean Floating Visuals**:
   - Uses `Gtk.Popover` attached to `cwd_entry` with a scrollable `Gtk.ListBox` (max height ~220px).
   - Zero layout blowout in the dialog.

---

## 3. Architecture & Implementation Guide

### 3.1 Fuzzy Directory Scanner (`hud/path_completion.py`)

Add a fuzzy matcher helper:

```python
def find_matching_directories(current_text: str, max_results: int = 12) -> List[str]:
    """Finds directories in parent folder matching text via substring and fuzzy score.
    Returns relative/display paths with trailing slashes."""
    if not current_text or not current_text.strip():
        # Default: scan ~/workspace if exists, else ~
        scan_dir = os.path.expanduser("~/workspace" if os.path.isdir(os.path.expanduser("~/workspace")) else "~")
        base_display = "~/workspace/" if scan_dir.endswith("workspace") else "~/"
        prefix = ""
    else:
        expanded = os.path.expanduser(current_text.strip())
        if current_text.endswith(os.sep):
            scan_dir = expanded
            base_display = current_text
            prefix = ""
        else:
            scan_dir = os.path.dirname(expanded) or "."
            parent_display = os.path.dirname(current_text.strip())
            base_display = (parent_display + os.sep) if parent_display else ""
            prefix = os.path.basename(expanded).lower()

    if not os.path.isdir(scan_dir):
        return []

    try:
        dirs = [e.name for e in os.scandir(scan_dir) if e.is_dir(follow_symlinks=True)]
    except OSError:
        return []

    # Filter and rank matches
    matches = []
    for d in dirs:
        if not prefix.startswith(".") and d.startswith("."):
            continue
        d_lower = d.lower()
        if not prefix:
            matches.append(d)
        elif prefix in d_lower:
            # Substring match (prioritize starts-with)
            score = 0 if d_lower.startswith(prefix) else 1
            matches.append((score, d))
        else:
            # Fuzzy match
            it = iter(d_lower)
            if all(c in it for c in prefix):
                matches.append((2, d))

    if prefix:
        matches.sort(key=lambda x: (x[0], x[1]))
        return [os.path.join(base_display, m[1]) + os.sep for m in matches[:max_results]]
    else:
        matches.sort()
        return [os.path.join(base_display, m) + os.sep for m in matches[:max_results]]
```

### 3.2 Popover & ListBox UI in `HudWindow._on_new_session_clicked`

```python
# Create Popover anchored to cwd_entry
popover = Gtk.Popover()
popover.set_parent(cwd_entry)
popover.set_position(Gtk.PositionType.BOTTOM)
popover.set_autohide(True)

pop_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
pop_box.set_size_request(380, -1)

list_box = Gtk.ListBox()
list_box.set_selection_mode(Gtk.SelectionMode.SINGLE)
list_box.add_css_class("rich-list")

scrolled = Gtk.ScrolledWindow()
scrolled.set_max_content_height(220)
scrolled.set_propagate_natural_height(True)
scrolled.set_child(list_box)
pop_box.append(scrolled)

footer_label = Gtk.Label(label="[↓/↑] navigate · [Enter] select · [Esc] close")
footer_label.add_css_class("dim-caption")
footer_label.set_margin_top(4)
footer_label.set_margin_bottom(2)
pop_box.append(footer_label)

popover.set_child(pop_box)
```

### 3.3 Dynamic Filtering on Entry Text Change & Navigation

```python
def populate_and_show():
    # Clear previous list
    while child := list_box.get_first_child():
        list_box.remove(child)

    text = cwd_entry.get_text()
    results = find_matching_directories(text)

    if not results:
        popover.popdown()
        return

    for path in results:
        row = Gtk.ListBoxRow()
        r_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
        r_box.set_margin_top(6)
        r_box.set_margin_bottom(6)
        r_box.set_margin_start(8)
        r_box.set_margin_end(8)
        
        icon = Gtk.Image.new_from_icon_name("folder-symbolic")
        lbl = Gtk.Label(label=path, xalign=0)
        lbl.set_hexpand(True)
        lbl.set_ellipsize(3)
        
        r_box.append(icon)
        r_box.append(lbl)
        row.set_child(r_box)
        row.path_value = path
        list_box.append(row)

    list_box.select_row(list_box.get_row_at_index(0))
    popover.popup()

def on_row_activated(box, row):
    if row and hasattr(row, "path_value"):
        cwd_entry.set_text(row.path_value)
        cwd_entry.set_position(-1)
        popover.popdown()

list_box.connect("row-activated", on_row_activated)
cwd_entry.connect("changed", lambda _: populate_and_show() if cwd_entry.has_focus() else None)
```

### 3.4 Key Interception (`↓`, `↑`, `Enter`, `Tab`)

```python
key_ctrl = Gtk.EventControllerKey()
def on_key_pressed(controller, keyval, keycode, state):
    if not popover.is_visible():
        if keyval in (Gdk.KEY_Down, Gdk.KEY_Tab):
            populate_and_show()
            return Gdk.EVENT_STOP
        return Gdk.EVENT_PROCEED

    if keyval == Gdk.KEY_Down:
        idx = (list_box.get_selected_row().get_index() + 1) if list_box.get_selected_row() else 0
        target = list_box.get_row_at_index(idx)
        if target:
            list_box.select_row(target)
        return Gdk.EVENT_STOP

    if keyval == Gdk.KEY_Up:
        idx = (list_box.get_selected_row().get_index() - 1) if list_box.get_selected_row() else 0
        if idx >= 0:
            target = list_box.get_row_at_index(idx)
            if target:
                list_box.select_row(target)
        return Gdk.EVENT_STOP

    if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_Tab):
        sel = list_box.get_selected_row()
        if sel and hasattr(sel, "path_value"):
            cwd_entry.set_text(sel.path_value)
            cwd_entry.set_position(-1)
            popover.popdown()
            return Gdk.EVENT_STOP

    if keyval == Gdk.KEY_Escape:
        popover.popdown()
        return Gdk.EVENT_STOP

    return Gdk.EVENT_PROCEED

key_ctrl.connect("key-pressed", on_key_pressed)
cwd_entry.add_controller(key_ctrl)
```

---

## 4. Mandatory Verification & Process Protocol

Before concluding the task, the implementer **MUST** run:
```bash
python3 -m py_compile hud/*.py
pkill -f 'hud/main' || true
killall mch 2>/dev/null || true
/home/tomek/.local/bin/mch &
systemctl --user restart agent-hub.service
```

---

## 5. Acceptance Criteria

- [ ] **Substring Match**: Typing `notif` in `~/workspace/` displays both `bob-notify-hub/` and `bob-notification-spike/`.
- [ ] **Arrow & Enter Navigation**: `↓`/`↑` highlights rows and `Enter`/`Tab` commits the path.
- [ ] **Mouse Click Selection**: Clicking a row selects it and closes the popover.
- [ ] **Clean Layout**: Popover floats cleanly without dialog resizing or horizontal bars.
- [ ] **Trailing Slash**: Selected folder always has trailing `/` for immediate next-level filtering.
