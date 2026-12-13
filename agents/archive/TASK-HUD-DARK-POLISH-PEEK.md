# Task Specification: HUD Modern Dark Theme Polish, Rocket Jump Icons & Rich Terminal Peek

**Target Components**: `hud/main.py`, `hud/window.py`, `hud/icons.py`, `hud/canvas_store.py`  
**Role**: Architectural Specification for Implementation Squad  
**Status**: Ready for Implementation  

---

## 1. Problem Statement

1. **Dark theme is "dull"**: Flat gray backgrounds without depth, contrast, or glowing state accents.
2. **Missing distinctive icons**: The jump button is a plain generic arrow instead of a vivid action icon (e.g. 🚀 Rocket).
3. **Terminal Peek is broken & too small**:
   - Printed mock metadata (`TTY: /dev/pts/0 ...`) instead of real session activity.
   - Fixed at a tiny 420×220px box that is unreadable.

---

## 2. Objective & Detailed Design

### 2.1 Sleek Modern Dark Theme CSS (`hud/main.py`)

Replace dull CSS with a high-contrast Carbon/Obsidian glassmorphic palette:

```css
/* Deep Obsidian Canvas Background */
window.background {
    background-color: #0c0d10;
}

/* Spatial Agent Cards */
.spatial-card {
    background: linear-gradient(145deg, #1b1c22, #131418);
    border-radius: 12px;
    border: 1px solid rgba(255, 255, 255, 0.08);
    padding: 10px 12px;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.4);
    transition: all 120ms ease;
}

.spatial-card:hover {
    background: linear-gradient(145deg, #22232a, #18191f);
    border-color: #3584e4;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.6);
}

.card-waiting {
    border: 1.5px solid #e01b24;
    background: linear-gradient(145deg, rgba(224, 27, 36, 0.15), rgba(20, 10, 12, 0.95));
    box-shadow: 0 0 16px rgba(224, 27, 36, 0.3);
}

.card-working {
    border: 1.5px solid #3584e4;
    background: linear-gradient(145deg, rgba(53, 132, 228, 0.12), rgba(12, 16, 22, 0.95));
    box-shadow: 0 0 12px rgba(53, 132, 228, 0.2);
}

.card-done {
    border: 1.5px solid #26a269;
    background: linear-gradient(145deg, rgba(38, 162, 105, 0.1), rgba(10, 18, 14, 0.95));
}

/* Action Buttons */
.card-btn {
    border-radius: 6px;
    padding: 3px 6px;
    font-size: 0.9em;
}

.jump-btn-urgent {
    background-color: #e01b24;
    color: #ffffff;
    font-weight: bold;
}

.jump-btn-urgent:hover {
    background-color: #c01c28;
}

/* Rich Monospace Terminal Peek Popover */
.terminal-peek-window {
    background: #0d0e11;
    border: 1px solid #2d2e35;
    border-radius: 10px;
    box-shadow: 0 12px 32px rgba(0, 0, 0, 0.7);
    padding: 12px;
}

.terminal-peek-header {
    font-family: monospace;
    font-size: 0.82em;
    color: #78a9ff;
    padding-bottom: 6px;
    border-bottom: 1px solid #22232a;
    margin-bottom: 8px;
}

.terminal-peek-text {
    font-family: "IBM Plex Mono", "Source Code Pro", monospace;
    font-size: 0.86em;
    color: #f4f4f4;
    line-height: 1.4;
}
```

---

### 2.2 Distinct Icon Buttons with Rockets & Tooltips (`hud/window.py`)

Card header and action bar buttons:

1. **Jump Button (Rocket Action)**:
   - Icon: `media-playback-start-symbolic` or Rocket emoji `🚀` label / custom vector.
   - For `card-waiting`, add class `jump-btn-urgent` or `suggested-action` so it glows red/amber.
   - Tooltip: `"🚀 Jump to Console Tab"`.
2. **Terminal Peek Button**:
   - Icon: `utilities-terminal-symbolic` / `view-paged-symbolic`.
   - Tooltip: `"👁️ Live Terminal Status Peek"`.
3. **Folder Button**:
   - Icon: `folder-symbolic`.
   - Tooltip: `"📁 Full Path: /home/tomek/workspace/... (Click to copy)"`.
4. **Rename Button**:
   - Icon: `document-edit-symbolic`.
   - Tooltip: `"✏️ Rename Session"`.

---

### 2.3 Rich, Large Terminal Live Peek Window (`640×360px`)

Instead of mock static strings, build a comprehensive live inspector from the session state and system context:

```python
def build_live_peek_content(sdata: dict) -> Tuple[str, str]:
    """Returns (header_summary, detailed_body_transcript)."""
    name = sdata.get("name") or sdata.get("id", "agent")
    agent_kind = (sdata.get("agent_kind") or sdata.get("kind", "agent")).upper()
    cwd = sdata.get("cwd", "unknown")
    pid = sdata.get("pid", 0)
    status = sdata.get("status", "WORKING")
    tty = sdata.get("tty", "pts")

    header = f"[{agent_kind}] {name}  ·  PID {pid}  ·  {tty}\n📁 {cwd}"

    body_lines = []
    body_lines.append(f"● Agent Status: {status}")

    # Inspect waits / tool calls
    waits = sdata.get("outstanding_waits", {})
    if waits:
        body_lines.append("\n⚠️ PENDING USER APPROVAL / INPUT:")
        for w_type, items in waits.items():
            for item in items:
                tool = item.get("tool_name") or w_type
                summary = item.get("summary", "")
                body_lines.append(f"  ▶ Tool: {tool}")
                if summary:
                    body_lines.append(f"    Command/Args: {summary}")

    summary_text = sdata.get("summary")
    if summary_text:
        body_lines.append(f"\n📋 Last Event Summary:\n  {summary_text}")

    # Process inspection
    if pid and os.path.exists(f"/proc/{pid}"):
        try:
            with open(f"/proc/{pid}/cmdline", "rb") as f:
                cmd = f.read().replace(b"\x00", b" ").decode("utf-8", errors="replace").strip()
                if cmd:
                    body_lines.append(f"\n⚙️ Process Command:\n  $ {cmd[:120]}")
        except Exception:
            pass

    return header, "\n".join(body_lines)
```

In `_build_peek_popover`:
- `scroller.set_size_request(640, 360)` (spacious, high-visibility popover).
- Uses header label + monospace text view.

---

## 3. Mandatory Final Verification Protocol

Before finishing the task, the squad **MUST** run:

```bash
python3 -m py_compile hud/*.py hub/*.py
pkill -f 'hud/main' || true
killall mch 2>/dev/null || true
/home/tomek/.local/bin/mch &
systemctl --user restart agent-hub.service
```

---

## 4. Acceptance Criteria

- [ ] **Polished Dark Glassmorphism**: Cards feature dark gradients, glowing borders, and obsidian backdrop.
- [ ] **Rocket Jump Button**: Jump button features rocket action icon/styling with urgent red glow when waiting.
- [ ] **Large Terminal Peek (`640×360px`)**: Hovering over peek icon reveals full session details, active tool/command, PID, and CWD.
- [ ] **Working Service & HUD**: `mch` and `agent-hub.service` restarted and verified.
