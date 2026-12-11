# 06 — Prior art and generic design (A1–A5)

Date: 2026-12-04. Scope: research only. Nothing was installed or executed from third-party repos; repos were shallow-cloned to `/tmp/pa/` and read.
Labels: **DOCS** (url) · **SOURCE** (repo@commit file) · **LOCAL** (read-only check on this machine) · **INFERENCE** (my reasoning, not verified).
"Maintained" = last commit ≤ 6 months before 2026-12-04 (i.e. after 2026-06-04). Dates come from `git log -1` of the clone or the GitHub API `pushed_at`.

---

## 0. Verdict in five lines

1. **No existing tool supports IBM Bob.** Not one of the ~25 repos checked mentions Bob Shell. GitHub searches for "ibm bob shell" find only Bob-specific wrappers (remote_bob, bob-proxy, …), none of them a notifier or dashboard (GitHub search API, 2026-12-04).
2. **Nothing fits the constraints either.** The dashboards that cover many agents run the agents inside tmux or inside their own pty (agent-deck, agent-of-empires, claude-squad, ccmanager). That is the multiplexing you already rejected. The one GNOME-native dashboard (talpy-den) is Claude-only, does not support GNOME 51, and cannot select a Ptyxis tab.
3. **The key finding for a generic design:** Claude Code, Codex and Bob Shell now share the *same hook wire format* for the events that matter. All three have `PermissionRequest`, `Stop`, `SessionStart/End`, `UserPromptSubmit`, `PreToolUse/PostToolUse`. All three take the same permission answer on stdout, `hookSpecificOutput.hookEventName="PermissionRequest"` with `decision.behavior="allow|deny"`. That makes "native hooks → one shim → normalized event" the right core, with **declarative per-agent mapping files** instead of per-agent code for the hook-compatible agents.
4. **ACP, OTel and MCP elicitation are not usable as the core.** ACP replaces the TUI (the client *is* the UI). OTel arrives after the decision and has no "waiting for human" concept. MCP elicitation is just one more wait kind. All three are optional later adapters.
5. **Build, small.** The adoptable pieces are reference material (talpy-den's Claude session-registry reading; agent-hooks' provider-normalisation; yolonot's guardrail rule syntax), not dependencies.

---

## A1 — Survey of existing tools

### A1.1 Shortlist table (top 8 + notes)

| # | Tool (license, last commit) | What it is | Agents | State detection | Linux / GNOME / Wayland | Jump to terminal | Auto-approve | Fit |
|---|---|---|---|---|---|---|---|---|
| 1 | **talpy-den** `wzaielamri/talpy-den` (MIT, 2026-12-03 dcb23e6) | Panel widget (KDE Plasma, **GNOME Shell ext**, VS Code): which chats work / need you, usage, notifications | **Claude Code only** | Reads Claude's own session registry `~/.claude/sessions/<pid>.json` (`status` busy/waiting/idle, `waitingFor`), transcripts (jsonl), plus optional async hooks ("live mode") — SOURCE talpy-den@dcb23e6 docs/how-it-works.md | Yes, GNOME Shell extension, but `shell-version: ["49","50"]` → **not loadable on your GNOME 51.1** — SOURCE gnome/extension/metadata.json | Raises the window via an extension; **"in Ptyxis and GNOME Terminal the window comes up, but not the tab"** — SOURCE docs/gnome.md. Tab switching only Konsole/tmux | Hook for "answering permission prompts" from the panel (Claude only, optional) | **Best reference, not adoptable.** Claude-only, AI-generated code (its own README says so), Electron app + SSH features = big surface |
| 2 | **agent-deck** `asheshgoplani/agent-deck` (MIT, 2026-12-01 0b4bc1d) | Bubble Tea TUI session manager | Claude, Gemini, Codex, OpenCode, Copilot, Cursor, Kimi… plus `[tools.*]` custom tools | Hooks (Claude, Codex `notify`, pi, hermes) with **tmux pane scraping fallback**; custom tools by `busy_patterns` — SOURCE docs/guide/tools.md, config-reference.md | Linux ok; **requires tmux**; desktop notify = `notify-send` only if `desktop=true` (default false) — SOURCE config-reference.md L1188-1205 | `tmux attach` inside its TUI only | No live toggle found (INFERENCE from docs grep) | tmux = rejected non-goal. Bob would be a custom pane-scraped tool |
| 3 | **agent-of-empires (aoe)** (MIT, 2026-12-04 80a0001) | Rust orchestrator, TUI + web dashboard, worktrees, sandboxes | Claude, OpenCode, Mistral Vibe, … (`aoe agents`) | tmux sessions + status detection | Linux ok; **requires tmux** | tmux / web terminal | Not found | Same as above |
| 4 | **ccmanager** `kbwo/ccmanager` (MIT, 2026-10-27 b0948dd) | Node/Ink TUI; sessions run **inside ccmanager's own pty** | Claude, Gemini, Codex, Cursor, Copilot, Cline, OpenCode, Kimi, Grok | **pty scraping** with per-agent state detectors (`src/services/stateDetector/*.ts`); status-change hooks run shell commands | Works anywhere (no desktop integration) | Not applicable: you work *inside* its UI, no separate terminals | "Auto Approval (experimental)": an LLM verifies the waiting prompt, then ccmanager sends Enter — SOURCE docs/auto-approval.md. Sends terminal text to a model → data-handling concern | Proves pty scraping works but needs the multiplexer model |
| 5 | **claude-squad** `smtg-ai/claude-squad` (**AGPL-3.0**, 2026-11-13 070eb93) | tmux + git-worktree session manager | Claude, Codex, Gemini, OpenCode, Amp, aider | tmux pane content | Linux ok; requires tmux + gh | tmux | `--autoyes` (blind keystroke acceptance; ccmanager's README calls it unsafe) | License and tmux rule it out |
| 6 | **code-notify** `mylee04/code-notify` (MIT, 2026-11-11 ef55138) | Installs notification hooks for Claude/Codex/Gemini; `notify-send` on Linux; usage-reset reminders | Claude, Codex, Gemini | Native hooks only | Linux ok (notify-send); no focus awareness | None | None | Notification-only; edits your agent configs from a shell script. Good checklist of per-agent hook install steps |
| 7 | **yolonot** `sezaakgun/yolonot` (Apache-2.0, 2026-11-11 e835e45) | Command guardrail/policy engine hook for "24 agents": `.yolonot` allow/ask/deny rules, built-in bash parser, optional LLM "judge" | Claude, Codex, Cursor, Copilot, OpenCode… (**no Bob**) | PreToolUse/PermissionRequest hooks | Go single binary | None | **Yes, but static policy, not a live switchable mode**; judge may call a cloud model | Use as a *design reference* for guardrail rules (rule syntax, deny>ask>allow). Don't depend on it |
| 8 | **agent-hooks** `jason810496/agent-hooks` (Apache-2.0, **2026-06-22**, borderline age) | Python framework: one typed handler for Claude `PermissionRequest` and Codex `PreToolUse`; provider adapters in `src/agent_hooks/providers`; native dialogs | Claude, Codex | Hooks | **macOS dialogs**; no Linux UI | None | Via your handler | Closest to the *adapter-layer* idea; reference only |
| 9 | **agentsview** `kenn-io/agentsview` (MIT, 2026-12-04 9401967) | Local-first session archive, search, cost analytics | Claude, Codex, Gemini, Factory Droid, Muse, … (no Bob) | Reads session files (jsonl/sqlite) | Linux ok | None | None | Analytics/history, **not attention**. Not a fit for the problem |
| 10 | **Helias/ai-notify** (MIT, 2026-11-29) | Sound when agent finishes/needs attention **only if its terminal isn't focused**; Linux focus detection via process-tree walk | Claude, Codex, opencode, Copilot, Antigravity, Pi | Hooks | Linux incl. Wayland tools (per README) | None | None | Useful idea for R6 (focus-aware suppression) |

### A1.2 Disqualified / not applicable (checked)

| Tool | Reason |
|---|---|
| **vibe-kanban** `BloopAI` (Apache-2.0, 2026-12-01) | README banner: "**Vibe Kanban is sunsetting**" — SOURCE vibe-kanban@HEAD README.md. Also a different product category |
| **cmux** `manaflow-ai/cmux` (GPL / "Other", 2026-12-04) | macOS-only Ghostty-based terminal; GNOME not supported. `cmux-linux` port is AGPL and last pushed 2026-03-31 (>8 months ago, stale) |
| **mjolnir** `BrokkAi/mjolnir` (GPL-3.0, 2026-12-04) | By default **sends recent conversation text to a hosted classifier** to detect "waiting for you" — SOURCE README.md. Breaks the "no payloads leave the machine" rule unless switched off; GPL |
| **Lucarne** `tuchg/Lucarne` (MIT, 2026-08-02) | Telegram/WeChat bridge; notifications leave the machine by design |
| paultendo/agent-notify, DevinoSolutions/anotifier, claude-squad | AGPL-3.0 |
| MarioZZJ/cc-notify-hooks, tap-to-tmux, … | Phone/chat push; not local-only |
| `claude-notify`, `cc-hook` (2025-07 last commit) | Unmaintained |

### A1.3 Anything that already supports IBM Bob?

**No.** (GitHub repository search "ibm bob shell", "bob-shell notify", "IBM Bob shell hooks" → only Bob utility repos; no notifier/dashboard. A grep of the clones of all tools above for `ibm bob`, `bob shell`, `.bob/` found nothing relevant.) Bob could only be added to agent-deck / ccmanager as a pane-scraped custom tool, which is the weakest detection method (see A3).

### A1.4 Adopt or fork?

* **Adopt as-is:** none. The two requirements that disqualify everything: *(a)* Bob support, *(b)* no tmux/pty multiplexing + Ptyxis tab jump + GNOME 51.
* **Fork talpy-den?** Not recommended. It would need: GNOME 51 port, Bob + Codex adapters (its whole data model is Claude's `~/.claude` layout), tab-level jump for Ptyxis (not solved there either). Roughly the same effort as the small build, with 11 k lines of inherited TypeScript/Python/JS and an Electron app to review under IBM rules.
* **Reuse ideas, not code:** (1) talpy-den: published read-only state file `$XDG_RUNTIME_DIR/talpy-den/jobs.json` for "other programs", inotify on the registry, Claude registry as a reconciliation source; (2) agent-hooks: provider adapters normalising to one event; (3) yolonot: `deny > ask > allow` rules evaluated in <1 ms; (4) ai-notify: walk the process tree to decide "is the focused window mine?".
* **Install caution** (IBM rules): agent-deck/claude-squad/ai-notify install via `curl … | bash` or `git clone && ./install.sh`; don't run them without review.

---

## A2 — Standards and common denominators

### A2.1 Agent Client Protocol (ACP)

| Question | Finding |
|---|---|
| Does Bob support ACP? | **Yes.** `bob acp` runs Bob Shell as an ACP server over stdin/stdout; "the editor owns the thread UI, permission dialogs, and diffs, while Bob owns the runtime"; "running it directly in a terminal appears to hang" — DOCS (IBM Bob docs, `shell/features/acp_internal.md`, via `search_ibm_docs bob`). SOURCE `bob.js` 2.1.0 (installed, LOCAL) implements `session/request_permission`, `session/update`, `fs/*`, `terminal/*`. Bob is **not listed** on the public ACP agents page (DOCS https://agentclientprotocol.com/get-started/agents) |
| Can a client observe permission requests and turn completion? | **Yes, if it is the client.** Agent→client `session/request_permission` (with `options` allow_once/allow_always/reject_once/reject_always); agent→client `session/update` (`tool_call`, `tool_call_update`, `usage_update`…); `session/prompt` response carries a stop reason. "Clients MAY automatically allow or reject permission requests according to the user settings" — DOCS https://agentclientprotocol.com/protocol/tool-calls , /protocol/prompt-turn |
| Can a *third party* observe someone else's ACP session? | **No.** ACP is 1:1 client↔agent over stdio. Observation needs a proxy in the pipe; "ACP proxies" are only an RFD (Draft) — DOCS https://agentclientprotocol.com/rfds/proxy-chains. HTTP/WebSocket transport is also an RFD — DOCS …/rfds/streamable-http-websocket-transport |
| Who speaks ACP? | Gemini CLI `--acp`, Copilot CLI `--acp --stdio`, OpenCode, Kimi, Goose, Cline, Cursor, Claude via **adapter** `agentclientprotocol/claude-agent-acp` (Apache-2.0, 2026-12-04), Codex via adapter `agentclientprotocol/codex-acp` (license "NOASSERTION" in GitHub API → verify; the earlier `zed-industries/codex-acp` is archived) — DOCS agents page + GitHub API |
| Core or adapter source? | **Neither core nor an adapter for your terminal sessions**: your sessions are TUIs launched as `bob` / `claude` / `codex`, not ACP sessions. Using ACP means *replacing the TUI by your own client UI*, i.e. new product. It is the right path **only** for the "Could" item: IDE/headless sessions. Keep an `acp` adapter slot in the capability model (see A4) |
| ACP elicitation | RFD, not stable (`rfds/elicitation`, aligned with MCP 2026-07-28 RC) — DOCS |

### A2.2 MCP elicitation

* Elicitation is *MCP server → host* "ask the user for a form/URL". It surfaces to us only as a wait kind: Bob `Notification[elicitation_dialog|elicitation_url_dialog]` after 6 s (DOCS Bob lifecycle hooks, SOURCE bob.js), Claude Code `Elicitation` hook + `Notification[elicitation_dialog]` (DOCS https://code.claude.com/docs/en/hooks.md#elicitation).
* Verdict: map to normalized `needs_form`. Not an architecture option.

### A2.3 OpenTelemetry GenAI / agent telemetry

| Agent | What it exports | Usable for state? |
|---|---|---|
| **Claude Code** | OTLP logs/metrics (and beta traces) when `CLAUDE_CODE_ENABLE_TELEMETRY=1`: `claude_code.user_prompt`, `tool_decision`, `tool_result`, `api_request`, `hook_execution_*`, and a span `claude_code.tool.blocked_on_user` with `duration_ms` and `decision` (accept/reject/cancelled) — DOCS https://code.claude.com/docs/en/monitoring-usage.md | **After the fact.** The blocked span is reported when the wait *ends*, so it cannot raise an alert while Claude waits. Good for audit/analytics |
| **Codex** | `[otel]` exporter (`otlp-http`/`otlp-grpc`), events such as `codex.conversation_starts`, `codex.api_request`, `codex.user_prompt`, tool approvals/results — DOCS https://developers.openai.com/codex/config-advanced | Same: events at completion; no "waiting" event documented |
| **Bob Shell 2.1.0** | "Agent-ops" telemetry: `BOB_TELEMETRY_PROVIDER` ∈ {`bob`,`langfuse`,`wxo`}, `BOB_TELEMETRY_AGENT_OPS_ENABLED`, standard `OTEL_EXPORTER_OTLP_*` env, feature flag `agentops-telemetry-enabled` — SOURCE `bob.js` 2.1.0 (LOCAL grep). Exports to IBM/Langfuse/wxo endpoints. Not documented in the public docs found | Not a local state feed; **policy-sensitive** (payload export). Don't enable for this project |
| **OTel GenAI semconv** (`open-telemetry/semantic-conventions-genai`, Apache-2.0, 2026-12-04) | `invoke_agent`, `execute_tool` spans, all stability **Development**. A grep for approval/permission/waiting attributes finds none — SOURCE semantic-conventions-genai@HEAD docs/gen-ai | **No concept of "waiting for human"**. Cannot be the core |

Verdict: OTel = optional *audit/analytics sink* later (hub could emit OTLP, or accept it as a low-fidelity observe-only adapter for an agent that has no hooks). Not core.

### A2.4 "Agent hooks" standard / compatibility layer

* No formal standard. **De-facto standard = Claude Code hook protocol**, adopted with variations:
  * **Codex:** `hooks.json` / `[hooks]` in `config.toml`, events `PreToolUse, PermissionRequest, PostToolUse, UserPromptSubmit, Stop, SessionStart, SessionEnd, Interrupt, SubagentStart/Stop, PreCompact, PostCompact`, same stdin JSON (`session_id`, `cwd`, `hook_event_name`, `tool_name`, `tool_input`) and the same `hookSpecificOutput.decision.behavior` answer; also sets `CLAUDE_PLUGIN_ROOT` "for compatibility with existing plugin hooks"; non-managed hooks must be **reviewed and trusted by hash** via `/hooks` before they run — DOCS https://developers.openai.com/codex/hooks . **No `Notification` event** (only legacy `notify` for `agent-turn-complete`, and built-in `tui.notifications` for `approval-requested`) — DOCS config-advanced.
  * **Bob Shell 2.1.0:** `SessionStart, UserPromptSubmit, PreCompact, PostCompact, PreToolUse, PostToolUse, PermissionRequest, PermissionResolved, Notification, Stop, SessionEnd` — SOURCE `bob.js` `Sne=[…]`. Permission answer parsed by `Mws()`: `hookSpecificOutput.decision.behavior` allow/deny (+ `message`, `interrupt`); an `allow` with `updatedInput` is **ignored with a warning**; returns `{permission:{behavior:"allow"}}` — SOURCE `bob.js`. (Note: the public docs chunk I retrieved lists only 7 hook types; the 2.1.0 bundle on disk has all 11 — INFERENCE: docs lag the release.)
  * **Claude Code:** the reference; has `PermissionRequest`, `Notification` (types `permission_prompt`, `idle_prompt`, `elicitation_*`, `agent_needs_input`…), `Elicitation`, `StopFailure`, etc. **No `PermissionResolved`** — DOCS https://code.claude.com/docs/en/hooks.md
  * **Gemini CLI:** different names (`BeforeTool/AfterTool/BeforeAgent/AfterAgent/SessionStart/SessionEnd/Notification`), and `Notification` (`notification_type: ToolPermission`) is "**Observability only**: cannot block alerts or grant permissions" — DOCS https://github.com/google-gemini/gemini-cli/blob/main/docs/hooks/reference.md
* ACP "proxy chains" RFD explicitly names hooks as a non-standardised extension mechanism that proxies could subsume — DOCS rfds/proxy-chains (Draft).
* Verdict: no compat layer to adopt; **we define a tiny declarative mapping layer ourselves** (A4.4). agent-hooks (Apache-2.0) is the only existing "provider adapter" implementation and is macOS-dialog-centric.

---

## A3 — Detection strategies compared

### A3.1 What this machine shows (LOCAL, read-only)

**Bob Shell 2.1.0 — `~/.bob/db/bob.db` (SQLite, 167 MB) — schema and non-content queries only:**

* `tasks`: `id, project_id, parent_id, title, status, first_message, directory, git_sha, git_branch, env, costs, created_at, updated_at, locked_by, lock_lease_until, approval_config, message_queue, task_type (normal|subtask|subagent), last_error, is_pinned, is_unread`.
* Live values observed: `status` ∈ `active` (idle/resumable), `running`, `completed` (subagents), `error`.
* `locked_by = "cli:<hostname>:<pid>:<uuid>"` and `lock_lease_until` ≈ now+25 s while the process lives. I checked two rows: the **pid in `locked_by` was a live `bob` process**, its `/proc/<pid>/fd/0` gave the tty (`/dev/pts/14`, `/dev/pts/17`) and `/proc/<pid>/cgroup` gave `ptyxis-spawn-<uuid>`. So **the DB gives pid, project dir, branch, title, turn running/idle and a heartbeat lease**.
* `task_pending_approvals(task_id, request_id, payload_json, created_at, decision_json)` exists but had **0 rows** now; `approval_config` carries the per-task auto-approval state (`autoApprovalEnabled`, `allowed_permissions`, `allowedExecutors`…). INFERENCE: the pending-approval table is used by IDE/ACP paths; it was empty during my read, so I cannot claim it reflects shell permission prompts (**experiment E9**: read it while a prompt is open).
* A `running` task whose `updated_at` is minutes old *may* be a blocked-on-user task; INFERENCE, unverified (E9).
* `~/.bob/logs/shell/*.log` (JSON lines): modules `MCP`, `Gateway`, `Auth`, `PolicyService`, `BobHarness`, `TaskStore`. **No hook, approval, permission or question events** in the 8 000 lines I grepped. Log tailing is a dead end for Bob.
* `~/.bob/settings.json` has no hooks yet (consistent with DESIGN §2).

**Claude Code 2.1.336 — `~/.claude/sessions/<pid>.json`** (LOCAL): `pid, sessionId, cwd, startedAt, version, kind, entrypoint, name, status, updatedAt, statusUpdatedAt, messagingSocketPath`. Statuses seen: `idle`; talpy-den documents `busy | shell | waiting | idle` with a `waitingFor` string (e.g. `permission prompt`, `dialog open`, tool name) — SOURCE talpy-den@dcb23e6 docs/how-it-works.md, tests/test_talpy_den.py. Undocumented by Anthropic → INFERENCE that it can change without notice.
**Codex:** not installed here (`~/.codex` absent) → everything about Codex files is INFERENCE; DOCS say history/sessions live under `CODEX_HOME` and "transcript format isn't a stable interface" (https://developers.openai.com/codex/hooks).

### A3.2 Comparison matrix

Legend: ● good · ◐ partial · ○ none. "Zero-code" = a new agent needs only a data file.

| | needs_permission | needs_answer (question) | needs_form | turn_done | idle | Latency | Fragility | Effort | Can auto-approve | New agent |
|---|---|---|---|---|---|---|---|---|---|---|
| **1. Native hooks** | ● Bob/Claude/Codex `PermissionRequest` (fires *before* prompt, blocking); Gemini ◐ (Notification, observe only) | Bob ● `PreToolUse[ask_followup_question]`; Claude ● (`AskUserQuestion` tool via PermissionRequest/PreToolUse); Codex ○/◐ (INFERENCE, test) | Bob ◐ (6 s late `Notification`); Claude ● `Elicitation` hook | ● `Stop` (all) | Bob/Claude ● `Notification[idle_prompt]` 60 s; Codex ○ (hub timer) | ms (hook), but blocks agent while shim runs | Low-medium: documented contracts, version drift, Codex hash-trust prompt | Low | **● Bob, Claude, Codex** (same output JSON); ○ Gemini | **Zero-code** if hook-compatible (mapping file); small adapter otherwise |
| **2. Session-file / DB watching** | Claude ● (`status=waiting`, `waitingFor`); Bob ○/? (E9); Codex ? | ○ / ◐ | ○ | ● (Claude status→idle; Bob `running→active`) | ● | 10 ms–2 s (inotify) | **High**: undocumented formats, SQLite WAL, version drift | Medium | ○ (read-only) | Small code per agent |
| **3. pty wrapper / scraping** | ◐ regex on screen | ◐ | ◐ | ◐ (quiet-time heuristic) | ◐ | 100 ms–1 s | **High**: TUI redraw, theme/locale changes, new prompt wording; must *own* the pty (breaks resize/paste edge cases) | Medium-high | ◐ blind keystroke (**unsafe**: can't tell what is shown) | Config only (regex) but regexes rot |
| **4. ACP client wrapper** | ● structured, with options and tool details | ◐ (RFD) | ◐ (RFD) | ● stop reason | ◐ | ms | Low (protocol), but **replaces the TUI** | High (new UI) | ● client chooses an option | Zero-code for any ACP agent; Bob via `bob acp`; **not** your existing tabs |
| **5. OS heuristics** (`/proc`, tty idle, CPU) | ○ | ○ | ○ | ◐ (output stopped) | ◐ | s | Medium | Low | ○ | Zero-code, but only "alive / quiet for N s" |

### A3.3 Conclusion for a generic design

* **Primary: native hooks** for decisions and wait kinds (only method that gives *blocking* permission events with a decision channel in the three agents you care about).
* **Secondary: state reconciliation by liveness** — `/proc/<pid>` (already in DESIGN §6.2) plus, optional, agent-native registries (Claude `sessions/<pid>.json`, Bob `tasks.locked_by/lease`) to cover "hook never fired / not installed / session started before hub". Strictly observe-only and labelled `source: reconcile` with lower trust.
* **Fallback for hook-less agents:** (5) quiet-time heuristic only, flagged `capabilities.observe=[liveness]`.
* **Avoid:** pty scraping and blind keystrokes for auto-approve. **Later:** ACP adapter for IDE/headless.

---

## A4 — Concrete generic architecture

### A4.1 Layers (small)

```
agent TUI ──native hook (stdin JSON)──▶ hub-hook --agent <kind>      (stdlib Python, ≤30 ms, fail-open)
                                           │ 1. load mapping  agents.d/<kind>.toml
                                           │ 2. normalize + scrub (secrets/payload stay here)
                                           │ 3. enrich (pid, tty, scope, cwd, branch)
                                           │ 4. if decidable: read policy file → decision → native reply on stdout
                                           └─▶ AF_UNIX SOCK_DGRAM $XDG_RUNTIME_DIR/notify-hub/hub.sock (0600)
hub (systemd --user, socket-activated)  ── registry + wait queue + alert policy + liveness + audit (memory only)
   ├─ sinks: freedesktop notifications, sound, tray/Shell extension (D-Bus)
   ├─ jump: terminal driver (ptyxis) behind an interface
   └─ reconcilers (optional, read-only): /proc, claude sessions registry, bob.db lease
```

Everything under the hub only knows **normalized events**. Agent knowledge lives in (a) a mapping file and (b) optionally one small Python adapter class.

### A4.2 Normalized event schema (versioned JSON, v1)

One datagram = one event, ≤ 2 KB, UTF-8, no native payload copied.

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "$id": "bob-notify-hub/event/v1",
  "type": "object",
  "required": ["schema_version", "ts", "seq", "agent", "session", "event"],
  "additionalProperties": false,
  "properties": {
    "schema_version": { "const": 1 },
    "ts":  { "type": "string", "format": "date-time", "description": "UTC, set by the shim" },
    "seq": { "type": "integer", "minimum": 0, "description": "per-session monotonic counter from the shim (state file in $XDG_RUNTIME_DIR); hub drops older seq" },
    "source": { "enum": ["hook", "reconcile", "otel", "acp", "heuristic"], "default": "hook" },

    "agent": {
      "type": "object", "required": ["kind"],
      "properties": {
        "kind":    { "type": "string", "pattern": "^[a-z][a-z0-9_-]{1,31}$", "examples": ["bob", "claude", "codex", "gemini"] },
        "version": { "type": "string", "maxLength": 32 },
        "adapter": { "type": "string", "description": "mapping/adapter id@version, for conformance reports" }
      }
    },

    "session": {
      "type": "object", "required": ["id"],
      "properties": {
        "id":     { "type": "string", "maxLength": 64, "description": "native session id; hub key = kind + ':' + id" },
        "turn_id":{ "type": "string", "maxLength": 64 },
        "name":   { "type": "string", "maxLength": 80, "description": "user-chosen label if the agent has one" }
      }
    },

    "event": {
      "type": "object", "required": ["type"],
      "properties": {
        "type": { "enum": ["session_start", "working", "needs_permission", "needs_answer", "needs_form",
                           "turn_done", "idle", "session_end", "resolved", "auto_decision", "lost"] },
        "wait": {
          "type": "object",
          "description": "present for needs_* events",
          "properties": {
            "blocking":  { "type": "boolean", "description": "agent is blocked until the user acts" },
            "request_id":{ "type": "string", "maxLength": 64, "description": "native id if any; else shim-generated hash of (tool,summary,ts-bucket)" },
            "tool":      { "type": "string", "maxLength": 64 },
            "summary":   { "type": "string", "maxLength": 200, "description": "scrubbed, truncated; first 120 chars of a command, only the path for file tools, question text ≤200" },
            "options":   { "type": "array", "maxItems": 6, "items": { "type": "string", "maxLength": 60 } }
          }
        },
        "resolution": { "enum": ["approved", "rejected", "cancelled", "answered", "timeout", "auto_approved", "unknown"],
                        "description": "for type=resolved" },
        "decision": {
          "type": "object",
          "description": "for type=auto_decision (audit): what the shim answered",
          "properties": {
            "behavior": { "enum": ["allow", "deny", "none"] },
            "mode_scope": { "enum": ["global", "project", "session"] },
            "rule": { "type": "string", "maxLength": 64, "description": "guardrail id that matched, if any" }
          }
        },
        "turn_summary": { "type": "string", "maxLength": 160, "description": "for turn_done; from last assistant message, truncated" },
        "native": {
          "type": "object", "description": "ONLY event/notification names, never payload",
          "properties": { "event": {"type":"string"}, "notification_type": {"type":"string"} }
        }
      }
    },

    "terminal": {
      "type": "object",
      "properties": {
        "kind": { "enum": ["ptyxis", "gnome-terminal", "other", "headless"] },
        "pid":  { "type": "integer", "description": "the agent process (hook's parent chain match by agent.kind)" },
        "tty":  { "type": "string", "pattern": "^/dev/pts/[0-9]+$" },
        "scope_unit": { "type": "string", "description": "systemd scope from /proc/<pid>/cgroup, e.g. ptyxis-spawn-<uuid>.scope" },
        "tab_hint": { "type": "string", "description": "optional: title marker, uuid candidate; may be absent" },
        "host": { "type": "string", "description": "empty = local" }
      }
    },

    "project": {
      "type": "object",
      "properties": {
        "cwd":    { "type": "string", "maxLength": 256 },
        "root":   { "type": "string", "maxLength": 256, "description": "git toplevel if cheap to find" },
        "branch": { "type": "string", "maxLength": 80 },
        "name":   { "type": "string", "maxLength": 60 }
      }
    },

    "capabilities_hint": { "type": "object", "description": "optional; shim echoes adapter's declared caps on session_start so the hub can render honest UI" }
  }
}
```

Design notes (INFERENCE unless cited):
* `resolved` exists because Claude/Codex have **no `PermissionResolved`**. The Bob adapter maps `PermissionResolved` to it directly (SOURCE `bob.js`); for Claude/Codex the mapping uses the next `PostToolUse`/`PostToolUseFailure`/`UserPromptSubmit`/`Stop` of that session, and the reconciler can use `waiting→busy` in `~/.claude/sessions/<pid>.json`. `resolution:"unknown"` is allowed, and the hub treats it as "no longer waiting".
* `lost` is emitted **by the hub** (liveness), never by an adapter.
* Backward compatibility rule: the hub accepts any `schema_version` ≤ its own; unknown fields are dropped; unknown `event.type` is shown as generic `working` with a "doctor" warning.

### A4.3 Capability negotiation

Each agent mapping declares what it can do. The shim sends it once on `session_start` (and the hub caches it per `agent.kind`); the UI hides controls an agent can't honour (e.g. no auto-approve switch on Gemini; "approval state unknown" instead of "working").

```toml
# agents.d/bob.toml  (declarative adapter: no code)
kind = "bob"
adapter = "bob-hooks@1"
wire = "claude-hooks"            # input fields + reply shape shared by claude/codex/bob

[capabilities]
observe  = ["session", "working", "needs_permission", "needs_answer", "needs_form", "turn_done", "idle", "resolved"]
decide   = ["permission_allow", "permission_deny"]     # NOT question_answer, NOT updatedInput (Bob ignores it)
resolved = "native"                                   # PermissionResolved exists
liveness = ["pid"]                                    # pid from process tree
blocks_agent_while_hook_runs = ["PermissionRequest", "PermissionResolved"]
forced_prompts_survive_allow = true                   # DESIGN §2: workspace/security checks still prompt

[events]                                              # native event → normalized
"SessionStart"       = { type = "session_start" }
"UserPromptSubmit"   = { type = "working" }
"PermissionRequest"  = { type = "needs_permission", blocking = true, decidable = true, tool = "$.tool_name", summary = "@summarize(tool_name, tool_input)" }
"PermissionResolved" = { type = "resolved", resolution = "$.outcome" }      # approved|rejected|cancelled
"PreToolUse"         = [ { match_tool = "^ask_followup_question$", type = "needs_answer", blocking = true, summary = "@question($.tool_input)" } ]
"PostToolUse"        = [ { match_tool = "^ask_followup_question$", type = "resolved", resolution = "answered" },
                         { type = "working" } ]
"Notification"       = [ { when = "$.notification_type == 'elicitation_dialog'",     type = "needs_form" },
                         { when = "$.notification_type == 'elicitation_url_dialog'", type = "needs_form" },
                         { when = "$.notification_type == 'idle_prompt'",            type = "idle" },
                         { when = "$.notification_type == 'permission_prompt'",      type = "noop" } ]   # already seen via PermissionRequest
"Stop"               = { type = "turn_done", turn_summary = "@trunc($.last_assistant_message, 160)" }
"SessionEnd"         = { type = "session_end" }

[reply]
permission_allow = '{"hookSpecificOutput":{"hookEventName":"PermissionRequest","decision":{"behavior":"allow"}}}'
permission_deny  = '{"hookSpecificOutput":{"hookEventName":"PermissionRequest","decision":{"behavior":"deny","message":"@reason"}}}'
```

```toml
# agents.d/codex.toml  (what I expect to need; to be validated when access arrives)
kind = "codex"
adapter = "codex-hooks@1"
wire = "claude-hooks"
[capabilities]
observe  = ["session", "working", "needs_permission", "turn_done"]     # no Notification event; questions/idle unknown (E-C3, E-C4)
decide   = ["permission_allow", "permission_deny"]                     # updatedInput/updatedPermissions "fail closed today"
resolved = "inferred"                                                  # next PostToolUse / Stop
liveness = ["pid"]
needs_hook_trust = true                                                # /hooks review by hash after install and after every change
[events]
"SessionStart"      = { type = "session_start" }
"UserPromptSubmit"  = { type = "working" }
"PermissionRequest" = { type = "needs_permission", blocking = true, decidable = true }
"Stop"              = { type = "turn_done" }
"SessionEnd"        = { type = "session_end" }
"PostToolUse"       = { type = "working" }          # also resolves a pending needs_permission
```

Claude Code is the same shape plus `Notification[permission_prompt|idle_prompt|elicitation_*|agent_needs_input]`, `Elicitation`, `StopFailure → turn_done{error}`, and for `AskUserQuestion` `decide=[]` because an allow needs `updatedInput` with answers (DOCS hooks.md L2094/2161).

**Per-agent answer formats (all verified in docs/source):**

| Agent | Allow | Deny | Notes |
|---|---|---|---|
| Bob 2.1.0 | `{"hookSpecificOutput":{"hookEventName":"PermissionRequest","decision":{"behavior":"allow"}}}` | same with `"deny"`, `message`, `interrupt` | `updatedInput` ignored (SOURCE bob.js `Mws`). DESIGN §6.1 sketches a flatter `{"behavior":"allow"}`; per the source above, the **nested form is what the 2.1.0 parser reads** — please confirm in E7 |
| Claude Code | same | same | extra `updatedInput`, `updatedPermissions` (e.g. `setMode`), `interrupt` (DOCS hooks.md) |
| Codex | same | same | `updatedInput`, `updatedPermissions`, `interrupt` "fail closed today"; any deny wins (DOCS hooks) |
| Gemini CLI | not possible via hook | — | Notification is observe-only; auto-approve there is a CLI/policy concern |

The adapter's `[reply]` table is therefore only needed to differ if a future agent deviates; `wire = "claude-hooks"` covers three agents.

### A4.4 Adapter contract

Two tiers, so "extend to a new agent" is either a data file or ≤150 lines.

**Tier A — declarative (TOML mapping, above).** Handles any agent whose hooks deliver JSON on stdin with a discriminator field, and accept a JSON reply on stdout.

**Tier B — Python adapter** for the rest (e.g. a `notify`-style agent with argv JSON, or a reconciler):

```python
# adapters/base.py  (stdlib only; loaded by the shim and, for reconcilers, by the hub)
from typing import Protocol, Iterable, Mapping, Any

class Capabilities(TypedDict):
    observe: list[str]        # subset of event types it can emit
    decide:  list[str]        # "permission_allow","permission_deny","question_answer"
    resolved: str             # "native" | "inferred" | "none"
    liveness: list[str]       # "pid","lease","registry"
    hook_trust_required: bool
    blocking_events: list[str]# native events that block the agent while the shim runs

class ProcessCtx(TypedDict):  # computed once by the shim
    agent_pid: int; tty: str|None; scope_unit: str|None; cwd: str; env_hint: Mapping[str,str]

class Adapter(Protocol):
    kind: str
    version: str                       # adapter version, goes into events & conformance report
    capabilities: Capabilities

    # --- install/doctor: merge-only, idempotent, dry-run by default
    def plan_install(self, home: Path) -> list["ConfigPatch"]: ...   # e.g. add hooks to ~/.bob/settings/settings.json
    def doctor(self, home: Path) -> list["Check"]: ...               # hooks present? trusted? version in tested range?

    # --- runtime (in the shim; must be pure and < 5 ms)
    def identify(self, native_argv: list[str], native_stdin: bytes) -> "NativeEvent": ...
    def normalize(self, ev: "NativeEvent", ctx: ProcessCtx) -> Iterable["Event"]: ...   # scrubbing happens HERE
    def reply(self, ev: "NativeEvent", d: "Decision") -> bytes | None: ...              # native stdout/exit code; None = no decision

    # --- optional reconciler (runs in hub, read-only)
    def snapshot(self) -> Iterable["SessionSnapshot"]: ...   # e.g. bob.db tasks with live lease; claude sessions/<pid>.json
```

Rules every adapter must obey (checked by the conformance suite):
1. Never emit native payload fields except those in the schema; never log payloads.
2. Always return exit 0 and valid output within the timeout; on any exception emit nothing.
3. A decision is returned only for events whose `decidable=true` **and** capability `decide` contains the verb.
4. Idempotent installation that **merges** into the agent config, preserves unknown keys, writes a backup, and prints a diff (dry-run default).

**Decision engine** (policy, not adapter): shim reads `$XDG_RUNTIME_DIR/notify-hub/mode.json` (DESIGN §8), evaluates scope/expiry/guardrails on the *full* native input, and only if the adapter declares `decide ⊇ permission_allow` asks `adapter.reply(...)`. Anything uncertain → `None`. Emits `auto_decision` for audit regardless.

### A4.5 Terminal driver interface (so the jump logic is not agent-specific)

```python
class TerminalDriver(Protocol):
    kind: str                                   # "ptyxis"
    def locate(self, ctx: ProcessCtx) -> "TerminalLocator": ...   # tty, scope_unit, tab_hint
    def focus(self, loc: "TerminalLocator", activation_token: str|None) -> "FocusResult": ...  # window | tab | failed
```
Agent adapters never import it; the hub picks the driver from `event.terminal.kind`. The E1–E4 outcomes in DESIGN only change this driver.

### A4.6 Conformance tests (so extensibility is *testable* when OpenAI access arrives)

**Fixture layout**

```
conformance/
  fixtures/<agent>/<agent-version>/<scenario>/
      01.native.json          # raw hook stdin as recorded (scrubbed), one file per hook invocation
      01.env.json             # {"argv":[…], "pid_chain": […]} minimal context
      expected.events.json    # golden normalized events (ts/seq masked)
      expected.reply.<n>.json # golden stdout per invocation (or "none")
  scenarios.yaml             # list + required capability per scenario
  schema/event.v1.json
```

**Scenarios (each tagged with the capability that makes it mandatory)**

| ID | Scenario | Needs capability |
|---|---|---|
| S1 | start → prompt → reply → end | session, working, turn_done |
| S2 | tool needs permission, user approves | needs_permission, resolved |
| S3 | same, user denies | needs_permission, resolved |
| S4 | mode on → shim answers allow; golden reply bytes | decide:permission_allow |
| S5 | mode on, **guardrail hit** → no reply, event still emitted | decide |
| S6 | forced prompt after allow (agent shows prompt anyway; no resolved within ~1 s) | needs_permission |
| S7 | agent asks a question | needs_answer |
| S8 | MCP form/URL | needs_form |
| S9 | idle after turn | idle |
| S10 | session killed with SIGKILL → hub emits `lost` | liveness |
| S11 | two sessions interleaved, different cwd | session isolation |
| S12 | **secret canary**: `tool_input` contains `CANARY-9f3a…`; assert absent from socket bytes, logs, notifications | privacy (all agents) |
| S13 | hub down / socket missing / mode file corrupt | fail-open, no reply |
| S14 | latency: p95 shim wall time < 30 ms over 200 runs | performance |

**Three test layers**

1. **Replay (CI-fast, no agent needed):** feed each `NNN.native.json` to `hub-hook --agent X` with a fake socket; compare to goldens. Works for Bob and Claude today, from recordings.
2. **Recorder (to produce fixtures for a new agent):** `HUB_RECORD=/path hub-hook …` dumps the *raw* stdin to a 0600 file, opt-in, with a scrubber pass (replace values of keys named `command|content|prompt|text|*key*|*token*` by `<redacted:len>` but **keep keys and structure**, which is what the mapping needs). Add a `conformance record --agent codex --scenario S2` guided mode that tells you what to do in the agent ("run this prompt, approve the first prompt") and stores the capture. This is DESIGN's E5/E7 formalised.
3. **Live smoke (when the agent is available):** `conformance live --agent codex` starts the hub in a temp runtime dir, you drive the scripted prompts, and it asserts the *state sequence* (e.g. `working → needs_permission → resolved → working → turn_done`) rather than raw bytes. Output = a **capability report** (`supported / not-observed / failed` per scenario), which becomes the agent's declared `capabilities` in `agents.d/<kind>.toml`. This is the test of "extensible to Codex": the pass criterion is *no hub code change*; only a TOML plus fixtures.

**Acceptance levels for a new agent**
* **L0 observe:** S1, S9, S10, S12, S13.
* **L1 attention:** + S2, S3, S7 (if the agent exposes it), S11.
* **L2 decide:** + S4, S5, S6, S14.

Schema tests: validate every emitted event against `event.v1.json` (dev-only dependency `jsonschema`, MIT; or a 60-line hand validator to keep the runtime stdlib-only).

**Pre-registered Codex unknowns** to answer by running the harness (INFERENCE now): does `PermissionRequest` fire for `request_user_input`-style questions? Is there any idle signal? How does `/hooks` trust interact with automated install? Does `PermissionRequest` fire for every prompt (e.g. sandbox escalation) and what does Codex do on a forced prompt after `allow`? Does the hook block the TUI while running (use `async:false`, the default)?

### A4.7 Where this changes DESIGN.md (no edits made; suggestions only)

1. §6.1 shim becomes `hub-hook --agent <kind>` with mapping files; `bob-notify-hook` is a thin alias.
2. §7 state names → add `needs_form`, `resolved`, and the "approval state unknown" state, keyed off capability.
3. §8.1: confirm the **nested** reply format for Bob (E7).
4. §6.2: add optional reconcilers (Bob DB lease, Claude sessions registry) — they strengthen R4 ("no false all-clear") cheaply.
5. Hook registration on Codex requires a one-time `/hooks` review per hook hash — `doctor` must say so, and an upgrade of the shim path invalidates trust.
6. Replace the env assumption of "Bob only" in names (`bob-hub`, `bobctl`) with neutral names if the project is meant to be generic (naming only).

---

## A5 — When would adopting be better, and the minimal viable build

### A5.1 What would flip the decision to "adopt"

Adopt/extend an existing tool **only if all** of these became true:
* It supports (or accepts as a config-only plugin) **Bob** hooks incl. `PermissionRequest` — e.g. agent-deck or talpy-den adds a "bob" provider, or exposes a documented **local event socket/file** we can feed (talpy-den's `jobs.json` is read-only output, not input).
* It works **without tmux and without owning the pty**, in separate Ptyxis tabs.
* Licence MIT/Apache/BSD, active ≤ 6 months, no data leaving the machine by default, installable from source at a pinned commit.
* It exposes a **live, scoped, time-boxed permission switch** (none of the surveyed tools do; yolonot has static policy only).
* GNOME Shell 51 support or a non-extension UI path.

Practical triggers to re-check in 3–6 months: agent-deck adding a generic "hook event" ingestion API; talpy-den bumping `shell-version` to 51 *and* adding a non-Claude provider; ACP proxy chains landing (would enable a *neutral* observer between TUI and agent, still not for TUIs); IBM shipping a Bob notification feature.

### A5.2 Minimal viable build if nothing fits (matches DESIGN Phase 1, made generic)

~600–900 lines of Python 3 stdlib + PyGObject, in this order:

1. **Schema + mapping loader + shim** `hub-hook --agent bob|claude|codex` (~250 lines): read stdin, apply `agents.d/<kind>.toml`, scrub, enrich (`/proc` pid→tty→scope), `sendto` datagram, fail-open. TOML parsing via stdlib `tomllib`.
2. **Hub** (~300 lines): socket-activated datagram receiver, session registry + state machine from DESIGN §7 (keyed by `kind:id`), liveness poll, freedesktop notification with action (`Gio.DBus`), tray via appindicator (already enabled), sounds.
3. **Auto-approve** (~100 lines): `mode.json` writer in hub, evaluator in shim (scope, expiry, guardrails), `auto_decision` audit events, `hubctl auto on|off --for 30m`.
4. **`doctor` + installer** (~100 lines): merge hooks into `~/.bob/settings/settings.json` and `~/.claude/settings.json` (dry-run default, backup), report Codex trust state later.
5. **Conformance harness** (replay + recorder, ~150 lines) with Bob and Claude fixtures captured from E5/E7.
6. Terminal driver `ptyxis` last, as soon as E1–E4 finish (jump may be window-level only; talpy-den's docs show that tab-level jump in Ptyxis is not currently solved by others either — SOURCE talpy-den docs/gnome.md, troubleshooting.md).

Skip in v1: pty scraping, ACP, OTel, Shell extension (Phase 2), any network sink.

---

## Experiments to add (beyond DESIGN E1–E8)

| ID | Question | How | Pass |
|---|---|---|---|
| E9 | Does Bob's `tasks.status` / `task_pending_approvals` / `updated_at` reveal "blocked on permission/question" for CLI sessions? | While a prompt is open in a test session, run `sqlite3 -readonly` queries (counts and timestamps only, never content) | Know whether the DB can serve as a reconciler for `needs_permission` |
| E10 | Claude Code: does `PermissionRequest` fire for `AskUserQuestion`, what does `~/.claude/sessions/<pid>.json` show during a prompt, and what correlates a `PermissionRequest` with its resolution (no `tool_use_id` on that event)? | Dump hook stdin + watch registry file | Reliable resolve rule |
| E11 | Does the shared reply JSON work unmodified in Bob (nested `decision.behavior`)? | Throwaway hook | Prompt skipped |
| E12 | Shim latency with `tomllib` + mapping (<30 ms) | `time` × 200 | p95 < 30 ms |
| E-C1..C4 | Codex unknowns listed in A4.6 | Run `conformance record/live` when access arrives | Capability report committed to `agents.d/codex.toml` |

## Risks

* **Hook-protocol drift:** Bob docs lag the binary (hook list), Codex marks `updatedInput` etc. "fail closed today". Mitigation: `doctor` records agent version, conformance replay in CI, "tested versions" list in each mapping.
* **Codex hook trust (hash-pinned):** every shim update re-triggers `/hooks` review; auto-install can't bypass it (`--dangerously-bypass-hook-trust` exists but should not be used).
* **Claude has no `PermissionResolved`:** resolve is inferred; a missed `PostToolUse` could leave a stale "waiting". Mitigation: reconciler (registry/lease) and a max-age on blocking waits that downgrades to "state unknown".
* **Forced prompts after `allow`** differ per agent (documented for Bob, Claude "actions no mode auto-approves"; unknown for Codex) → S6 test and R8 alert.
* **Undocumented registries** (Claude `sessions/*.json`, Bob SQLite) may change: reconcilers are optional and observe-only.
* **Jump-to-tab on Ptyxis remains unsolved** industry-wide (talpy-den: "window comes up, but not the tab"); keep T1 ladder from DESIGN.
* **Bob agent-ops telemetry** exports to external endpoints when its flag is on; keep hooks as the only integration and check that `telemetry.excludePayload` policy is respected.
* **AI-generated third-party code** (talpy-den admits it): another reason to reference rather than depend.

## Sources

DOCS
* Bob docs (via `search_ibm_docs bob`): `shell/features/acp_internal.md`, `shell/configuration/lifecycle-hooks_internal.md`, `shell/configuration/configuring_internal.md`, `shell/configuration/telemetry-data-shell_internal.md`
* https://agentclientprotocol.com/protocol/tool-calls · /protocol/prompt-turn · /get-started/agents · /rfds/elicitation · /rfds/proxy-chains · /rfds/streamable-http-websocket-transport
* https://code.claude.com/docs/en/hooks.md · https://code.claude.com/docs/en/monitoring-usage.md
* https://developers.openai.com/codex/hooks · https://developers.openai.com/codex/config-advanced
* https://github.com/google-gemini/gemini-cli/blob/main/docs/hooks/reference.md
* https://github.com/open-telemetry/semantic-conventions-genai (docs/gen-ai/*)

SOURCE (shallow clones in `/tmp/pa/`, read only): agent-deck@0b4bc1d, agent-of-empires@80a0001, ccmanager@b0948dd, claude-squad@070eb93, code-notify@ef55138, talpy-den@dcb23e6, Lucarne@5fe9244, agent-hooks@f0f660d, yolonot@e835e45, agentsview@9401967, mjolnir@5280527, vibe-kanban@HEAD; `bob.js` 2.1.0 (`/home/tomek/.npm-global/lib/node_modules/@ibm/bob/dist/bob.js`, grep only).

LOCAL (read-only): `~/.bob/db/bob.db` schema + non-content queries; `~/.bob/logs/shell/*.log` module counts; `~/.claude/sessions/*.json` keys; `/proc/<pid>/{cmdline,cgroup,fd/0}` for two live Bob processes.
