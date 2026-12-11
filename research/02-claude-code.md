# Research 02 — Claude Code as an input to bob-notify-hub

Date: 2026-12-04 · Claude Code **2.1.336** (`~/.local/bin/claude` → `~/.local/share/claude/versions/2.1.336`) · Fedora, GNOME/Wayland, Ptyxis 50.1 (VTE 0.84.1)

Labels: **VERIFIED-LOCAL** (observed in my lab) · **DOCS** (url) · **SOURCE** (strings in the installed binary / files on disk) · **INFERENCE**.

Primary docs used: <https://code.claude.com/docs/en/hooks>, <https://code.claude.com/docs/en/permissions>, <https://code.claude.com/docs/en/permission-modes>, <https://code.claude.com/docs/en/terminal-config>. The docs describe the current release; every behaviour that matters for the design was re-checked locally on 2.1.336 unless marked otherwise.

Lab artefacts (all under `lab/claude/`): `log_hook.py` (logging hook), `ws/.claude/settings.json` (project-scoped hooks for 22 events + one `ask` and one `deny` rule), `mcp_elicit.py` + `mcp.json` (tiny stdio MCP server that issues `elicitation/create`), `drive*.py` (stdlib pty harness), `events*.jsonl` (raw hook records), `pty.run*.raw` (raw terminal bytes), `steps.run*.log`. Model: `--model haiku`. Runs: 1 × `claude -p`, 3 interactive pty sessions (≈ 14 short haiku turns total — slightly more than the "~4 runs" guideline because the interactive session needed several turns per scenario). No global config edited; Claude itself writes transcripts/session files under `~/.claude/` as it always does.

---

## C1 — Hook events, matchers, payloads

### Full event list (34 names; DOCS hooks + SOURCE binary array agree)
`SessionStart, Setup, UserPromptSubmit, UserPromptExpansion, PreSkillShellCommand, PreToolUse, PermissionRequest, PermissionDenied, PostToolUse, PostToolUseFailure, PostToolBatch, Notification, MessageDisplay, SubagentStart, SubagentStop, TaskCreated, TaskCompleted, Stop, StopFailure, TeammateIdle, InstructionsLoaded, ConfigChange, CwdChanged, DirectoryAdded, FileChanged, WorktreeCreate, WorktreeRemove, PreCompact, PostCompact, PreModelSwitch, PostModelSwitch, Elicitation, ElicitationResult, SessionEnd`.
Observed firing locally (VERIFIED-LOCAL): SessionStart, UserPromptSubmit, PreToolUse, PermissionRequest, PostToolUse, PostToolBatch, MessageDisplay, Notification, Stop, SubagentStart, SubagentStop, Elicitation, ElicitationResult, SessionEnd.

### Matcher semantics (DOCS hooks "Matcher patterns")
- `""`, `"*"` or omitted → all. Only `[A-Za-z0-9_- ,|]` → exact name or list separated by `|` / `,`. Anything else → **unanchored JS regex** (`^Notebook`, `mcp__memory__.*`; bare `mcp__memory` matches nothing).
- Matched field per event: tool name (PreToolUse, PostToolUse(+Failure), **PermissionRequest**, PermissionDenied); `notification_type` (Notification); start source `startup|resume|clear|compact|fork` (SessionStart); end reason `clear|resume|logout|prompt_input_exit|other` (SessionEnd); agent type (SubagentStart/Stop); MCP server name (Elicitation/ElicitationResult). **No matcher support**: UserPromptSubmit, Stop, PostToolBatch, TeammateIdle, Task*, Worktree*, MessageDisplay, CwdChanged.
- Extra per-handler filter `if` (permission-rule syntax, e.g. `"Bash(git *)"`) only on tool events.

### Common stdin fields (DOCS + VERIFIED-LOCAL)
`session_id, transcript_path, cwd, hook_event_name` always; `prompt_id` (UUID per user prompt, absent before first input), `permission_mode` (`default|plan|acceptEdits|auto|dontAsk|bypassPermissions`; Manual is sent as `"default"`) on most events but **not** on Notification/Elicitation/SessionStart/SessionEnd/MessageDisplay (observed); `agent_id`/`agent_type` only inside subagents or `--agent`; `effort`, `scratchpad_dir` sometimes. Tool events add `tool_name`, `tool_input`, `tool_use_id` (**not** on PermissionRequest), `mcp_server:{name,source}` for MCP tools.

Observed payloads (trimmed):
```
SessionStart      {source:"startup", model:"claude-haiku-4-5@…"}
UserPromptSubmit  {prompt_id, permission_mode, prompt:"…"}
PreToolUse        {tool_name:"Bash", tool_input:{command,description}, tool_use_id}
PermissionRequest {tool_name:"Bash", tool_input:{…}, permission_suggestions:[{type:"addDirectories"|"setMode"|"addRules",…}]}   # + mcp_server for MCP
Notification      {message:"Claude needs your permission", notification_type:"permission_prompt"}   # idle: "Claude is waiting for your input"/idle_prompt
Stop              {stop_hook_active, last_assistant_message, background_tasks:[…], session_crons:[]}
SubagentStart     {agent_id:"aadb…", agent_type:"general-purpose"}
SubagentStop      {agent_id, agent_type, agent_transcript_path, last_assistant_message, background_tasks, session_crons}
Elicitation       {mcp_server_name, message, mode:"form", requested_schema:{…}}      # url mode adds "url"
ElicitationResult {mcp_server_name, mode, action:"cancel"}
SessionEnd        {reason:"prompt_input_exit"}        # "other" for -p
MessageDisplay    {turn_id, message_id, index, final, delta}
PostToolUse       {tool_response:{…}, duration_ms}    # AskUserQuestion: tool_input gains "answers"
```
Field-name difference vs Bob: **essentially none** (`session_id, cwd, hook_event_name, tool_name, tool_input` identical per DESIGN §2). Differences: Claude adds `transcript_path`, `prompt_id`, `permission_mode`, `permission_suggestions`, `agent_id/agent_type`, `tool_use_id` (not on PermissionRequest); decision output nesting differs (see C2).

### Answers to the specific questions
| Q | Claude Code signal | Status |
|---|---|---|
| (a) permission for a tool | **Dedicated `PermissionRequest`** (matcher = tool name), fires **immediately** when the dialog is about to appear. `Notification[permission_prompt]` is a *second, delayed* nudge (~6 s without typing; skipped if answered/hook-decided first). Seen: PermissionRequest t+0, Notification t+6.0 s with a BEL. | VERIFIED-LOCAL; DOCS |
| (b) question to user | `AskUserQuestion` is a tool → `PreToolUse[AskUserQuestion]` **and** `PermissionRequest[AskUserQuestion]` fire together at once (payload `tool_input.questions[{question,header,options[{label,description}],multiSelect}]`); `Notification[permission_prompt]` ("Claude needs your permission" — *same text as a tool permission*) after ~6 s. Answered → `PostToolUse[AskUserQuestion]` with `tool_input.answers`. Plan approval is `ExitPlanMode`, same mechanism (DOCS). | VERIFIED-LOCAL |
| (c) turn finished | `Stop` (`last_assistant_message`). Not fired on user interrupt; API errors → `StopFailure` (matcher = error type). `MessageDisplay` also fires per message. | VERIFIED-LOCAL; DOCS |
| (d) idle waiting | `Notification[idle_prompt]` ~60 s after the turn finished (observed at +60 s, with BEL), only if user hasn't typed and no background agent runs. | VERIFIED-LOCAL |
| (e) session start/end | `SessionStart{source}` / `SessionEnd{reason}`. Fired on `/exit` (`prompt_input_exit`) and `-p` (`other`). SessionEnd budget is **1.5 s** unless per-hook `timeout` raised. Not delivered on SIGKILL/terminal close (INFERENCE — not tested). | VERIFIED-LOCAL; DOCS |
| (f) subagent finish | `SubagentStop` (+ `SubagentStart`), carrying `agent_id`, `agent_type`. Background subagents: parent `Stop` fires first with `background_tasks:[{status:"running"}]`, then `SubagentStop`, then Claude starts a new turn (`UserPromptSubmit` with `<task-notification>` prompt) — so a hub must not treat the first `Stop` as "all done" when `background_tasks` is non-empty. | VERIFIED-LOCAL |
| (g) MCP elicitation | `Elicitation` fires **immediately** with full `message` + `requested_schema` (form) or `url`; `Notification[elicitation_dialog\|elicitation_url_dialog]` after ~6 s idle; completion: `ElicitationResult{action}` + `Notification[elicitation_response]` (+ `elicitation_complete` for URL mode). Better than Bob (only a delayed Notification). | VERIFIED-LOCAL (form mode); URL mode DOCS |

Other `Notification` types (DOCS hooks; SOURCE list): `permission_prompt, idle_prompt, auth_success, auth_storage_failure, elicitation_dialog, elicitation_url_dialog, elicitation_complete, elicitation_response, agent_needs_input, agent_completed, quota_auto_resume_*, plugin_notification, worker_permission_prompt, push_notification, computer_use_enter/exit, model_refusal_fallback`.

### Gap found: no "resolved" event on user deny/cancel — and a way around it
VERIFIED-LOCAL: at a Bash permission dialog, **Esc** and **option 3 "No"** both yield `● Interrupted · What should Claude do instead?` and **no hook event at all** (no PostToolUse, no Stop, no PermissionDenied). Hook-`deny` produces `PostToolBatch` + `Stop` but no PostToolUse. There is no `PermissionResolved` equivalent.
**Workaround (SOURCE + VERIFIED-LOCAL):** Claude maintains a per-live-session registry `~/.claude/sessions/<claude_pid>.json` (mode 0644, removed on exit) with `pid, sessionId, cwd, name, kind, entrypoint, startedAt, status, waitingFor, statusUpdatedAt`. Observed transitions: `idle` → `busy` → `{status:"waiting", waitingFor:"permission prompt"}` → (Esc) `idle`; for AskUserQuestion `waitingFor:"input needed"`; then `busy` → `idle`. It is undocumented (INFERENCE: may change), but it is exactly the "pid → state" liveness/clear signal the hub wants, watchable with inotify, and gives `pid` for `/proc` liveness. Sibling `*.key` file holds a peer token — **never read/log it**. (Note: while probing I printed that token once into my own tool output; it was not written to any file and is a local-only messaging-socket token.)

---

## C2 — Auto-approve / deny from a hook

### Decision format (DOCS hooks "PermissionRequest decision control"; VERIFIED-LOCAL)
stdout, exit 0:
```json
{"hookSpecificOutput":{"hookEventName":"PermissionRequest","decision":{"behavior":"allow"}}}
{"hookSpecificOutput":{"hookEventName":"PermissionRequest","decision":{"behavior":"deny","message":"why","interrupt":false}}}
```
Optional on allow: `updatedInput` (replaces whole input; re-checked against deny/ask rules), `updatedPermissions` (`addRules|setMode|addDirectories…` with `destination: session|localSettings|projectSettings|userSettings`). **Exit code 2 is NOT a decision on PermissionRequest.** Empty stdout / exit 0 = "no opinion" → normal dialog. Multiple hooks: deny wins (PreToolUse precedence deny > defer > ask > allow, DOCS). `PreToolUse` can also return `permissionDecision: allow|deny|ask|defer` — but there an `ask`/`deny` *rule* still wins over hook `allow`; `PermissionRequest` is the correct hook point.

### Locally verified behaviour (default mode, project hooks; decision toggled live via `/tmp` file read by the hook per request)
| Scenario | Result |
|---|---|
| Real prompting command (`touch /tmp/…`), no decision | dialog shown; PermissionRequest + Notification(6 s) |
| Hook returns allow (file flipped **while session running**) | runs with **no dialog**; PostToolUse follows within 0.1 s — **live toggle works** |
| Hook allow + project **`deny` rule** matching | **denied; PermissionRequest never fired** ("denied by your permission settings") — hook can't override deny |
| Hook allow + project **`ask` rule** matching | **PermissionRequest fired and allow was honoured** (command ran) — i.e. a PermissionRequest `allow` *does* answer an ask-rule prompt (unlike PreToolUse allow, DOCS) |
| Hook deny | tool not run; model told "denied" |
| Hook allow on `AskUserQuestion` (no `updatedInput`) | **dialog still shown** — question not auto-answered (needs `updatedInput.answers`; DOCS) |
| Hook allow on MCP tool | ran without tool dialog; elicitation form still shown (separate feature) |
| Read-only/safe commands (`echo`, `ls`…) | **no PermissionRequest at all** (built-in read-only set) |
| In `acceptEdits` | file Write → no PermissionRequest |

### Things that always prompt (DOCS permission-modes "Actions no mode auto-approves"; not all re-tested)
Explicit `ask` rules (except via PermissionRequest hook, observed), AskUserQuestion / MCP tools with `requiresUserInteraction` (hook `allow` can't skip), recognised critical-path `rm`/`rmdir` ("no allow rule or PreToolUse hook approves"), cross-session messaging, reads outside cwd when `blockReadsOutsideWorkingDirectories`, UNC/`/net` reads, plan-mode non-read-only calls. `deny` rules block in **every** mode incl. bypassPermissions. PermissionRequest is **not** fired for sandboxed network requests (use the `permission_prompt` Notification). In `-p` runs with nobody to answer, would-be prompts are denied unless a PermissionRequest hook allows.

### Claude's own modes vs hook toggle
| Mechanism | Live on running sessions? | External control? | Notes |
|---|---|---|---|
| **PermissionRequest hook + hub mode file** | **Yes (VERIFIED)** | **Yes** | same design as DESIGN §8; honours `deny` rules; fails open to dialog |
| Shift+Tab (VERIFIED: default → acceptEdits, `permission_mode` in later payloads became `acceptEdits`; cycle default→acceptEdits→plan(→bypass→auto)) | Yes | **No** (keystroke inside terminal) | `auto` "unavailable for this model" on haiku |
| `--permission-mode` / `permissions.defaultMode` | No (session start) | static | `auto`/`bypassPermissions` in project settings are ignored (DOCS) |
| `auto` mode (classifier; user's `autoMode` block configures it; `claude auto-mode` subcommand exists) | via Shift+Tab only | No | builtin default in terminals ≥ 2.1.283 (DOCS). PermissionRequest hooks only run "when about to ask you" (DOCS) — **behaviour under auto not tested**; `PermissionDenied` hook fires on classifier denials |
| `bypassPermissions` | Only if session launched with it/`--allow-dangerously-skip-permissions` | No | `updatedPermissions setMode` to bypass is a no-op otherwise (DOCS) |
| Hook `updatedPermissions:[{type:"setMode",mode:"acceptEdits",destination:"session"}]` | per approved request | hub-driven | possible way to flip a session's mode from the hub, but only when a prompt happens (INFERENCE) |
| `permissions.denyInsteadOfPrompting` | settings | static | unattended sessions |

`permission_mode` in every tool/Stop payload lets the hub **see** when the user is in acceptEdits/auto/bypass, answering design risk T11 (VERIFIED for acceptEdits).

---

## C3 — Hook execution model

- **Handler types (DOCS):** `command` (shell form, or exec form via `command`+`args`), `http` (POST JSON, URL must match `allowedHttpHookUrls` if set; plain `http://` not excluded by docs — **not tested**, contrary to Bob's https-only constraint), `mcp_tool`, `prompt`, `agent`. `async` / `asyncRewake` only on `command`.
- **Timeouts (DOCS):** default **600 s** (command/http/mcp_tool), 30 s UserPromptSubmit/Pre/PostModelSwitch, 10 s MessageDisplay, SessionEnd shared 1.5 s budget (raise by per-hook `timeout`, up to 60 s, or `CLAUDE_CODE_SESSIONEND_HOOKS_TIMEOUT_MS`). Timeout → output discarded, action continues through normal flow (fail-open) unless `onFailure:"block"` (2.1.295+; on PermissionRequest a failure then **denies**).
- **Blocking vs async:** synchronous by default — Claude waits (PermissionRequest blocks the dialog; "stdio went quiet" guard: print the decision *before* spawning anything and redirect child stdio, else Claude blocks the call). `"async": true` runs in the background, **cannot** return decisions, no timeout enforced, killed at `-p` teardown. Matching hooks of one event run **in parallel**; identical handlers across files dedupe.
- **Process model (VERIFIED-LOCAL):**
  - Hook's parent (`os.getppid()`) **is the `claude` process** (`/proc/<ppid>/comm == claude`, cmdline `…/claude --model haiku …`). Chain: hook → claude → harness. With a plain executable path no intermediate `sh` was observed; **shell-form commands with metacharacters will interpose `sh -c`** (INFERENCE) → prefer exec form (`command`+`args`) or use `$CLAUDE_PID`.
  - `/proc/<claude pid>/fd/0,1,2` = **`/dev/pts/N`** in interactive mode (= the tab's pty, usable for OSC writes by the hub/shim *outside* of Claude's hook sandbox); `/dev/null` under `-p` with non-tty stdin.
  - The hook itself runs **in its own session with no controlling tty** (`tty_nr=0`, new sid/pgid); stdin is a **socket**, not a pipe/tty; `/dev/tty` unavailable (DOCS confirms) — so use `$CLAUDE_PID` → `/proc/$CLAUDE_PID/fd/0` rather than the hook's own fds.
  - cgroup of hook and claude is **inherited from where claude was launched**: in my runs `…/app.slice/ptyxis-spawn-247ee721-….scope` (the scope of the terminal I launched from) — same candidate-tab-UUID story as DESIGN T1/E1; reading `/proc/$CLAUDE_PID/cgroup` works.
- **Env given to hooks (VERIFIED-LOCAL names; DOCS):** `CLAUDE_PROJECT_DIR` (session-start dir; stays put after `cd`/worktree — use payload `cwd` for the live dir), **`CLAUDE_PID`** (claude pid — convenient), `CLAUDE_CODE_SESSION_ID` (== payload `session_id`, verified equal for all 55 records), `CLAUDECODE=1`, `CLAUDE_CODE_ENTRYPOINT` (`cli`), `CLAUDE_CODE_SESSION_ATTENDED`, `CLAUDE_CODE_MESSAGING_SOCKET` (+ a `…_TOKEN` — do not log), `CLAUDE_ENV_FILE` (SessionStart only: file to append `export …` lines), plus whole parent env (so `PTYXIS_VERSION`, `TERM`, `VTE_VERSION`, `XDG_RUNTIME_DIR`, `DBUS_SESSION_BUS_ADDRESS` are available to the shim). `OTEL_*` are stripped. `CLAUDE_EFFORT` in effort-aware events (DOCS).
- **Subagents:** hooks from settings/plugins **also run inside subagents**; tool events then carry `agent_id`/`agent_type` (DOCS). Locally the subagent did no tool calls, so only `SubagentStart/Stop` were seen (VERIFIED) — the "tool events inside subagent carry agent_id" part is DOCS-only. Hub rule: key state by `session_id`, ignore/aggregate events with `agent_id`.
- **Trust / enable gates:** interactive sessions withhold *all* settings-file hooks (even user ones) until the workspace-trust dialog for the folder/parent was accepted; `-p`/SDK treat folder as trusted (DOCS). `disableAllHooks`, `--bare`, `--safe-mode`, `--restricted` (ignores user/project/local settings) turn hooks off; managed `allowManagedHooksOnly` restricts. Not hit locally (no trust dialog appeared in lab folder). → doctor check needed (cf. DESIGN T5).
- **Config layering:** user `~/.claude/settings.json` + project `.claude/settings.json` + `.local` + plugins + skill/agent frontmatter; arrays **merge**, never replace. Edits are hot-reloaded by a file watcher (DOCS) — i.e. installing the hub hook affects *running* sessions without restart (INFERENCE; not tested).
- **Output hygiene:** stdout must be exactly one JSON object (anything else, e.g. profile echo, = plain text/parse failure). Also `systemMessage`, `terminalSequence` (below).

---

## C4 — Built-in notifications and terminal output

- **`preferredNotifChannel`** values (SOURCE enum in binary, DOCS terminal-config): `auto` (default), `iterm2` (OSC 9), `iterm2_with_bell`, `kitty` (OSC 99), `ghostty` (OSC 777), `terminal_bell` (BEL `\a`), `notifications_disabled`. User's setting = `terminal_bell`. `auto` falls back to nothing/bell for unrecognised terminals (DOCS: "Other terminals: nothing"). Channel only changes *how* the user is alerted; **Notification hooks fire regardless** of channel, including `notifications_disabled` (DOCS).
- **When it fires:** same timers as the `Notification` event (6 s permission/elicitation, 60 s idle) — "built-in notification" **is** the Notification event + a channel emit. VERIFIED-LOCAL: standalone `0x07` appeared in the pty stream exactly at the `permission_prompt` Notification and at the `idle_prompt` Notification (and nowhere else — 2 BELs in the whole run1 stream).
- **Titles (VERIFIED-LOCAL, pty.run1.raw):** Claude emits **OSC 0** continuously: `"Claude Code"` at startup, then `"✳ <title>"` when idle/waiting and an animated `"◐/◑ <title>"` while working; `<title>` = session name (auto-generated from first prompt, e.g. "Lab-one", or `-n/--name`). Also OSC 8 hyperlinks and **OSC 7501** `?` queries (Program Status Protocol probe). Disabled by `CLAUDE_CODE_DISABLE_TERMINAL_TITLE=1` (DOCS). If the terminal answers OSC 7501 Claude stops putting the glyph and lets the terminal show status (DOCS) — **VTE 0.84.1/Ptyxis 50.1 contain no "7501" string** (SOURCE: `strings`), so Ptyxis does not implement it (INFERENCE) → glyph stays in the title.
- **Hook-driven terminal output (DOCS):** hooks have no `/dev/tty`; return `{"terminalSequence":"…"}` and Claude emits it in its own tty write path. Allowlist: **OSC 0/1/2, OSC 9 (incl. 9;4 progress), OSC 99, OSC 777, BEL**; anything else ignored. Only interactive sessions, only from **synchronous** hooks; works even on Notification/StopFailure. Caveat: Claude re-writes OSC 0 itself, so a hook-set title may be overwritten on the next spinner frame (INFERENCE, same as DESIGN T3/E3). Alternative: the hub/shim writes OSC to `/proc/$CLAUDE_PID/fd/1` directly (INFERENCE, same race with the TUI).
- **Relation to Ptyxis (SOURCE: strings in `/usr/bin/ptyxis`, `libvte-2.91-gtk4.so`; INFERENCE for behaviour):** Ptyxis has `ptyxis_tab_bell_cb` (tab bell indicator), `PtyxisTabProgress` (OSC 9;4 → tab progress; NEWS 48.rc), `ignore-osc-title` GSetting (currently `false` → OSC 0 titles are honoured), `visual-bell=true`/`audible-bell=false`. VTE exports `enable-legacy-osc777` but no `notification-received`-style desktop-notification signal in the strings → **OSC 9/777 desktop notifications are probably not turned into GNOME notifications** (DESIGN E2 still decides). So `terminal_bell` is the sane built-in channel: BEL → Ptyxis tab-bell/visual-bell, but it is only a 6 s/60 s *delayed* signal and carries no text → the hub should rely on hooks, not the built-in channel.

---

## C5 — Local experiment summary

Setup: `lab/claude/ws/.claude/settings.json` (project scope), `log_hook.py` records stdin JSON + `getppid`, `/proc/<ppid>/fd/{0,1,2}`, cgroup, stat tty_nr, env names. 55 + 41 + more records in `events.run*.jsonl`.

1. `claude -p 'say hi in 2 words' --model haiku --permission-mode default` (≈ US$0.03, 6 s): fired `SessionStart, UserPromptSubmit, MessageDisplay, Stop, SessionEnd(reason:"other")`. ppid=claude, fd0=`/dev/null`.
2. Interactive pty session #1 (pty harness, TERM=xterm-256color, 150×45): Bash(echo) → PreToolUse/PostToolUse only (no PermissionRequest: read-only set); Write inside `ws/.claude/` with hook allow → PermissionRequest then immediate PostToolUse; **AskUserQuestion** → PreToolUse + PermissionRequest, Notification after 6 s; Agent tool → SubagentStart/Stop; 60 s wait → `Notification[idle_prompt]`; `/exit` → SessionEnd(`prompt_input_exit`). ppid=claude, **fd0=`/dev/pts/21`**.
3. Session #2: real Bash prompt + live decision file; ask/deny rules; hook deny; Shift+Tab; MCP elicitation (results in C2/C1 tables).
4. Session #3/#4: Esc and "No" at the dialog → no hook events; `~/.claude/sessions/<pid>.json` shows `waiting/permission prompt` → `idle`; AskUserQuestion shows `waiting/input needed`.

**Unverified:** (1) permission/Notification behaviour under `auto` mode and `bypassPermissions`; (2) `http` hook handler with `http://localhost`; (3) tool events *inside* a subagent carrying `agent_id`; (4) SessionEnd on terminal close/kill; (5) workspace-trust gating of user-level hooks; (6) hot-reload of `~/.claude/settings.json` into running sessions; (7) `terminalSequence` and BEL actually reaching a Ptyxis tab indicator; (8) latency of hook round trip in the real hub (python ≈ tens of ms observed, not benchmarked); (9) background sessions (`claude --bg`/`agents`), VS Code/Desktop hosts (use SDK `canUseTool`, `permission_prompt` timing differs).

---

## C6 — Mapping: normalized concept → Bob vs Claude Code

Bob column is taken from DESIGN.md §2/§7 (not re-verified here).

| Normalized concept | Bob event(s) | Claude Code event(s) | Gap / note |
|---|---|---|---|
| `session_start` | `SessionStart` | `SessionStart{source}` | Claude adds resume/clear/compact/fork; **`/clear` and `compact` re-fire SessionStart without a SessionEnd for the old life** (SessionEnd reason `clear`/`resume` does exist) |
| `working` | `UserPromptSubmit`, `PermissionResolved`, `PostToolUse` | `UserPromptSubmit` (also for auto-started turns, e.g. task notifications), `PreToolUse`/`PostToolUse`, `PostToolBatch`; **or** `~/.claude/sessions/<pid>.json status=busy` | no resolved event (below) |
| `needs_permission` | `PermissionRequest` (+ `Notification[permission_prompt]` 6 s) | `PermissionRequest` (+ `Notification[permission_prompt]` 6 s); registry `waiting/"permission prompt"` | Same shape. Claude: PermissionRequest **not** fired for read-only commands, sandbox network prompts (Notification only), nor for ask/deny-ruled-out cases; fires for AskUserQuestion too — **must filter on `tool_name`** |
| `needs_answer` | `PreToolUse/PostToolUse[^ask_followup_question$]` | `PreToolUse`/`PermissionRequest` with `tool_name:"AskUserQuestion"` (immediate), `PostToolUse[AskUserQuestion]` clears; also `ExitPlanMode` (plan approval); registry `waiting/"input needed"` | Claude's Notification text for a question = "Claude needs your permission" (same as tools) → not distinguishable by Notification alone |
| `needs_form` | `Notification[elicitation_dialog\|_url_dialog]` (6 s, only signal) | `Elicitation{mcp_server_name,message,requested_schema,mode}` **immediate**; `Notification[elicitation_*]` (6 s); `ElicitationResult` / `Notification[elicitation_response]` clear | Claude is richer (immediate, includes schema); hooks can even answer the form (`action: accept/decline/cancel`) |
| `turn_done` | `Stop` | `Stop` (also `StopFailure` for API errors; `SubagentStop`; `TeammateIdle`) | Claude `Stop` may carry `background_tasks` still running → "done but waiting on agents"; no `Stop` on user interrupt/Esc/deny-at-dialog |
| `idle` | `Notification[idle_prompt]` 60 s | `Notification[idle_prompt]` ~60 s (suppressed while background agents run); registry `status=idle` | same |
| `session_end` | `SessionEnd` (not on kill/close) | `SessionEnd{reason}` (1.5 s budget; presumably not on kill) | both need `/proc/<pid>` liveness; Claude has `$CLAUDE_PID` and registry file disappears on clean exit |
| `permission_resolved` | `PermissionResolved{approved\|rejected\|cancelled}` | **none**. Approve → `PostToolUse`; hook-deny → `PostToolBatch`/`Stop`; user No/Esc → **nothing** | **Biggest gap.** Use registry `status` transition (waiting→idle/busy) and next `UserPromptSubmit`/`PostToolUse`; or poll `/proc`. `PermissionDenied` is auto-mode-classifier only |
| `auto_approve_decision` | `PermissionRequest` handler returns `{behavior:"allow"}` (shape per DESIGN §8.1) | `PermissionRequest` → `{"hookSpecificOutput":{"hookEventName":"PermissionRequest","decision":{"behavior":"allow"}}}`; deny with `message`; `updatedInput`/`updatedPermissions` optional | Need per-agent output adapter (wrapper object differs). Claude honours `deny` rules, overrides `ask` rules, can't skip AskUserQuestion/forced prompts; read-only commands never reach the hook; **exit 2 is not a decision on PermissionRequest** |
| session identity / terminal locator | `session_id`, parent pid = `bob` | `session_id`, `$CLAUDE_PID` / ppid = `claude`, `/proc/$CLAUDE_PID/fd/0` = pts, `/proc/$CLAUDE_PID/cgroup`, registry file (pid→name/cwd/status) | Hook has no own tty — resolve via `$CLAUDE_PID`; tab title carries glyph + session name (OSC 0) |
| mode awareness | n/a (`Ctrl+Y` may hide events, T11/E8) | `permission_mode` in payloads | Claude strictly better |
| subagents | n/a in DESIGN | `agent_id`/`agent_type` on events; `SubagentStart/Stop` | key by `session_id`, drop events with `agent_id` for state machine |

---

## Design implications (for DESIGN.md owners — I did not edit it)

1. **One shim, per-agent adapter.** Input JSON is near-identical, so the same `bob-notify-hook` can serve Claude; add `agent: claude` (detect by `$CLAUDECODE`/`$CLAUDE_PID` or `--agent` arg in the command) and an **output adapter** for PermissionRequest (different nesting: `hookSpecificOutput.hookEventName/decision.behavior`).
2. **Register for Claude:** `PermissionRequest` (all tools — filter AskUserQuestion/ExitPlanMode into `wait:question`), `Elicitation`, `ElicitationResult`, `Notification` (idle/permission/elicitation as escalation timers), `Stop`, `SubagentStop` (optional), `UserPromptSubmit`, `PostToolUse` (clear), `SessionStart`, `SessionEnd`. Skip `MessageDisplay`, `PostToolBatch`, `PreToolUse` (noisy) unless needed.
3. **Resolution events missing** → add registry-file watcher (`~/.claude/sessions/<pid>.json` status/waitingFor) and/or `/proc` poll; treat `wait:*` as cleared on any of PostToolUse/UserPromptSubmit/Stop/ElicitationResult/registry≠waiting.
4. **Auto-approve works live** exactly as designed (verified): file read per request; honours deny rules, answers ask-rules, never reaches read-only commands, cannot answer AskUserQuestion/forced prompts → R8 holds naturally (those still alert). Use `permission_suggestions`/`updatedPermissions` only if "approve & remember" is wanted — avoid by default (persists rules).
5. **Terminal locator:** use `$CLAUDE_PID` (not hook ppid) → pts + cgroup; OSC 0 title already contains `✳/◐ <name>` so L3 "recognisable landing" is free; `claude -n <name>` gives deterministic tab titles for the `bobt`-style wrapper.
6. **Do not rely on Claude's built-in notification channel** (BEL only, delayed). Keep `terminal_bell` — harmless complement (Ptyxis tab-bell), hooks fire regardless.
7. **Hook latency:** PermissionRequest blocks the dialog; defaults are 600 s, so keep shim tiny and set explicit `"timeout": 5`; for decision hooks consider `"onFailure"` unset (fail-open to dialog; `"block"` would *deny* on failure).
8. **Install path:** project/user settings merge; user-level `~/.claude/settings.json` hook entries need merging (never overwrite; the user has `autoMode` + `preferredNotifChannel`). Hot-reload and trust gating unverified → keep a `doctor` check (E6).
9. Possible `http` handler without TLS (unverified for Claude) — not needed; command + Unix socket remains the plan.

## Confidence
High: event list, payloads, PermissionRequest/Notification/Elicitation timing, allow/deny/ask/deny-rule behaviour, live toggle, process/tty facts, OSC title/BEL behaviour, session-registry states. Medium: Ptyxis reactions to BEL/OSC 9/777 (strings only), undocumented registry file stability. Low/unverified: auto/bypass modes, http hooks, subagent tool events, hot reload, kill/close semantics.
