# CURRENT.md — Live Project State & Repository Map

> Single entry point for a cold agent. Last updated: 2026-12-13.
> Standing rules: [`agents/AGENT-RULES.md`](AGENT-RULES.md:1).
> Mental model, architecture decisions, and settled designs: [`agents/STATE.md`](STATE.md:1).

---

## 1. Repository & Component Map

| Component | Path | Responsibility |
|---|---|---|
| **Hub Daemon** | [`hub/`](../hub) | Background daemon (`agent-hub.service`). Collects hook events over UNIX socket, reconciles `/proc` liveness, matches systemd cgroup scopes and Ptyxis tab UUIDs, manages desktop notifications and global auto-approve policy. |
| **HUD GUI** | [`hud/`](../hud) | GTK4 / Libadwaita Spatial Canvas (`amc`). Displays draggable 2D cards, state indicators, real-time activity peeks, Chrome-style crash restore banner, and tab jumping. |
| **Launcher & CLI** | [`ctl/`](../ctl) | `mch-tab`, `agent_launch_impl.py`, `agentctl`, `amc`, and `mch-bashrc`. Opens named tabs inside Ptyxis with `--resume` support and clean bash environments. |
| **Hook Shim** | [`hook/`](../hook) | Fast zero-dependency hook shim (`hub-hook`) capturing real CWDs, task UUIDs, and tool permission requests. |
| **Agent Configs** | [`agents.d/`](../agents.d) | TOML definitions for supported AI agents (`bob.toml`, `claude.toml`). |
| **Lab Unit Tests** | [`lab/`](../lab) | Automated test suite (`python3 -m unittest discover -s lab -p "test_*.py"`). |
| **Archive** | [`agents/archive/`](archive) | Historical spikes, design revisions (v1–v3), reviews, and completed task files. |

---

## 2. Active Tasks & Backlog

*(No active tasks pending — ready for next feature spike / roadmap item)*

---

## 3. Settled & Completed Milestones

1. **Single-Instance Window Activation & Dynamic Restore Visibility** (Completed 2026-12-14):
   - Dynamic visibility for header `[↺ Restore]` button: automatically hidden when no restorable sessions exist and surfaced only when crash recovery candidates are present.
   - Enforced `Gio.ApplicationFlags.FLAGS_NONE` single-instance D-Bus activation so launching AMC or clicking tray "Open Mission Control" raises and focuses the existing window (`self.window.present()`) instead of spawning duplicate processes.
   - Clean, icon-only AppIndicator in the top panel (no text print).
   - Streamlined AppIndicator tray dropdown menu to only essential controls: **🚀 Open Agent Mission Control**, **⚡ Auto-Approve policy toggle**, and **🔔 Sound Alerts toggle**.
   - Redesigned 16×16 symbolic status icons ([`data/icons/`](data/icons/)) to mirror the Adwaita squircle and overlapping spatial panels of the main AMC app icon.
2. **Multi-Card Rectangle Selection & Group Dragging** (Completed 2026-12-13):
   - Specification: [`agents/TASK-MULTI-CARD-SELECTION-AND-GROUP-DRAG.md`](TASK-MULTI-CARD-SELECTION-AND-GROUP-DRAG.md:1)
   - Rubberband marquee selection on empty canvas with real-time intersection highlighting.
   - Shift/Ctrl+click toggles, Escape / click-outside deselection.
   - Multi-card group translation preserving relative spatial offsets with non-negative bounds clamping (`x >= 0, y >= 0`).
   - Atomic multi-card coordinate persistence in `CanvasStore.save_positions()`.
   - Comprehensive test suite in [`lab/test_selection.py`](../lab/test_selection.py).
2. **Chrome-Style Session Restore & Synchronization** (Completed 2026-12-13):
   - `canvas.json` Schema v3 with `kind_source`, `cwd_verified`, validated `resume_id`, and `closed_by_user`.
   - Dynamic crash banner (`Adw.Banner`) and header `[↺ Restore]` button (`Ctrl+Shift+R`).
   - Modal preview dialog with checkboxes and per-row delete/forget buttons (`🗑️`).
   - Non-overlapping geometric collision avoidance placing new session cards in the first open slot.
   - Widen spatial cards (280×108px) with session name on dedicated full-width middle row.
2. **Ptyxis Native Tab Jumping & Calibrator** (Completed):
   - AT-SPI & D-Bus integration for 1-click focus switching to exact Ptyxis console tabs.
3. **Live Peek & Diagnostics** (Completed):
   - Live SQLite query of `bob.db` messages and Claude Code JSONL transcripts.
   - Real-time subshell child process command inspection (`_fetch_process_diagnostics`).
4. **Auto-Approve & Sound Alert Policy** (Completed):
   - Timed auto-approve (15m, 30m, 1h, 8h, or until disarmed) for permission requests with sound toggle.

---

## 3. How to Run & Validate

```bash
# Run unit test suite
python3 -m unittest discover -s lab -p "test_*.py"

# Restart background hub daemon
systemctl --user restart agent-hub.service

# Launch / restart AMC GUI
kill -TERM $(pgrep -f "hud/main.py") 2>/dev/null || true; sleep 0.5; /home/tomek/.local/bin/amc &
```
