# Architecture Specification: Chrome-Style Session Restore for Agent Mission Control (AMC)

**Author:** AMC Architecture Squad  
**Reviewer:** Frontier Oracle  
**Status:** APPROVED (Phase 0: Capture & Hygiene; Phase 1: Sync; Phase 2: Restore UI)  
**Date:** 2026-12-13  
**Target Application:** `io.github.tadamski.AgentMissionControl` (`amc`)

---

## 1. Executive Summary & Goals

When running multiple AI coding agents and interactive shells across Fedora workspaces, interruptions (system reboot, terminal crash, `killall ptyxis`, power loss, or closing AMC) must not cause loss of session context or require manual recreation of tabs, directories, and agent resumption arguments.

This specification details a **unified, Chrome-like "Restore Previous Session" architecture** for Agent Mission Control with strict phase sequencing:

1. **Zero-Interruption Synchronization (Ptyxis Alive, AMC Restarted — Phase 1):**
   If AMC or its daemon restarts while Ptyxis tabs and agent processes are still running, AMC seamlessly discovers and re-synchronizes with all live processes, immediately mapping them to their persistent 2D spatial canvas coordinates without spawning duplicate tabs or interrupting running agents.

2. **Full Cold Crash Recovery (Reboot / Ptyxis Killed / Power Loss — Phase 2):**
   If terminal tabs and agent processes disappeared **without a clean `SessionEnd`**, AMC detects the uncleanly terminated session state upon launch and offers a non-intrusive Adwaita banner (`Adw.Banner`): *"Restore previous session? 3 tabs available: hub architect, hub oracle, wildfly tests"* with a `[Restore]` action that opens a modal preview with per-session checkboxes.

3. **Chrome's Clean Exit Rule (Unclean vs Clean Exit):**
   Sessions that exit cleanly (e.g. `exit` in shell, `SessionEnd` with prompt exit) are marked `closed_by_user: true` and are **never** offered for restore. Only sessions that died unexpectedly without a clean exit are restore candidates.

4. **Deep Agent State Resumption:**
   - **Bob Sessions:** Reopened in the verified working directory (`cwd`) with exact task resumption: `bob --resume <task_uuid>`.
   - **Claude Sessions:** Reopened in the verified working directory (`cwd`) with exact session resumption: `claude --resume <session_uuid>`.
   - **Shell Sessions:** Reopened in the verified working directory (`cwd`) as a clean, interactive bash shell (strictly **no** automatic re-execution of previous arbitrary shell commands).

5. **2D Spatial Canvas Integrity:**
   Restored cards immediately regain their exact `(x, y)` freeform coordinates on the spatial grid.

6. **UI Simplification & CLI Preservation:**
   - The "New Session" UI dialog is simplified to **Bob**, **Claude**, and **Shell**.
   - The CLI `--cmd` option in `agentctl new-tab` / `ctl/agent_launch_impl.py` is **preserved** for programmatic use, while keeping `command: null` in the persistent manifest.
   - The legacy "Restore Layout" modal button is removed and replaced by the Chrome-style crash banner and preview workflow.

---

## 2. Canvas Manifest Evolution (`canvas.json` Schema v3)

The persistent canvas store (`~/.config/agent-hub/canvas.json`) is upgraded to **Schema Version 3**, adding validated `resume_id`, strict `kind` enum, `closed_by_user` tracking, and manifest pruning.

### 2.1 Manifest Schema

```json
{
  "version": 3,
  "last_saved": "2026-12-13T15:30:00Z",
  "sessions": {
    "hub architect": {
      "x": 84,
      "y": 56,
      "kind": "bob",
      "cwd": "/home/tomek/workspace/bob-notify-hub",
      "resume_id": "3c7added5e6e586cda15e5f29d716834",
      "last_seen": "2026-12-13T15:24:18Z",
      "closed_by_user": false
    },
    "hub oracle": {
      "x": 77,
      "y": 46,
      "kind": "claude",
      "cwd": "/home/tomek/workspace/bob-notify-hub",
      "resume_id": "3b04fa5e-b86b-432a-b614-5b955c611580",
      "last_seen": "2026-12-13T15:20:26Z",
      "closed_by_user": false
    },
    "wildfly tests": {
      "x": 1322,
      "y": 681,
      "kind": "shell",
      "cwd": "/home/tomek/wildfly",
      "resume_id": null,
      "last_seen": "2026-12-13T15:20:26Z",
      "closed_by_user": false
    }
  }
}
```

### 2.2 Field Definitions & Format Invariants

| Field | Type | Invariant / Validation Rule |
|---|---|---|
| `x`, `y` | `int` | Clamped 2D canvas coordinates ($\ge 0$). |
| `kind` | `string` | Strictly one of: `"bob"`, `"claude"`, `"shell"`. |
| `cwd` | `string` | Absolute verified working directory. Never default to `$HOME` if session `cwd` is known. |
| `resume_id` | `string \| null` | **Bob:** strictly 32-char hex string (`^[0-9a-f]{32}$`).<br>**Claude:** strictly canonical UUID (`^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`).<br>**Shell:** `null`. Any invalid format is dropped/logged as `null`. |
| `last_seen` | `string` | ISO 8601 UTC timestamp of last activity. |
| `closed_by_user` | `bool` | Set to `true` on clean `SessionEnd` / shell exit; `false` while running. |

### 2.3 Legacy Upconversion & Pruning Migration

`CanvasStore.load()` applies deterministic migration:
- `manual` $\to$ `shell`
- `bob` $\to$ `bob`
- `claude` $\to$ `claude`
- `agent` with missing/ambiguous kind $\to$ excluded from restore candidate list (`kind: "unknown"`)
- `closed_by_user` defaults to `false` for active sessions, `true` for historical records
- **Pruning**: Entries with `last_seen` older than 14 days are automatically pruned from `canvas.json`.
- **One-Time Migration**: Initial Schema v3 load automatically cleans legacy junk sessions and retains only verified user sessions.

---

## 3. Dynamic Capture & Resumption Pipeline (Phase 0)

Accurate session resumption requires continuous, live capture of `cwd`, `kind`, and `resume_id` at runtime.

```mermaid
sequenceDiagram
    autonumber
    participant Agent as Agent (Bob / Claude / Shell)
    participant Hook as Fast Hook Shim (hub-hook)
    participant Hub as Hub Daemon (hub/main.py)
    participant Store as Canvas Store (canvas.json)
    participant HUD as AMC GUI (hud/main.py)

    Agent->>Hook: Hook Event (SessionStart / PreToolUse / Prompt / SessionEnd)
    Note over Hook: Validates cwd & extracts regex-validated resume_id
    Hook->>Hub: Normalized Datagram (with cwd, kind, resume_id, closed_by_user)
    Hub->>Hub: State Machine updates RegisteredSession
    Hub->>HUD: Registry sync over registry.json
    HUD->>Store: CanvasStore.sync_session_metadata() persists valid state
```

1. **Working Directory (`cwd`) Capture:**
   - Captured directly from the agent hook payload (`native_data.get("cwd")`), `/proc/<pid>/cwd`, or `~/.claude/sessions/<pid>.json`.
   - Never falls back to `$HOME` when the real process CWD is accessible.

2. **Bob Task UUID Validation:**
   - `native_data.get("session_id")` is validated against `^[0-9a-f]{32}$`.
   - Valid hex IDs are saved as `resume_id`.

3. **Claude Session UUID Validation:**
   - Claude's `sessionId` is extracted from `~/.claude/sessions/<pid>.json` or hook payloads and validated against the UUID pattern.
   - Note: The transient sessions directory is strictly a secondary live source; `peerToken` is **never** logged or persisted.

4. **Clean Exit Detection:**
   - On `SessionEnd` (Bob/Claude) or shell exit (SIGCHLD / process death after clean EOF), `closed_by_user` is set to `true` in `canvas.json`.

---

## 4. Startup & Recovery State Machine (Phases 1 & 2)

```mermaid
flowchart TD
    Start([AMC Application Launch]) --> LoadCanvas[Load canvas.json v3 & Prune Stale]
    LoadCanvas --> ReadRegistry[Read live registry & scan /proc]
    ReadRegistry --> CheckState{Are saved sessions<br/>alive in /proc?}

    CheckState -- All Alive (Phase 1) --> SyncOnly[Sync & Render Cards at x,y Coordinates<br/>No tabs spawned]
    CheckState -- Unclean Dead Sessions Found (Phase 2) --> CheckClosed{closed_by_user == false?}

    CheckClosed -- All cleanly closed --> NoBanner[Normal Clean Canvas]
    CheckClosed -- Unclean crashes exist --> ShowBanner[Display Adw.Banner:<br/>'Restore previous session? Names: A, B, C']

    ShowBanner --> UserChoice{User Action}
    UserChoice -- Click 'Restore' --> ShowPreview[Modal Preview Dialog with Checkboxes]
    UserChoice -- Click 'Dismiss' / Close --> KeepCurrent[Retain canvas coordinates;<br/>Hide Banner]

    ShowPreview -- Confirm Restore --> RestoreWorker[Spawn Restoration Worker Thread]
    RestoreWorker --> StaggerLoop[Iterate Selected Sessions with 500ms Delay]
    StaggerLoop --> CheckKind{Session Kind}

    CheckKind -- kind == 'bob' --> LaunchBob[Launch Ptyxis Tab:<br/>mch-tab --name Name --agent bob --resume UUID]
    CheckKind -- kind == 'claude' --> LaunchClaude[Launch Ptyxis Tab:<br/>mch-tab --name Name --agent claude --resume UUID]
    CheckKind -- kind == 'shell' --> LaunchShell[Launch Ptyxis Tab:<br/>mch-tab --name Name (cwd only, clean bash)]

    LaunchBob --> TrackResult[Track Success / Failure]
    LaunchClaude --> TrackResult
    LaunchShell --> TrackResult
    TrackResult --> StaggerLoop
    StaggerLoop -- Done --> FinalToast[Show Toast: 'Restored N of M session tab(s)']
```

### 4.1 Phase 1: Scenario A — Sync-on-Restart (No Spawn)
- When AMC restarts, `reconcile_liveness()` discovers all existing live PIDs and active Claude/Bob sessions.
- `CanvasStore.get_position(name)` retrieves the saved `(x, y)` coordinates.
- Cgroup scope tab-uuid memory is read; if a Ptyxis tab UUID is uncalibrated, Jump button shows disabled with clear tooltip rather than failing silently.
- Zero new tabs are opened.

### 4.2 Phase 2: Scenario B — Chrome-Style Restore Banner & Preview
- An `Adw.Banner` appears at the top of the HUD **only** when unclosed sessions (`closed_by_user == false`) died without a clean exit:
  - **Banner Text:** *"Restore previous session? 3 tabs available: hub architect, hub oracle, wildfly tests"*
  - **Action Button:** `[Restore]`
  - **Dismiss Button:** `[✕]`
- Clicking `[Restore]` opens a **Modal Preview Dialog** with per-session checkboxes (name, kind badge, verified CWD path).
- Clicking `[Confirm Restore]`:
  1. Hides banner and dialog.
  2. Spawns background worker thread staggering tab launches by 500ms.
  3. Skips any session already live (idempotency guard).
  4. Reports precise results: *"Restored 3 of 3 session tab(s)"* (or warns on failures).

---

## 5. Execution Pipeline & CLI Specifications

### 5.1 `ctl/mch-tab` CLI Arguments
`ctl/mch-tab` supports `--resume <id>`:

```bash
# Bob session with 32-char hex task ID
mch-tab --name "hub architect" --agent bob --resume 3c7added5e6e586cda15e5f29d716834

# Claude session with canonical UUID
mch-tab --name "hub oracle" --agent claude --resume 3b04fa5e-b86b-432a-b614-5b955c611580

# Clean interactive shell in CWD
mch-tab --name "wildfly tests"
```

- When `--agent bob --resume <uuid>` is passed:
  Executes `bob --resume <uuid>` in the specified `cwd`.
- When `--agent claude --resume <uuid>` is passed:
  Executes `claude --resume <uuid>` in the specified `cwd`.
- When no `--agent` is passed:
  Executes clean interactive bash with `--rcfile ctl/mch-bashrc -i` in `cwd`. Strictly no command execution.

### 5.2 UI Simplification
- In `hud/window.py`, the `New Session` dialog dropdown is simplified to:
  - `Agent: bob` (default)
  - `Agent: claude`
  - `Shell`
- `ctl/agent_launch_impl.py` retains `--cmd` for CLI/scripting compatibility.

---

## 6. Implementation Sequencing & Acceptance

### Phase 0: Capture & Hygiene (Current Work)
- [ ] Upgrade `hud/canvas_store.py` to Schema v3 with `resume_id` validation and 14-day pruning.
- [ ] Implement one-time migration to clean up legacy junk entries from `~/.config/agent-hub/canvas.json`.
- [ ] Fix real `cwd` capture across `ctl/mch-tab`, `hook/hub-hook`, and `hub/liveness.py`.
- [ ] Fix strict `kind` capture (`bob`, `claude`, `shell`).
- [ ] Fix `resume_id` capture (32-char hex for Bob, canonical UUID for Claude).
- [ ] Record `closed_by_user: true` on clean `SessionEnd` / EOF exit.
- [ ] Verify manually via CLI: `canvas.json` contains only live/clean sessions with valid CWDs and resume IDs.

### Phase 1: Scenario A (Sync & Jump Validation)
- [ ] Verify HUD restart cleanly re-binds running sessions at `(x, y)` without spawning tabs.
- [ ] Verify Ptyxis tab Jump buttons retain correct status or disabled hint.

### Phase 2: Scenario B (Restore Banner & Preview UI)
- [ ] Add `Adw.Banner` with session names to HUD canvas.
- [ ] Add preview dialog with checkboxes and per-row metadata.
- [ ] Add staggered launch worker with success/failure counting.
- [ ] Test cold recovery acceptance criteria: `killall ptyxis` $\to$ restore brings back all 4 sessions into exact conversations at exact coordinates.
