# STATE.md — Architecture & Mental Model for Agent Mission Control (AMC)

> Authoritative architectural decisions and mental model for AMC.
> Standing rules: [`agents/AGENT-RULES.md`](AGENT-RULES.md:1).
> Live state & repo map: [`agents/CURRENT.md`](CURRENT.md:1).

---

## 1. System Overview & Problem Statement

When running multiple AI coding agents (IBM Bob, Claude Code) and interactive bash terminals simultaneously across Linux workspaces:
1. **Inefficient Attention Management**: Terminals lack visible notifications when an agent asks for tool permissions or finishes a turn.
2. **Context Loss & Interruption**: Terminal crashes, reboots, or accidental closures lose session context, directory paths, and active conversation tasks.
3. **Tab Clutter & Context Switching**: Finding the exact tab running a specific agent among dozens of terminal tabs is slow and error-prone.

Agent Mission Control (`amc`) solves these with:
- A **Freeform 2D Spatial Canvas (HUD)** with draggable session cards and live status emblems.
- **1-Click Native Tab Jumping** to the exact Ptyxis tab via AT-SPI / D-Bus.
- **Deep Agent Activity Peek** showing live user prompts, assistant thoughts, active tools, and child process commands.
- **Chrome-Style Session Restore & Crash Recovery** for exact conversation and working directory resumption without command re-execution.
- **Centralized Auto-Approve & Sound Policy** for background agents.

---

## 2. Core Architecture & Data Flow

```mermaid
flowchart TD
    subgraph TerminalTabs [Ptyxis Console Tabs]
        Tab1[Bob Session: mch-tab]
        Tab2[Claude Session: mch-tab]
        Tab3[Shell Session: mch-tab]
    end

    subgraph HookShim [Fast Hook Shim]
        Hook[hub-hook / native agents]
    end

    subgraph HubDaemon [Hub Daemon: agent-hub.service]
        Socket[(hub.sock)]
        Reconciler[Liveness Reconciler]
        Calibrator[Scope / AT-SPI Calibrator]
        NotifMgr[Notification & Sound Manager]
        Registry[registry.json]
    end

    subgraph HUD [AMC GUI: amc / hud.main]
        StateClient[HudStateClient]
        CanvasStore[CanvasStore: canvas.json v3]
        SpatialGrid[2D Gtk.Fixed Canvas]
        PeekPop[Live Activity Peek Inspector]
        Banner[Adw.Banner Crash Recovery]
    end

    TerminalTabs -->|Hook Events / Datagrams| Hook
    Hook -->|UNIX Datagram| Socket
    Socket --> HubDaemon
    Reconciler --> Registry
    Calibrator --> Registry
    Registry --> StateClient
    StateClient --> SpatialGrid
    CanvasStore --> SpatialGrid
    CanvasStore --> Banner
    PeekPop -.->|Direct Read| DB[(~/.bob/db/bob.db / ~/.claude/)]
```

---

## 3. Settled Architectural Decisions

### 3.1 Session Restore (`canvas.json` Schema v3)
- Keyed on session **name** (stable across restarts).
- `kind`: Strictly `"bob"`, `"claude"`, `"shell"`, or `"unknown"`.
- `kind_source`: `"observed"` vs `"unknown"`.
- `cwd_verified`: `bool` (verified via `/proc/<pid>/cwd` or launch argv).
- `resume_id`: 32-char hex task ID for Bob, canonical UUID for Claude, `null` for Shell.
- `closed_by_user`: `true` on clean `_on_close_clicked` / `SessionEnd` / EOF; `false` on unexpected death.
- **Chrome's Rule**: Cleanly closed tabs are never offered for restore. Only uncleanly terminated tabs are restore candidates.

### 3.2 2D Canvas Layout & Card Ergonomics
- Card dimensions: `CARD_WIDTH = 280px`, `CARD_HEIGHT = 108px`, with `20px` margins.
- **Three-Row Card Structure**:
  - **Top Row**: State indicator (spinner / checkmark / warning), brand icon badge, and close button (`✕`).
  - **Middle Row**: Full-width session name label (no truncation or crowding).
  - **Bottom Row**: Summary / permission text on left, action buttons (`✏️`, `📁`, `👁️`, `🚀`) on right.
- **Slot Allocation**: Geometric collision detection ensures new session cards automatically land in the first open, non-overlapping spot.

```text
┌──────────────────────────────────────────────────────────┐
│  [State Indicator]               [Brand Icon] [Close ✕]  │  ← Top Row: Status emblem (⚙️/⚠️/✓) & tab close
│  Session Name Label (Full-Width)                         │  ← Middle Row: Unconstrained title text
│  Status / Permission Subtitle     [✏️] [📁] [👁️] [🚀]    │  ← Bottom Row: Live info & 1-click jump/peek
└──────────────────────────────────────────────────────────┘
```

### 3.3 Native 1-Click Tab Jumping
- Uses AT-SPI to locate the Ptyxis window and focus the exact tab by name and UUID.
- If uncalibrated, Jump button shows disabled with tooltip `"Tab not identified yet..."` (never fails silently).

### 3.4 Live Peek Activity Inspector
- Directly inspects `~/.bob/db/bob.db` (read-only SQLite) for Bob's latest user prompt and assistant thoughts.
- Inspects `~/.claude/projects/` JSONL files for Claude's active thoughts.
- Inspects `/proc/<pid>/task/*/children` for active foreground shell commands.

---

## 4. Failure Modes & Debugging Runbook

| Symptom | Cause | Resolution |
|---|---|---|
| Card Jump button disabled | Tab UUID not yet calibrated | Tab is calibrated automatically after a command finishes in it while unfocused. Run any command in the tab. |
| Restore banner doesn't appear | Session was marked `closed_by_user: true` or unverified CWD | Use the header `[↺ Restore]` button or `Ctrl+Shift+R` to inspect restorable sessions. |
| Hub daemon not reachable | `agent-hub.service` stopped | Run `systemctl --user restart agent-hub.service`. |
| Ptyxis tab title not matching | Subshell overrode title | `ctl/mch-bashrc` enforces the locked session title in bash `PROMPT_COMMAND`. |
