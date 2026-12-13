# Agent Attention Hub — Pluggable Terminal Backend Architecture & HUD
## Architectural Design Specification (v3.2)

**Date:** 2026-12-08  
**Target Platform:** Fedora 45 (GNOME Shell 51 / Wayland), Pluggable Terminal Backends (X11/Ptyxis, Ptyxis, Kitty), IBM Bob Shell 2.1.0, Claude Code 2.1.336+  
**Status:** Approved for Implementation (v3.2)

---

## 1. Executive Summary & Goals

**Jump-to-session is a MUST feature.** The previous dead-end approach of relying on `Gio.DesktopAppInfo.launch([], ctx)` has been replaced. `DesktopAppInfo.launch()` activates an *application*, not a specific window, and cannot guarantee which window GNOME raises.

### Key Architectural Shifts in v3.2:
1. **X11 / XWayland Exact Window Jump Backend (`hub/backends/x11.py`):**
   * Uses `xdotool windowactivate <win_id>` on XWayland terminal windows.
   * Empirically verified on GNOME Shell 51.1 Wayland to immediately pop the exact targeted window to the front over native Wayland windows.
2. **Window-per-Session Model:**
   * Each agent session runs in its own dedicated terminal window (e.g. `ptyxis -s -T "agent:<name>"` launched under `GDK_BACKEND=x11`).
   * Window-exact *is* session-exact (`exact_tab = true`).
3. **Window Hygiene (`skip_taskbar`, `skip_pager`):**
   * Upon window creation, the launcher applies `wmctrl -i -r <win_id> -b add,skip_taskbar,skip_pager`.
   * The window is completely hidden from the GNOME taskbar and window list, preventing desktop clutter, while remaining 100% activatable via `xdotool`. The HUD serves as the sole visual index.
4. **Ptyxis Native Wayland Driver Demoted:**
   * Native Wayland Ptyxis `DesktopAppInfo.launch()` is retained strictly as a non-exact application fallback.
5. **Decoupled GTK4 Mission Control HUD:**
   * Provides live visual session cards, global auto-approve/sound toggles, and single-click jump dispatch.

---

## 2. Verified Spikes Summary

### Spike 1: Ptyxis under `GDK_BACKEND=x11`
* **Test:** Ran `GDK_BACKEND=x11 ptyxis -s -T "agent:spiketest"` on GNOME Shell 51.1.
* **Outcome:** **PASSED**. Ptyxis created an XWayland window (`ptyxis.ptyxis`), visible to `wmctrl -l -p -x` and queryable via `xdotool search --name "agent:spiketest"`.

### Spike 2: Window Hygiene (`skip_taskbar`) & Activation
* **Test:** Launched titled X11 window, applied `wmctrl -i -r <win_id> -b add,skip_taskbar,skip_pager`, then ran `xdotool windowactivate <win_id>`.
* **Outcome:** **PASSED**. Both halves verified:
  1. `_NET_WM_STATE` gained `_NET_WM_STATE_SKIP_TASKBAR` and `_NET_WM_STATE_SKIP_PAGER`.
  2. `xdotool windowactivate` immediately brought the window to the front as the active window (`xdotool getactivewindow` matched target `win_id`).

### Spike 3: Title Stability vs. PID Matching
* **Test:** Evaluated whether child processes overwrite the title or if PID matching is required.
* **Outcome:** **PASSED**. When Ptyxis is started with `-T "agent:<name>"`, the window title remains deterministic. Process tree PID matching is implemented as a fallback in `X11Backend.locate()`.

---

## 3. Pluggable Terminal Backend Interface

```mermaid
graph TD
    subgraph HubCore["Hub Core / Jump Driver (hub/jump.py)"]
        Router["Terminal Backend Dispatcher"]
    end

    subgraph BackendInterface["Terminal Backend Interface (hub/backends/base.py)"]
        IFace["TerminalBackend (ABC)<br/>• locate(session) -> handle<br/>• focus(handle, session, ctx) -> bool<br/>• capabilities: exact_tab, requires_activation_context"]
    end

    subgraph Drivers["Pluggable Drivers (hub/backends/*.py)"]
        X11Drv["X11Backend (hub/backends/x11.py)<br/>• locate: x11_win_id or title/PID search<br/>• focus: xdotool windowactivate win_id<br/>• exact_tab = true"]
        KittyDrv["KittyBackend (hub/backends/kitty.py)<br/>• locate: session.kitty_window_id<br/>• focus: kitty @ focus-window --match id:N<br/>• exact_tab = true"]
        PtyxisDrv["PtyxisBackend (hub/backends/ptyxis.py)<br/>• locate: session.pid<br/>• focus: DesktopAppInfo.launch([], ctx)<br/>• exact_tab = false (App raise only)"]
    end

    Router --> IFace
    IFace <|-- X11Drv
    IFace <|-- KittyDrv
    IFace <|-- PtyxisDrv
```

### 3.1 Backend Capability Matrix

| Feature / Property | X11 Backend (`hub/backends/x11.py`) | Kitty Backend (`hub/backends/kitty.py`) | Ptyxis Backend (`hub/backends/ptyxis.py`) |
|---|---|---|---|
| **Primary Identifier** | `session.x11_win_id` (fallback: title / PID search) | `session.kitty_window_id` | `session.pid` |
| **`exact_tab` Capability** | **`true`** (Window-per-session exact raise) | **`true`** (Direct tab focus) | **`false`** (Non-exact app raise fallback) |
| **Focus Mechanism** | `xdotool windowactivate <win_id>` | `kitty @ --to unix:$SOCK focus-window --match id:N` | `GioUnix.DesktopAppInfo.launch([], ctx)` |
| **Window Hygiene** | `wmctrl -b add,skip_taskbar,skip_pager` | Native tab strip | Native tab strip |
| **Setup Requirement** | None (Stock Fedora `xdotool` & `wmctrl`) | `allow_remote_control socket-only` | None |
| **Security Surface** | Local XWayland socket | Local Unix domain socket (`0600`) | GIO D-Bus |

---

## 4. Driver Implementations

### 4.1 X11 Backend (`hub/backends/x11.py`)

```python
class X11Backend(TerminalBackend):
    name = "x11"
    exact_tab = True
    requires_activation_context = False

    def locate(self, session: RegisteredSession) -> Optional[int]:
        if getattr(session, "x11_win_id", None):
            return session.x11_win_id
        # Search by title: ^agent:<name>$
        res = subprocess.run(["xdotool", "search", "--name", f"^agent:{session.name}$"], capture_output=True, text=True)
        if res.returncode == 0 and res.stdout.strip():
            return int(res.stdout.strip().split()[-1])
        # Search by PID tree
        for p in get_process_tree_pids(session.pid):
            res = subprocess.run(["xdotool", "search", "--pid", str(p)], capture_output=True, text=True)
            if res.returncode == 0 and res.stdout.strip():
                return int(res.stdout.strip().split()[-1])
        return None

    def focus(self, handle: Any, session: RegisteredSession, ctx: Optional[Any] = None) -> bool:
        win_id = handle or self.locate(session)
        if not win_id:
            return False
        res = subprocess.run(["xdotool", "windowactivate", str(win_id)], capture_output=True)
        return res.returncode == 0
```

---

## 5. Window Launcher & Hygiene (`ctl/agent-launch` / `agentctl spawn`)

To ensure clean desktop organization without taskbar clutter:
1. Spawns standalone window: `GDK_BACKEND=x11 ptyxis -s -T "agent:<name>" -d "<cwd>" -- bash -c "<cmd>"`
2. Queries created X11 window ID: `xdotool search --name "^agent:<name>$"`
3. Hides window from taskbar and pager: `wmctrl -i -r <win_id> -b add,skip_taskbar,skip_pager`
4. Injects `AGENT_HUB_X11_WINID=<win_id>` into child environment.

---

## 6. Acceptance Criteria Verification

1. **No Non-Exact GIO Claims:** `DesktopAppInfo.launch()` is documented and treated purely as a non-exact fallback.
2. **`x11` Backend Implemented:** Implements `locate` and `focus` via `xdotool`, reporting `exact_tab = true`.
3. **Deterministic Titles & Window Launcher:** Dedicated launcher (`ctl/agent-launch` & `agentctl spawn`) creates standalone windows with deterministic titles (`agent:<name>`).
4. **Window Hygiene:** Both `skip_taskbar` and `skip_pager` are applied and verified.
5. **End-to-End Jump Verified:** Automated smoke test ([`lab/smoke_test.py`](workspace/bob-notify-hub/lab/smoke_test.py:1)) proves `jump_to_session` raises the exact window.
