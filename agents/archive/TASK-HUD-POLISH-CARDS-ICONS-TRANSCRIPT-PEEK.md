# Task Specification: HUD Spatial Polish — Card Subtitles, Scaled Brand Icons & Live Terminal Activity Peek

**Target Components**: `hud/window.py`, `hud/icons.py`, `hud/main.py`  
**Role**: Architectural Specification for Implementer Squad  
**Status**: Ready for Implementation  

---

## 1. Problem Statement & User Feedback

1. **Card Brand Icons Too Small**:
   - The IBM Bob and Anthropic Claude brand icons in the session card header are currently rendered at 18px, making them hard to distinguish against the dark card surface.
2. **Redundant "Turn completed / Idle" Subtitle Text**:
   - Session cards currently display `"Turn completed / Idle"` when an agent is done. The status indicator circle (green emblem) already clearly signals completion. The subtitle text creates unnecessary visual clutter.
3. **Card Action Buttons Consistency**:
   - Ensure all card action buttons have clear, distinct, polished symbolic icons and accurate tooltips:
     - 📁 **Folder**: `folder-symbolic` — copies full CWD to clipboard.
     - ✏️ **Rename**: `document-edit-symbolic` — opens quick rename popover/dialog.
     - 👁️ **Peek**: `utilities-terminal-symbolic` — opens the live terminal activity & transcript peek popover on hover/click.
     - 🚀 **Jump**: Rocket action button (`🚀`) with high-visibility urgent pulse when waiting for approval.
4. **Rich Live Terminal Activity & Context Peek**:
   - The peek popover currently only shows minimal static metadata.
   - It must display rich live session context:
     - Agent header (kind, name, PID, TTY, CWD).
     - Current agent state & pending tool approval arguments/summary.
     - Active running subprocess tree (inspecting `/proc/<pid>/task/<pid>/children` for active builds, tests, or CLI commands).
     - Recent hook trace / activity history from `$XDG_RUNTIME_DIR/agent-hub/hook-trace.log`.
     - Generous popover viewport (`680×380px`) with clean dark monospace typography.

---

## 2. Detailed Technical Specifications

### 2.1 Brand Icon Scaling (`hud/icons.py`, `hud/window.py`)

- In `hud/window.py`:
  ```python
  icon_w = create_agent_icon_widget(agent_kind, pixel_size=24)
  ```
- In `hud/icons.py`: Ensure SVG viewBox (24×24) and high-DPI texture rendering cleanly scale up to 24px without blur or clipping.

---

### 2.2 Subtitle Cleaning (`hud/window.py`)

In `SpatialCardWidget.update_data(self, sdata)`:
- Only display subtitle text when:
  1. An active wait exists (`outstanding_waits` contains pending permissions, questions, or elicitation dialogs), e.g. `⚠️ [PERMISSION] Bash: git commit -m ...`
  2. A non-agent shell command row has a specific execution result summary.
- For all other states (`WORKING`, `TURN_DONE`, `IDLE`), set:
  ```python
  self.summary_label.set_text("")
  self.summary_label.set_tooltip_text(None)
  ```
  *(The spinner and status icons communicate state cleanly without text clutter).*

---

### 2.3 Live Terminal Activity & Context Inspection (`hud/window.py`)

Enhance `build_live_peek_content(sdata: dict) -> Tuple[str, str]`:

```python
def build_live_peek_content(sdata: dict) -> Tuple[str, str]:
    """Builds rich live terminal activity & context for the HUD peek popover."""
    name = sdata.get("name") or sdata.get("id", "agent")
    agent_kind = (sdata.get("agent_kind") or sdata.get("kind", "agent")).upper()
    cwd = sdata.get("cwd", "unknown")
    pid = sdata.get("pid", 0)
    status = sdata.get("status", "WORKING")
    tty = sdata.get("tty") or "pts"

    header = f"[{agent_kind}] {name}  ·  PID {pid}  ·  {tty}\n📁 {cwd}"

    body_lines = [f"● Agent Status: {status}"]

    # 1. Pending Permissions / Questions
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

    # 2. Active Child Process Tree Inspection
    try:
        pid_int = int(pid or 0)
    except (TypeError, ValueError):
        pid_int = 0

    if pid_int and os.path.exists(f"/proc/{pid_int}"):
        # Check active child processes (e.g. running build, test, bash commands)
        children_dir = f"/proc/{pid_int}/task/{pid_int}/children"
        child_cmds = []
        if os.path.exists(children_dir):
            try:
                with open(children_dir, "r") as f:
                    child_pids = f.read().split()
                for c_pid in child_pids:
                    cmd_path = f"/proc/{c_pid}/cmdline"
                    if os.path.exists(cmd_path):
                        with open(cmd_path, "rb") as cf:
                            c_cmd = cf.read().replace(b"\x00", b" ").decode("utf-8", errors="replace").strip()
                        if c_cmd:
                            child_cmds.append(f"PID {c_pid}: {c_cmd[:100]}")
            except Exception:
                pass

        if child_cmds:
            body_lines.append("\n⚙️ Active Subprocess Tree:")
            for cc in child_cmds[:4]:
                body_lines.append(f"  $ {cc}")
        else:
            try:
                with open(f"/proc/{pid_int}/cmdline", "rb") as f:
                    main_cmd = f.read().replace(b"\x00", b" ").decode("utf-8", errors="replace").strip()
                if main_cmd:
                    body_lines.append(f"\n⚙️ Process Command:\n  $ {main_cmd[:120]}")
            except Exception:
                pass

    # 3. Recent Activity History / Hook Trace
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    trace_path = os.path.join(runtime_dir, "agent-hub", "hook-trace.log")
    if os.path.exists(trace_path):
        try:
            with open(trace_path, "r", encoding="utf-8", errors="replace") as f:
                lines = [line.strip() for line in f if line.strip()]
            
            # Filter lines relevant to this session (by name or pid)
            matched = [
                line for line in lines
                if name.lower() in line.lower() or (pid_int and str(pid_int) in line)
            ]
            if not matched:
                matched = lines[-6:]  # Fallback to last system-wide events
            else:
                matched = matched[-6:]

            if matched:
                body_lines.append("\n📋 Recent Event Activity:")
                for m in matched:
                    body_lines.append(f"  • {m[:110]}")
        except Exception:
            pass

    return header, "\n".join(body_lines)
```

---

### 2.4 Popover Geometry & Styling (`hud/window.py`, `hud/main.py`)

- In `SpatialCardWidget._build_peek_popover()`:
  - ScrolledWindow geometry: `scroller.set_size_request(680, 380)`
  - TextView wrap mode: `Gtk.WrapMode.WORD_CHAR`
- In `hud/main.py`:
  - Ensure `.terminal-peek-window` and `.terminal-peek-text` use deep Obsidian dark `#0d0e11` with `#78a9ff` headers and `#e0e2e8` text.

---

## 3. Mandatory Verification & Process Bounce

Every implementer must run:
1. `python3 -m py_compile hud/window.py hud/icons.py hud/main.py`
2. `systemctl --user restart agent-hub.service`
3. `pkill -f 'hud/main'; killall mch 2>/dev/null || true; sleep 0.3; mch &`
4. Verify:
   - Header icons are prominent 24px badges (Bob IDE, Claude).
   - Clean card bodies with no `"Turn completed / Idle"` text.
   - Hovering over `👁️` peek button displays large, rich live activity and subprocess context.
   - Jump button 🚀 works instantly on Wayland.
