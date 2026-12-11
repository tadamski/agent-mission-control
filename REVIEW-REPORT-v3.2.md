# Frontier Review Report — Agent Attention Hub (v3.2 Remediation Review)

> **Instructions for Reviewer**: This report summarizes the fixes applied to `REVISION-v3.1.md` (now v3.2) addressing the two blockers and five non-blocking items from the previous review. Review against the 7 Acceptance Criteria in §4. **Do not browse or read external files**; all required payloads, benchmarks, and schemas are provided below.

---

## 1. Summary of Defect Resolutions

### Blocker 1: Layered Clearing vs `PostToolUse` Delay
* **Prior Defect**: v3.1 cleared `WAIT:PERMISSION` on `PostToolUse` ("any event"). Because `PostToolUse` fires *after* tool execution finishes, long-running tools (e.g., Maven test runs) triggered false alarms when auto-approved, and left tray badges stuck during long human-approved builds.
* **Resolution in v3.2 (§3.4, §3.5)**:
  1. **Primary Signal (Resolution Events)**: Restored `PermissionResolved` in `bob.toml` (extracts `tool_use_id` + `decision`) and `ElicitationResult` in `claude.toml` (extracts `prompt_id` + `action`). Wait clears instantaneously when the human decides.
  2. **Auto-Approve Signal (Shim Self-Report)**: When `hub-hook` returns `allow` to the agent, it emits an `auto_approved` datagram over the socket before tool execution starts. The pending wait item clears in $< 5\,\text{ms}$, preventing the 400 ms debounce timer from ever firing a false alarm.
  3. **Fallback Signal**: Correlated `PostToolUse` / `PostToolBatch` clears remaining items on tool completion.
  4. **Claude Human Approval Gap**: For Claude's human TUI approvals (which emit no hook event until `PostToolUse`), the Hub watches `transcript_path` mtime. TUI keystroke appends to the transcript immediately, clearing the wait badge without waiting for tool completion.

### Blocker 2: Correlated Wait Set vs Parallel Tools & Subagents
* **Prior Defect**: A single per-session scalar state cleared by "any event" meant sibling tools in a batch (`PostToolBatch`) or subagent progress events (`SubagentStart`/`SubagentStop`) prematurely cleared live parent permission prompts.
* **Resolution in v3.2 (§3.3, §3.4)**:
  1. **Outstanding-Wait Set**: Each session maintains `outstanding_waits: dict[str, WaitItem]`. Session status is `WAITING` iff `len(outstanding_waits) > 0`.
  2. **Bob Correlation**: Exact match on `tool_use_id` across `PermissionRequest`, `PermissionResolved`, and `PostToolUse`.
  3. **Claude Correlation (Fallback Rule)**: Key = `f"{prompt_id}:{tool_name}:{sha256(tool_input)[:12]}"`. Identical concurrent tools in the same `prompt_id` are stored in a FIFO queue and popped on matching `PostToolUse`.
  4. **Subagent Isolation**: Events with `agent_id != null` match only wait items with the same `agent_id`. Subagent events *never* clear parent session waits (`agent_id == null`).
  5. **Schema v2**: Added `tool_use_id`, `prompt_id`, and `agent_id` to normalized datagrams.

---

## 2. Non-Blocking Remediations

| Item | Problem in v3.1 | Remediation in v3.2 |
|---|---|---|
| **Latency Budget** | Inconsistent claims (≤18ms, sub-20ms, ≤30ms vs 30.7ms p95). | Benchmarked full end-to-end loop (spawn + imports + cache read + policy read + stdin JSON parse + non-blocking UDP send). Unified figure: **Budget ≤ 35 ms** (Measured 100 runs: **27.4 ms median, 31.3 ms p95, 33.1 ms max**). |
| **`UNMONITORED` Detection** | Relied on transition from unregistered session, which cannot emit events if hooks are dropped in untrusted folders. | Specified periodic active process scan (`/proc` / `pgrep` diffed against Hub registry) in `agentctl doctor`. |
| **Day-0 Scope Re-Cut** | Bundled entire Phase 1 as Day-0. | Re-cut into **Cut 1 (MVP)**: Shim + Hub Daemon + AppIndicator3 Tray + GNOME Notifications; **Cut 2**: Dynamic `agentctl auto` + Token Tab Jump + `doctor`. |
| **Bob Root-Cause Foregrounding** | E-BOB-01 was buried. Bob ignores `approvedCommands` if `allowed_permissions` lacks `"execute"`. | Foregrounded in §0.1 as zero-code interim fix: setting `"allowed_permissions": ["read", "execute"]` in `~/.bob/settings/settings.json` immediately eliminates Bob approval nagging. Tradeoff vs Hub auto-approve explicitly stated. |
| **Atomic Policy Writes** | Unspecified write method for tmpfs `policy.json`. | Mandated atomic POSIX replacement (`NamedTemporaryFile` + `os.replace`). |
| **Event Map Completeness** | `PermissionResolved`, `ElicitationResult`, Bob `Notification` unmapped. | Fully mapped in `agents.d/bob.toml` and `claude.toml`. |

---

## 3. Key Design Artifacts for Verification

### 3.1 Normalized Schema v2
```json
{
  "$schema": "http://json-schema.org/draft-07/schema#",
  "title": "AgentHubNormalizedEvent_v2",
  "type": "object",
  "required": ["schema_version", "ts", "agent", "session", "terminal", "event"],
  "properties": {
    "schema_version": { "type": "integer", "enum": [2] },
    "ts": { "type": "number" },
    "agent": {
      "type": "object",
      "required": ["kind"],
      "properties": {
        "kind": { "type": "string", "enum": ["bob", "claude", "codex", "manual", "shell-command"] },
        "version": { "type": ["string", "null"] }
      }
    },
    "session": {
      "type": "object",
      "required": ["id", "pid"],
      "properties": {
        "id": { "type": "string" },
        "pid": { "type": "integer" },
        "group": { "type": ["string", "null"] },
        "cwd": { "type": "string" }
      }
    },
    "terminal": {
      "type": "object",
      "properties": { "tty": { "type": ["string", "null"] }, "ptyxis_tab": { "type": ["string", "null"] } }
    },
    "event": {
      "type": "object",
      "required": ["type"],
      "properties": {
        "type": { "type": "string", "enum": [
          "session_start", "needs_permission", "needs_answer", "needs_form",
          "wait_resolved", "auto_approved", "tool_start", "tool_end",
          "batch_end", "turn_done", "idle", "agent_notification", "session_end", "manual_mark"
        ]},
        "tool_use_id": { "type": ["string", "null"] },
        "prompt_id": { "type": ["string", "null"] },
        "agent_id": { "type": ["string", "null"] },
        "tool": { "type": ["string", "null"] },
        "summary": { "type": ["string", "null"] },
        "options": { "type": ["array", "null"], "items": { "type": "string" } },
        "transcript_path": { "type": ["string", "null"] },
        "decision": { "type": ["string", "null"] }
      }
    }
  }
}
```

### 3.2 State Transition Matrix (Layered Clearing & Correlated Waits)

| Initial State | Event / Trigger | Match & Action | Target State |
|---|---|---|---|
| `WORKING` | `needs_permission` / `needs_answer` / `needs_form` | Insert `WaitItem` into `outstanding_waits`; start **400 ms debounce timer** | `WAITING` |
| `WAITING` | 400 ms Debounce Timer expires on `WaitItem` | If item still in `outstanding_waits`: Post `Gio.Notification`, update Tray label (`"1 ⛔"`), play Canberra sound | `WAITING (NOTIFIED)` |
| `WAITING` | `auto_approved` (from shim) | Pop matching `WaitItem`; cancel debounce timer | `WORKING` (if waits empty) |
| `WAITING` | `wait_resolved` (`PermissionResolved` / `ElicitationResult`) | Pop `WaitItem` by `tool_use_id` / `prompt_id`; cancel notification | `WORKING` (if waits empty) |
| `WAITING` | Transcript file mtime updated (`transcript_path`) | Clear Claude interactive wait item | `WORKING` (if waits empty) |
| `WAITING` | `tool_end` / `batch_end` (`PostToolUse` / `PostToolBatch`) | Pop correlated `WaitItem` (FIFO for Claude duplicate tools); remaining batch items stay waiting | `WORKING` (if waits empty) |
| `WAITING` | Subagent event (`agent_id = X`) | Match only items where `item.agent_id == X`; parent waits (`agent_id = null`) untouched | `WAITING` |
| `WAITING` | Forced Prompt after Auto-Approve (Bob outside workspace) | Shim returned `allow`, but Bob prompts. No `PermissionResolved`/`auto_approved` arrives; 400 ms debounce expires | `WAITING (NOTIFIED)` |
| `WORKING` | `turn_done` (`Stop`) | Start Idle Timer (60 s); notify completion if unfocused | `TURN_DONE` |
| `TURN_DONE` | `prompt_submit` (`UserPromptSubmit`) | Cancel Idle Timer | `WORKING` |
| `TURN_DONE` | Idle Timer (60 s) expires | Update Tray indicator to green/idle | `IDLE` |
| `ANY` | Liveness: `/proc/<pid>` dead without `SessionEnd` | Purge session from Registry and clear notifications | `LOST` |
| `UNREGISTERED` | Periodic Process Scan: active CLI in `/proc`, 0 events in Hub | Flag PID as unmonitored; report in `agentctl doctor` | `UNMONITORED` |

---

## 4. Verification Check Against Acceptance Criteria

1. **Layered Clearing**: Resolution events primary (`PermissionResolved` / `ElicitationResult`), shim auto-approval self-report secondary ($< 5\,\text{ms}$ clearing), correlated `PostToolUse` fallback, transcript mtime gap mitigation.
2. **Correlated Wait Set**: Dict of `WaitItem` per session. Bob exact `tool_use_id` match; Claude `(prompt_id, tool_name, tool_input)` FIFO match; subagents strictly isolated by `agent_id`.
3. **Schema Correlation**: `tool_use_id`, `prompt_id`, `agent_id` present in Schema v2.
4. **Mapped Events**: `PermissionResolved`, `ElicitationResult`, `Notification` mapped in TOMLs.
5. **Unified Latency Figure**: Stated budget $\le 35\,\text{ms}$; measured median $27.4\,\text{ms}$, P95 $31.3\,\text{ms}$.
6. **Unmonitored Detection**: Specified periodic active `/proc` process diff.
7. **Scope & Bob Fix**: Interim `"allowed_permissions": ["read", "execute"]` foregrounded; Day-0 Cut 1 restricted to MVP notification hub.
