# Research Report: OpenAI Codex CLI Integration for bob-notify-hub

**Document Version:** 1.0  
**Date:** 2026-12-04  
**Author:** Research Subagent  
**Target:** `bob-notify-hub` multi-agent notification & approval architecture  
**Source Baseline:** `github.com/openai/codex` @ commit `0192da5b9ba0973d6582a93de1a396e46d449cc4` (2026-12-04)  
**Evidence Labels:** `DOCS` (official documentation URL), `SOURCE` (repo file path & commit), `INFERENCE` (logical deduction).

---

## 1. Executive Summary

OpenAI's Codex CLI features a rich, multi-tiered integration surface that aligns remarkably well with the `bob-notify-hub` design. Specifically:

1. **Modern Lifecycle Hooks Engine:** Codex implements a comprehensive Claude/Codex-compatible hook subsystem supporting 14 event types—including `SessionStart`, `SessionEnd`, `UserPromptSubmit`, `PreToolUse`, `PermissionRequest`, `PostToolUse`, `Stop`, and `Interrupt`.
2. **First-Class Live Auto-Approve:** Just like IBM Bob Shell, Codex's `PermissionRequest` hook fires *before* prompting the user and synchronously blocks waiting for hook stdout. A hook handler returning `{"continue": true, "hookSpecificOutput": {"hookEventName": "PermissionRequest", "decision": {"behavior": "allow"}}}` skips the terminal prompt entirely. This allows `bob-notify-hub`'s external, mode-file-driven auto-approve architecture (§8 of DESIGN.md) to work seamlessly with Codex sessions.
3. **Question & Elicitation Observability:** Model follow-up questions (`request_user_input` tool) and MCP elicitations can be intercepted via `PreToolUse` (with matcher `^request_user_input$`) or terminal notification mechanisms.
4. **Process & Terminal Topology:** Command hooks run as child processes (`$PPID` points to `codex`), allowing the shim to resolve the terminal tty via `/proc/$PPID/fd/0` and the Ptyxis cgroup scope via `/proc/$PPID/cgroup`.
5. **Multiple Complementary Sinks:** In addition to lifecycle hooks, Codex provides legacy `notify = [...]` for turn completion, TUI terminal notifications (OSC 9 / OSC 777 / BEL), non-interactive JSONL event streams (`codex exec --json`), an App-Server JSON-RPC protocol, OpenTelemetry OTLP exports, and structured session rollout logs (`~/.codex/sessions/**/*.jsonl`).

---

## 2. Detailed Findings by Research Question

### X1: External Integration Mechanisms

Codex CLI provides several mechanisms for external integration:

#### 1. Legacy `notify` Configuration
- **SOURCE:** `codex-rs/hooks/src/legacy_notify.rs:17-45`, `codex-rs/core/src/config/mod.rs:835-845` @ `0192da5`
- **DOCS:** `https://developers.openai.com/codex/config-reference`
- **Behavior:** Configured via `notify = ["command", "arg1", ...]` in `config.toml`. When an agent turn finishes, Codex executes the command, passing a JSON string as the final argv argument (`$1` or `$N`), with stdin/stdout/stderr disconnected (`Stdio::null()`).
- **Events Supported:** Single event type: `agent-turn-complete`.
- **Payload Schema:**
  ```json
  {
    "type": "agent-turn-complete",
    "thread-id": "b5f6c1c2-1111-2222-3333-444455556666",
    "turn-id": "12345",
    "cwd": "/path/to/project",
    "client": "codex-tui",
    "input-messages": ["User prompt text"],
    "last-assistant-message": "Response summary"
  }
  ```
- **Limitation:** Does NOT fire on approval requests or questions; fires only on turn completion. Marked in source comments as legacy/backward-compatibility path.

#### 2. Modern Lifecycle Hooks Subsystem
- **SOURCE:** `codex-rs/protocol/src/protocol.rs:1815-1845`, `codex-rs/hooks/src/schema.rs`, `codex-rs/hooks/src/engine/command_runner.rs` @ `0192da5`
- **DOCS:** `https://developers.openai.com/codex/config-advanced#lifecycle-hooks`
- **Supported Event Names (14 types):**
  - `SessionStart` (startup, resume, clear, compact, fork)
  - `SessionEnd` (exit, termination)
  - `UserPromptSubmit` (user prompt entered)
  - `PreToolUse` (tool invocation requested by model)
  - `PermissionRequest` (approval requested before guardian or user prompt)
  - `PostToolUse` (tool execution finished)
  - `PreCompact` / `PostCompact` (context compaction)
  - `SubagentStart` / `SubagentStop` (multi-agent delegation)
  - `Stop` (agent turn finished)
  - `Interrupt` (turn aborted by user)
  - `PreModelRequest` / `PostModelRequest` (LLM request boundaries)
- **Execution Model:**
  - Handlers can be `command` (CLI binary/script) or `mcp_tool` (MCP tool call).
  - Configurable as synchronous (`async = false`, default) or asynchronous (`async = true`).
  - Inputs passed via **JSON on stdin**; outputs read via **JSON on stdout**.
  - Timeouts configurable (`timeout` in seconds, defaults to 600s, clamped for `SessionEnd`/`Interrupt` to 1–3s).
  - Can return decisions: `PermissionRequest` can return `allow` or `deny`; `PreToolUse` can return `approve` or `block`; `UserPromptSubmit` and `Stop` can return `block`.

#### 3. TUI Terminal Notifications (`tui.notifications`)
- **SOURCE:** `codex-rs/tui/src/notifications/mod.rs`, `codex-rs/tui/src/chatwidget/notifications.rs`, `codex-rs/config/src/types.rs:800-870` @ `0192da5`
- **Behavior:** TUI emits desktop escape sequences directly to the terminal stdout.
- **Config:** Under `[tui]` in `config.toml`:
  - `notifications = true` (or array `["agent-turn-complete", "approval-requested", "plan-mode-prompt", "async-question"]` or `false`).
  - `notification_method = "auto" | "osc9" | "osc777" | "bel"` (default `"auto"`).
  - `notification_condition = "unfocused" | "always"` (default `"unfocused"`).
- **Terminal Capabilities:** On VTE/Ptyxis terminals, auto mode detects that VTE does not support OSC 9 and falls back to BEL (`\x07`), unless explicit `notification_method = "osc777"` or `"osc9"` is configured.

#### 4. `codex exec --json` Event Stream
- **SOURCE:** `codex-rs/exec/src/exec_events.rs:1-60`, `codex-rs/exec/src/event_processor_with_jsonl_output.rs` @ `0192da5`
- **DOCS:** `https://developers.openai.com/codex/noninteractive`
- **Behavior:** Non-interactive batch mode emitting newline-delimited JSON (JSONL) on stdout.
- **Emitted Events:** `thread.started`, `turn.started`, `turn.completed`, `turn.failed`, `item.started`, `item.updated`, `item.completed`, `error`.
- **Fit for Hub:** Perfect for headless/automated runs, but distinct from interactive TUI sessions in terminal tabs.

#### 5. App Server Protocol (`codex app-server`)
- **SOURCE:** `codex-rs/app-server-protocol/`, `codex-rs/app-server/` @ `0192da5`
- **Behavior:** Bi-directional JSON-RPC protocol over stdio, WebSocket, or TCP. Used by IDE extensions (VS Code), GUI wrappers, and remote control.
- **Protocol Capabilities:**
  - Client sends `turn/start`, `turn/interrupt`, `thread/start`, etc.
  - Server sends notifications: `item.started`, `item.completed`, `turn.completed`, `hook.started`, `hook.completed`, `fs/changed`.
  - Server issues requests to Client: `execCommandApproval`, `applyPatchApproval`, `permissionsRequestApproval`, `toolRequestUserInput`, `mcpServerElicitationRequest`.

#### 6. OpenTelemetry (OTEL) Export
- **SOURCE:** `codex-rs/otel/README.md`, `codex-rs/otel/src/config.rs` @ `0192da5`
- **Config:** Configured via `[otel]` in `config.toml` (supports OTLP HTTP/gRPC).
- **Capabilities:**
  - Emits traces, metrics, and logs (`codex.skill_invocation`, `codex.session_started`, latency metrics).
  - Optional logs: `otel.log_agent_responses = true` emits `codex.agent_response`; `otel.log_guardian_assessments = true` emits `codex.guardian_assessment`.
  - Intended for backend observability and enterprise auditing rather than local IPC signaling.

#### 7. Session Rollout Logs (`~/.codex/sessions/`)
- **SOURCE:** `codex-rs/rollout/src/recorder.rs`, `codex-rs/history/src/rollout_payload.rs` @ `0192da5`
- **File Location:** `~/.codex/sessions/YYYY/MM/DD/rollout-YYYY-MM-DDTHH-MM-SS-<thread_id>.jsonl` (and zstd-compressed `.jsonl.zst`).
- **Contents:** JSONL stream of `SessionMeta`, `ResponseItem`, `TurnContext`, `EventMsg`, `TokenUsageRecord`.
- **Viability for Tailing:** Files are appended to incrementally. However, file system watcher latency and format complexity make log-tailing strictly a secondary fallback compared to direct hook invocation.

---

### X2: Approval Model & Runtime Interactivity

- **SOURCE:** `codex-rs/protocol/src/protocol.rs:1186-1230`, `codex-rs/protocol/src/protocol.rs:1273-1315`, `codex-rs/hooks/src/events/permission_request.rs:1-120` @ `0192da5`

#### 1. Approval Policy Values (`AskForApproval`)
- `unless-trusted` / `untrusted`: Commands require approval unless an explicit execpolicy rule allows them.
- `on-request` (default, alias `on-failure`): The model/tool decides when approval is required (e.g. destructive actions, writes, security boundaries).
- `never`: Never ask the user. Disallowed actions fail immediately and return failure to the model.
- `granular`: Fine-grained boolean switches for individual approval classes:
  - `sandbox_approval`: Allow sandbox escalation prompts.
  - `rules`: Allow prompts from `execpolicy` rules.
  - `skill_approval`: Allow prompts from skill execution.
  - `request_permissions`: Allow prompts from the `request_permissions` tool.
  - `mcp_elicitations`: Allow MCP user input requests.

#### 2. Sandbox Modes (`SandboxPolicy`)
- `danger-full-access` (CLI flag `--dangerously-bypass-approvals-and-sandbox` / `--yolo`): Full filesystem and network access without sandbox isolation.
- `read-only`: Read-only disk access, optional outbound network.
- `workspace-write` (default): Read-write access to current working directory (`cwd`) and explicit writable roots, with isolated /tmp.
- `external-sandbox`: Process runs inside an external container/sandbox.

#### 3. How Approval Requests Surface
1. **Interactive TUI:** Codex displays an approval card or prompt in the terminal asking the user to press Allow (`y`) / Deny (`n`) / Edit.
2. **Lifecycle Hooks:** Before presenting the prompt, Codex invokes all matching `PermissionRequest` hooks.

#### 4. Live Auto-Approval via External Mode File
- **SOURCE:** `codex-rs/hooks/src/events/permission_request.rs:25-95`
- When `PermissionRequest` fires, Codex passes the tool invocation on stdin:
  ```json
  {
    "session_id": "93b2a8f1-...",
    "turn_id": "turn-42",
    "cwd": "/home/tomek/workspace/project",
    "hook_event_name": "PermissionRequest",
    "model": "gpt-5.1-codex",
    "permission_mode": "default",
    "tool_name": "Bash",
    "tool_input": { "command": "cargo check" }
  }
  ```
- **Live Decision Protocol:**
  - If the hook returns on stdout:
    ```json
    {
      "continue": true,
      "hookSpecificOutput": {
        "hookEventName": "PermissionRequest",
        "decision": {
          "behavior": "allow"
        }
      }
    }
    ```
    Codex accepts the allow decision and **skips showing the terminal prompt**. The command proceeds immediately.
  - If the hook returns stdout `decision: {"behavior": "deny", "message": "Blocked by policy"}` or exits with code `2` (with stderr message), Codex denies execution.
  - If the hook exits 0 with empty stdout or no decision, Codex proceeds to display the interactive prompt in the terminal.
- **Runtime Toggling:** A single registered hook shim (`bob-notify-hook`) can check the shared hub mode file (`$XDG_RUNTIME_DIR/bob-hub/auto-approve.json`) on each invocation. This gives **instant, live "allow all" toggling across all running Codex sessions without modifying running processes or restarting the CLI**.

---

### X3: "Waiting for User" Situations & Observability

| Wait Situation | Trigger in Codex | Lifecycle Hook | TUI Escape Signal | App-Server Event | Hub Urgency |
|---|---|---|---|---|---|
| **Permission / Approval Request** | Model attempts command, file edit (`apply_patch`), or sandbox escalation | `PermissionRequest` (sync, blocks for decision) | `approval-requested` (OSC/BEL) | `execCommandApproval`, `applyPatchApproval` | 🔴 High |
| **Follow-up Question (`request_user_input`)** | Model calls `request_user_input` tool | `PreToolUse[matcher="request_user_input"]` | `async-question` (OSC/BEL) | `toolRequestUserInput` | 🔴 High |
| **MCP Elicitation Request** | MCP server requests user input / form | `PreToolUse[matcher="mcp:.*"]` | `approval-requested` (OSC/BEL) | `mcpServerElicitationRequest` | 🔴 High |
| **Turn Complete ("Done, next prompt")** | Model finishes turn response | `Stop` hook (`last_assistant_message`), also legacy `notify` | `agent-turn-complete` (OSC/BEL) | `turn.completed` / `EventMsg::TurnComplete` | 🟡 Medium |
| **Turn Interrupted** | User presses Ctrl+C / interrupt | `Interrupt` hook | n/a | `turn.failed` / `EventMsg::Error` | 🟡 Medium |
| **Idle Reminder (>60s)** | No activity at prompt | *None built-in* (Hub timer tracks elapsed wait) | n/a | n/a | 🟢 Low |
| **Session End** | Session closed or exited | `SessionEnd` hook | n/a | `session.closed` | Clear/End |

---

### X4: Process Model, Environment & Configuration

- **SOURCE:** `codex-rs/hooks/src/engine/command_runner.rs:30-180`, `codex-rs/hooks/src/engine/discovery.rs:100-240`, `codex-rs/config/src/config_toml.rs:518` @ `0192da5`

#### 1. Process Hierarchy & Terminal Discovery
- On Unix/Linux, command hooks are spawned with `ProcessMode::NewSession` (`POSIX_SPAWN_SETSID`).
- **Crucial Fact (INFERENCE & SOURCE):** The hook process is created via `fork`/`posix_spawn` by the `codex` process. Therefore:
  - `$PPID` inside the hook shim points directly to the parent `codex` process PID.
  - `/proc/$PPID/fd/0` (or `fd/1`) resolves the active terminal **pty** (e.g. `/dev/pts/3`).
  - `/proc/$PPID/cgroup` contains the systemd unit / slice, providing the **Ptyxis scope UUID** (`ptyxis-spawn-<uuid>.scope`).
  - `/proc/$PPID/cwd` confirms the session's current working directory.

#### 2. Environment Variables & Stdin Payload
- The hook child receives a clean environment inheriting safe session variables (filtered of secrets/auth tokens via `is_non_inheritable_env_var`).
- Rich context is passed via **stdin JSON**:
  - `session_id`: Unique thread UUID.
  - `turn_id`: Active turn identifier.
  - `cwd`: Workspace directory.
  - `model`: Active model name.
  - `permission_mode`: Active permission mode.
  - `tool_name` & `tool_input`: Exact tool and parameters (for `PreToolUse`, `PermissionRequest`, `PostToolUse`).
  - `last_assistant_message`: Text of the final assistant response (for `Stop`).

#### 3. Configuration Locations & Registration (TOML & JSON)
Codex discovers hooks in hierarchical layers:
1. **User Global Config:** `~/.codex/config.toml` (or `~/.codex/hooks.json`)
2. **Project-Local Config:** `.codex/config.toml` (or `.codex/hooks.json` in project root)
3. **Enterprise Requirements:** `/etc/codex/requirements.toml` (`[hooks]` table)

**Example Configuration in `~/.codex/config.toml`:**
```toml
[hooks]
[[hooks.SessionStart]]
hooks = [{ type = "command", command = "/home/tomek/.local/bin/bob-notify-hook" }]

[[hooks.SessionEnd]]
hooks = [{ type = "command", command = "/home/tomek/.local/bin/bob-notify-hook" }]

[[hooks.UserPromptSubmit]]
hooks = [{ type = "command", command = "/home/tomek/.local/bin/bob-notify-hook" }]

[[hooks.PermissionRequest]]
hooks = [{ type = "command", command = "/home/tomek/.local/bin/bob-notify-hook", timeout = 10 }]

[[hooks.PreToolUse]]
matcher = "request_user_input"
hooks = [{ type = "command", command = "/home/tomek/.local/bin/bob-notify-hook" }]

[[hooks.PostToolUse]]
matcher = "request_user_input"
hooks = [{ type = "command", command = "/home/tomek/.local/bin/bob-notify-hook" }]

[[hooks.Stop]]
hooks = [{ type = "command", command = "/home/tomek/.local/bin/bob-notify-hook" }]

[[hooks.Interrupt]]
hooks = [{ type = "command", command = "/home/tomek/.local/bin/bob-notify-hook" }]
```

---

### X5: Normalized Concept Mapping Table

Mapping between `bob-notify-hub` normalized concepts, Bob Shell mechanisms, and OpenAI Codex CLI mechanisms:

| Normalized Concept | Bob Shell Mechanism | Codex CLI Native Mechanism | Observable / Actionable? | Gap & Fallback |
|---|---|---|---|---|
| `session_start` | `SessionStart` hook | `SessionStart` lifecycle hook | ✅ Direct (hook stdin JSON) | None needed. |
| `working` | `UserPromptSubmit`, `PermissionResolved` | `UserPromptSubmit` lifecycle hook, `PermissionRequest` resolution | ✅ Direct (hook stdin JSON) | None needed. |
| `needs_permission` | `PermissionRequest` hook | `PermissionRequest` lifecycle hook | ✅ Direct (hook stdin JSON) | None needed. (Fallback: TUI `approval-requested` terminal notification). |
| `needs_answer` (question) | `PreToolUse[ask_followup_question]` | `PreToolUse[matcher="request_user_input"]` hook | ✅ Direct (tool_input contains questions/options) | None needed. (Fallback: TUI `async-question` notification). |
| `needs_form` (elicitation) | `Notification[elicitation_*]` | `PreToolUse[matcher="mcp:.*"]` or `PermissionRequest` (for MCP) | ✅ Direct (hook stdin JSON) | MCP elicitation emits `PermissionRequest` when `mcp_elicitations` granular policy triggers. |
| `turn_done` | `Stop` hook (`last_assistant_message`) | `Stop` lifecycle hook (`last_assistant_message`) + legacy `notify` | ✅ Direct | None needed. |
| `interrupted` | (implicit via error/stop) | `Interrupt` lifecycle hook | ✅ Direct (dedicated hook) | First-class in Codex. |
| `idle` (>60s) | `Notification[idle_prompt]` (60s timer) | Hub-managed timer (ticks from `Stop` / `turn_done`) | ⚠️ Hub timer handles state transition | Codex does not have a 60s idle hook; hub state machine tracks idle time automatically. |
| `session_end` | `SessionEnd` hook | `SessionEnd` lifecycle hook | ✅ Direct | None needed. Liveness poller (`/proc/$PID`) covers unexpected kills/crashes. |
| `auto_approve_decision` | `PermissionRequest` returns `{"behavior": "allow"}` | `PermissionRequest` returns `decision: {"behavior": "allow"}` | ✅ Direct (identical hook protocol!) | Fully supported live across running sessions via mode file. |

---

### X6: Agent Client Protocol (ACP) Survey & Common Denominators

- **DOCS:** `https://agentclientprotocol.com` (Protocol v1 / v2 specification)
- **Concept:** The Agent Client Protocol (ACP) is an emerging open JSON-RPC specification (promoted across Zed, JetBrains, Cline, and agent developers) standardizing two-way interaction between editors/clients and AI coding agents.
- **Agent Coverage:**
  - IBM Bob Shell documentation references `bob acp` for ACP support.
  - Claude Code and Claude Agent SDK support ACP adapters (`claude-agent-acp`).
  - OpenAI Codex has community/first-party ACP bridge adapters (`codex-acp`).
- **Observable Events in ACP:**
  - `session/prompt` (prompt submission)
  - `session/update` (streaming message chunks and tool call progress)
  - `session/request_permission` / `session/elicitation` (permission & form requests)
  - `session/plan` (plan updates)
  - `session/complete` (turn completion)
- **Viability Assessment as Notification Hub Adapter:**
  - **For Headless/IDE Agents (High Viability):** When running agents headlessly in background workers or embedded editor panes where no terminal exists, an ACP client adapter is the ideal unified event source.
  - **For Terminal/CLI Sessions (Low/Secondary Viability):** In interactive CLI workflows (Ptyxis terminal tabs), agents run their own full-screen TUI directly. Interposing an ACP proxy would wrap stdio, break interactive terminal features, and lose the direct process/pty hierarchy. For terminal CLI sessions, native lifecycle hooks (`~/.codex/config.toml`, `~/.bob/settings.json`, `~/.claude/settings.json`) remain the lowest-overhead, most reliable integration mechanism.

---

## 3. Design Implications for `bob-notify-hub`

1. **Unified Shim Architecture:**
   The shim design (`bob-notify-hook`) can be made universal (`agent-notify-hook`) or deployed as a dedicated `codex-notify-hook`. The input/output JSON schemas of Bob, Claude Code, and Codex lifecycle hooks are nearly identical:
   - All pass `session_id`, `cwd`, and `hook_event_name` via stdin JSON.
   - Both Bob and Codex support `PermissionRequest` returning an `allow` decision on stdout.
2. **Terminal Jump (`focus-tab-by-uuid`):**
   Because Codex command hooks run as child processes of `codex`, the same `/proc/$PPID/cgroup` and `/proc/$PPID/fd/0` inspection logic conceived for Bob will extract the Ptyxis scope UUID and tty for Codex sessions without changes.
3. **Zero Configuration Drift:**
   Codex supports global user hooks via `~/.codex/config.toml` or `~/.codex/hooks.json`. Setting up `bob-notify-hub` for Codex requires only adding the hook entries to `~/.codex/config.toml`, requiring no changes to the Codex binary or global system files.
4. **Auto-Approve Portability:**
   The hub's external `auto-approve.json` mode file and guardrail evaluation engine in the shim can be shared 100% verbatim between IBM Bob Shell and OpenAI Codex CLI sessions.
