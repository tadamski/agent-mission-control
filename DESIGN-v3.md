# Agent Attention Hub — design v3 (multi-agent, research-backed)

Status: **DRAFT v3 for discussion** (no product code written; research labs exist under `lab/`)
Date: 2026-12-04
Supersedes: [`DESIGN.md`](DESIGN.md) (v2, Bob-only). Keep v2 for history; where they differ, **this file wins**.
Evidence: [`research/01…06`](research/). Every claim below is tagged **[V]** verified locally, **[S]** read from source, **[D]** documentation, or **[I]** inference.

Working name: **Agent Attention Hub** (formerly "Bob Notify Hub"), because the core is now agent-agnostic.

## 1. Goal (unchanged, now agent-agnostic)

For every AI coding agent session I run (IBM Bob Shell and Claude Code today, OpenAI Codex soon, others later), in separate Ptyxis tabs on Fedora/GNOME Wayland:

1. **Know the moment an agent is waiting for my feedback**: permission, question, form, "done, what next?". Blocked waits are the most important.
2. **See all sessions at a glance** (queue ordered by how blocked and how long).
3. **Jump to the exact terminal session.**
4. **Switchable "allow all"**: live, scoped, time-boxed, guarded, visible; off by default.
5. Add a new agent by **configuration plus fixtures, not hub code**. Prove it when Codex access arrives.

Non-goals: tmux/multiplexers, replacing the terminal, changing the agents.

## 2. What the research changed

### 2.1 Resolved doubtful points

| # | Doubt | Verdict | Evidence | Design impact |
|---|---|---|---|---|
| D1 | Is the cgroup scope UUID usable for `focus-tab-by-uuid`? | **No.** Two independent random UUIDs in two processes; focusing with the scope UUID is a silent no-op. | [S] Ptyxis 50.1 `ptyxis-tab.c:1507`, `ptyxis-run-context.c:1138,1146` (research 04) | L2 (exact tab) is **not available on Fedora's Ptyxis 50.1**. E1 is closed. |
| D2 | Is there another way to learn the tab UUID? | **Upstream fix exists, unreleased:** commit `fb9b536` (2026-10-21) exports **`PTYXIS_TAB`** to child processes. On `main` (52.alpha) only, not in 50.1 or `gnome-50`; Fedora ships 50.1-6.fc45. | [S] research 04 | Shim reads `PTYXIS_TAB` **optionally**; exact-tab jump lights up when Ptyxis gains it (local backport or Fedora update). |
| D3 | What is the "blue line"? | The **visual-bell strip of the *active* tab**. A bell in a background tab shows nothing. | [S] research 04 | Bells are useless as an alert channel here. |
| D4 | Can a program trigger Ptyxis's own tab-aware notification? | Ptyxis posts only "Command completed" from VTE `shell.preexec/precmd` (≥ 250 ms, window not focused). Click target is the exact tab UUID, and it raises the window. OSC 9 / 777 / BEL do **not** trigger it. A **forged `precmd/preexec` sequence written to a tab's tty** should, but it's untested. Window-active-but-tab-inactive gets a "needs attention" dot on the tab. | [S] research 04 | New candidate trick **E2′**: gives an exact-tab jump *without* `PTYXIS_TAB`. Untested, hacky. |
| D5 | Does a hook `allow` skip Bob's prompt? | **Yes.** `PermissionResolved: approved` arrives ~25 ms after the hook returns. `deny` → `rejected`. | [V] research 01 §2 | Auto-approve design confirmed. |
| D6 | What is the exact reply format? | **Nested:** `{"hookSpecificOutput":{"hookEventName":"PermissionRequest","decision":{"behavior":"allow"}}}`. v2's flat `{"behavior":"allow"}` was wrong. Same shape for **Bob, Claude Code and Codex**. | [V] Bob, [V] Claude, [S] Codex | One reply builder, tiny per-agent differences. |
| D7 | Forced prompts after `allow`? | **Confirmed for Bob:** a write outside the workspace still prompted; **no `PermissionResolved` follows** until the user answers. Claude: `deny` rules win, hook `allow` overrides `ask` rules, `AskUserQuestion` can't be answered by a bare allow. | [V] research 01, 02 | Hub rule: after an auto-allow, **no resolved event within ~100 ms ⇒ it's a real wait** → alert. |
| D8 | Does Bob's `Ctrl+Y` hide events (T11)? | **Yes, nothing fires** (no `PermissionRequest`/`Resolved`). A tool running with no preceding request is just "working". `/permissions` is the folder-trust dialog, not a toggle. | [V] research 01 Q3 | T11 closed. Bob's native auto-approve is invisible to the hub; hub-owned mode is the only visible one. |
| D9 | Do hooks fire everywhere? | Project hooks fired under `/home/tomek/workspace`. A folder with **no trust entry shows a blocking trust dialog**; untrusted ⇒ **global and workspace hooks silently dropped** (source), contradicting the older IBM docs page. | [V]+[S] research 01 Q4 | Need a `doctor`/liveness view: a session that never reports is "unmonitored", not "fine". |
| D10 | Do Bob hooks see the tty and terminal? | Hook's parent = Bob worker; `/proc/<ppid>/fd/0` = `/dev/pts/N`; cgroup inherited. **No tab/session id in env.** Claude: use `$CLAUDE_PID` (hook has no tty of its own). Codex: `$PPID` [S]. | [V] Bob, Claude | Locator = `{pid, tty, scope}`, plus optional `PTYXIS_TAB`. |
| D11 | Bob timings | `permission_prompt` Notification at **6.0 s**, `idle_prompt` exactly **60 s** after `Stop`. Hook timeout 10 s ⇒ prompt appears 10 s late if the shim hangs. | [V] research 01 Q6–Q7 | Shim must never hang; use a short explicit timeout. |
| D12 | Does Bob set tab titles / bell? | **No** OSC 0/2, 9, 777 or BEL. Claude **does** set OSC 0 titles with state glyphs (`✳` idle, `◐/◑` working) and session name. | [V] research 01 Q8, 02 C4 | For Bob the hub/shim must set titles if we want a marker (E3). For Claude it is free. |
| D13 | Bob follow-up question payload | `PreToolUse[ask_followup_question]` has `question` and **`suggestion_a/b/c`** flat keys; the answer shows up in `PostToolUse.tool_response`. No `PermissionRequest`/`Notification`. | [V] research 01 §1.2 | Show question + suggestions in the alert. Treat `tool_response` as private. |
| D14 | MCP elicitation form in Bob Shell | **Cannot occur** in Bob Shell 2.1.0 (client doesn't advertise elicitation; enabled only for non-CLI hosts). | [V]+[S] research 01 §1.4 | `needs_form` kept for Claude/Codex and future Bob hosts. |
| D15 | Claude Code events | 34 events incl. immediate `PermissionRequest`, `Elicitation`, `Stop`, `SubagentStop`. `AskUserQuestion` fires `PermissionRequest` too (filter on `tool_name`). **No "permission resolved" event**: a user "No"/Esc fires nothing. Workaround: undocumented `~/.claude/sessions/<pid>.json` (`status`, `waitingFor`). | [V] research 02 | Resolution is *inferred*; reconciler needed. |
| D16 | Codex | 14-event hook engine, same wire format and reply; config in `~/.codex/config.toml` `[[hooks.<Event>]]`; hooks are **hash-pinned (every shim change re-triggers a `/hooks` trust review)**; no 60 s idle event (hub timer covers it); first-class `Interrupt`. | [S] research 03 (not run; no access) | Same shim; Codex needs a verification pass (§8). |
| D17 | Existing tools to adopt? | **None** fits: nothing supports Bob; dashboards need tmux or own pty; the only GNOME one (talpy-den, MIT) is Claude-only, targets GNOME 49/50 and can't select a Ptyxis tab. | [D][S] research 06 | **Build small**, borrow ideas (talpy-den's registry reading, yolonot's rule syntax, agent-hooks' adapters). |
| D18 | Is ACP / OpenTelemetry the common core? | **No.** ACP replaces the TUI; OTel reports after the fact and knows nothing about "waiting for a human". Optional later adapters. | [D] research 06 A2 | Native hooks stay the core. |
| D19 | GNOME notification behaviour | **`critical` does *not* keep the banner on screen**; use `resident` + a persistent tray indicator. The `ActivationToken` signal exists; forward the token (`activation-token` platform-data) to Ptyxis at once (valid ~1 s). Use `Gio.Notification` from a `Gio.Application` with a `.desktop` file. | [V]+[S] research 05 | Phase 1 persistence comes from the **tray label**, not the banner. |
| D20 | Tray indicator capability | `AppIndicator3` supports **icon + text label** in the panel, and the installed extension renders it. So a useful top-bar badge needs **no custom Shell extension**. | [V]+[S] research 05 | Phase 2 extension is now optional (see D21). |
| D21 | Focus awareness | **Impossible outside an extension** on Wayland (`Shell.Introspect` → AccessDenied). Extension: `global.display.focus_window`. | [V] research 05 | Alert suppression for "the tab I'm looking at" is Phase 2. |
| D22 | Shell extension logistics | ES modules; first load of a new extension needs **logout** on Wayland; `ReloadExtension` is gone in 51; later changes via `disable`/`enable`. | [V] research 05 | Budget for it; keep it thin. |
| D23 | Sound | `canberra-gtk-play --id window-attention` / `complete` respects the user's event-sound setting; `pw-play` bypasses it. | [V] research 05 | Use canberra by default. |

### 2.2 Still open (needs a human or access)

| # | Open point | Why open | Who/what resolves it |
|---|---|---|---|
| O1 | Does the **forged precmd/preexec trick (E2′)** produce a notification that raises the exact tab? | Source says yes; never run | You, in a throwaway Ptyxis window (safe) |
| O2 | Does our **forwarded activation token actually raise Ptyxis** on GNOME 51 (E4)? | Source says plausible; never run | A tiny prototype |
| O3 | Is **`PTYXIS_TAB`** worth a local backport rebuild, or do we wait for Fedora? | Decision, ½–1 day of packaging | You |
| O4 | Bob: `DONT_TRUST` behaviour, forced prompt via `.bob/settings.json`, `Notification` for forced prompts, `PreCompact/PostCompact`, `bob.db` as a reconciler (E9) | Not exercised | Small follow-up lab |
| O5 | Claude: `auto`/`bypassPermissions` modes, kill/close semantics, subagent tool events, hot reload, resolve inference rule (E10) | Unverified | Small follow-up lab |
| O6 | **Codex everything** (runtime) | No access | Conformance run when access arrives (§7) |
| O7 | Does `critical` bypass DND (`show-banners=false`)? | Inference only | One labelled test notification |
| O8 | Shim p95 latency with TOML mapping < 30 ms (E12) | Not measured | Prototype |

## 3. Architecture

Same shape as v2, made generic. Everything past the shim only knows **normalized events**.

```mermaid
flowchart LR
  subgraph Agents["Agent sessions (Ptyxis tabs)"]
    BOB["Bob Shell"]
    CLA["Claude Code"]
    COD["Codex (later)"]
    NEW["next agent"]
  end
  BOB & CLA & COD & NEW -- "native hook JSON (stdin)" --> SHIM
  subgraph SHIM["hub-hook --agent KIND  (stdlib Python, ≤30 ms, fail-open)"]
    MAP["agents.d/KIND.toml<br/>(event map + capabilities)"]
    ADP["optional adapter class<br/>(only if wire format differs)"]
    POLY["policy file reader<br/>(auto-approve decision)"]
  end
  POLF[("policy.json<br/>$XDG_RUNTIME_DIR/agent-hub/")] --> POLY
  SHIM -- "native reply on stdout (allow)" --> BOB & CLA & COD
  SHIM -- "normalized event, datagram, 0600" --> HUB
  subgraph HUB["hub (systemd --user, socket-activated)"]
    REG["Session registry + wait queue"]
    ALR["Alert policy + escalation"]
    LIV["Liveness (/proc, optional reconcilers)"]
    AUD["Auto-approve audit (memory)"]
  end
  HUB --> POLF
  HUB -- "Gio.Notification (resident, actions)" --> GN["GNOME notifications"]
  HUB -- "AppIndicator3 icon + label" --> TRAY["Top-bar indicator + menu"]
  HUB -- "canberra sounds" --> SND["Audio"]
  HUB -- "D-Bus org.agenthub.Hub" --> EXT["Shell extension (Phase 2, optional)"]
  HUB -- "TerminalDriver.jump(locator)" --> PTX["Ptyxis driver<br/>(focus-tab-by-uuid + token)"]
  CTL["agentctl auto on|off ..."] --> HUB
```

### 3.1 Why one shim works for all three agents

[D][V][S] Bob, Claude Code and Codex share the same hook wire format for what we need:

| Aspect | Bob 2.1.0 [V] | Claude Code 2.1.336 [V] | Codex @0192da5 [S] |
|---|---|---|---|
| Input | JSON on stdin | same | same |
| Common fields | `session_id, cwd, hook_event_name` | same + `permission_mode, prompt_id, agent_id` | same + `turn_id, model, permission_mode` |
| Permission wait | `PermissionRequest` (immediate) | `PermissionRequest` (immediate) | `PermissionRequest` |
| Auto-approve reply | `hookSpecificOutput.hookEventName="PermissionRequest"`, `decision.behavior="allow"` | same | same (+ `"continue":true`) |
| Deny | `behavior:"deny"` + `message` | same (exit 2 is **not** a decision) | same (exit 2 also denies) |
| Question | `PreToolUse[ask_followup_question]` | `AskUserQuestion` via `PreToolUse`/`PermissionRequest` | `PreToolUse[request_user_input]` |
| Form | none in Shell (D14) | `Elicitation` (immediate) | `PermissionRequest`/`PreToolUse` for MCP |
| Turn done | `Stop` | `Stop` (`SubagentStop`) | `Stop` |
| Idle | `Notification[idle_prompt]` 60 s | same | **none** (hub timer) |
| Resolved | `PermissionResolved` | **none** (infer) | **none** (infer) |
| Session end | `SessionEnd` (not on kill/close) | same (1.5 s budget) | `SessionEnd` |
| Config | `~/.bob/settings/settings.json` JSON | `~/.claude/settings.json` JSON | `~/.codex/config.toml` TOML (or `hooks.json`) |
| Terminal locator | ppid (Bob worker) | **`$CLAUDE_PID`** | `$PPID` |
| Install caveat | trusted folder needed | merge into existing `autoMode`/`preferredNotifChannel` settings | hash-pinned: every shim change re-triggers `/hooks` review |

### 3.2 Normalized event (v1 sketch; full schema in research 06 §A4.2)

One datagram = one event ≤ 2 KB, UTF-8, **no native payload copied**.

```json
{
  "schema_version": 1, "ts": 1796000000.123, "seq": 42,
  "agent":   {"kind": "bob|claude|codex|…", "version": "2.1.0"},
  "session": {"id": "…", "pid": 1494699, "name": "api-gateway"},
  "project": {"cwd": "/home/tomek/workspace/x", "name": "x", "branch": "main"},
  "terminal":{"kind": "ptyxis", "tty": "/dev/pts/10", "scope": "ptyxis-spawn-…", "tab_id": null},
  "event": {
    "type": "session_start|working|needs_permission|needs_answer|needs_form|turn_done|idle|session_end|resolved|auto_decision|unmonitored",
    "tool": "execute_command",
    "summary": "mvn -o test …",
    "options": ["Blue","Green","Red"],
    "resolved_by": "approved|rejected|cancelled|inferred",
    "decision": "allow|none", "guardrail": null
  }
}
```

### 3.3 Normalized state model and resolution rules

| State | Entered | Cleared by | Urgency |
|---|---|---|---|
| `wait:permission` | `needs_permission` (or an auto-allow not resolved within ~100 ms) | Bob `PermissionResolved`; Claude/Codex **inferred**: next `PostToolUse` / `UserPromptSubmit` / `Stop` / registry status change / max-age → "state unknown" | 🔴 |
| `wait:answer` | `needs_answer` | answer's `PostToolUse`, `UserPromptSubmit` | 🔴 |
| `wait:form` | `needs_form` | form result / next event | 🔴 |
| `wait:next_prompt` | `turn_done` | `UserPromptSubmit` | 🟡 |
| `idle` | Bob/Claude idle notification, or hub timer 60 s after `turn_done` | `UserPromptSubmit` | 🟢 |
| `working` | prompt, tool events, resolved | `turn_done`, wait events | – |
| `lost` / `ended` | pid gone / `session_end` | grace period | – |
| `unmonitored` | agent known but hooks absent/untrusted/never reported | n/a | ⚠ |

Capability negotiation: each agent's mapping file declares what it can **observe** and **decide** (`can_see_questions`, `can_see_resolved`, `can_auto_approve`, …). The hub degrades gracefully (e.g. no resolved event ⇒ rely on inference and max-age).

### 3.4 Extension points

1. **Declarative mapping** `agents.d/<kind>.toml`: native event → normalized event; field paths for tool/summary/options; reply template for allow/deny; locator rule (`ppid` / `env:CLAUDE_PID`); capabilities; tested versions. No code for hook-compatible agents.
2. **Adapter class** (≤150 lines Python) only if the wire format differs (e.g. a legacy `notify` argv-style integration).
3. **Reconcilers** (optional, read-only, observe-only): `/proc` liveness; Claude `~/.claude/sessions/<pid>.json`; Bob `bob.db` `tasks.locked_by` lease (unverified, O4).
4. **TerminalDriver** interface: `locate(env, pid) → Locator`, `jump(locator, token)`, `set_marker(locator, text)`. Ptyxis first; kitty/WezTerm/tmux possible later (research 04 P6).
5. **Sinks**: notifications, tray, sound, extension, later phone push.

## 4. Auto-approve mode (updated)

Same design as v2 §8 with these corrections:

- **Reply**: the nested `hookSpecificOutput…decision.behavior="allow"` form, produced by a per-agent reply template (Codex adds `"continue": true`). Never exit-code based for Claude.
- **Mode file** read per request (live on running sessions): scope (global/project/session), expiry, profile (guarded / no-guardrails), guardrail list. Expired or unreadable ⇒ **no reply** ⇒ normal prompt.
- **What cannot be auto-approved** (still alerts): Bob forced prompts (outside workspace, `~/.bob`, flagged commands); Claude `AskUserQuestion`, `deny` rules, things "no mode auto-approves"; Codex: to be verified. Shim must **filter by tool**: never reply `allow` to question tools (`AskUserQuestion`, `ask_followup_question`, `request_user_input`), plan approval, etc. [V Claude]
- **Detection of a forced prompt**: no resolved event within **~100 ms** of the allow (Bob `PermissionResolved` came 25 ms after) ⇒ raise as real `wait:permission` (alert text: "auto-approve couldn't cover this"). For Claude/Codex (no resolved event) use: no `PostToolUse` shortly after + registry `status=waiting`.
- **Bob's own `Ctrl+Y` is invisible** (D8). Hub shows only hub-owned mode. Optionally warn: "sessions may also be in native auto-approve".
- **Claude details**: honours `deny` rules, hook `allow` overrides `ask`, read-only commands never reach the hook. Avoid returning `updatedPermissions` (would persist rules).
- Everything else as v2: off by default, tmpfs, scoped, time-boxed, guarded, visible, audited (≤120-char summaries, in memory), fail-safe to "ask me".

## 5. Jump to the session (revised ladder)

| Level | What | Status today |
|---|---|---|
| L0 | Alert names the exact session (agent, project, branch, question/command) | **Certain** |
| L3 | **Recognisable landing**: Ptyxis raised and the tab is easy to spot. Claude sets `✳/◐ <name>` titles itself. For Bob (no titles) the shim/hub writes a title marker to the tty (E3; note `-T` forces ignore-OSC-title for that tab, and Bob adds a command suffix). Tab "needs attention" dot is free if D4 trick works. | **Likely** |
| L1 | Raise the correct window (extension; exact if one window per session) | Likely, Phase 2 |
| L2 | **Exact tab**: `focus-tab-by-uuid` with the tab UUID + forwarded activation token | **Blocked on Ptyxis 50.1.** Unlocks via **(a)** `PTYXIS_TAB` (backport or Fedora release), **(b)** E2′ forged-precmd notification trick |

Ranked options to reach L2 (research 04 §P6): **1** backport `fb9b536` into a local Ptyxis rebuild (½–1 day; only tabs spawned afterwards carry the var; goes away when Fedora ships it), **2** wait for the Fedora release, **3** forged-precmd trick, **4** one window per session + extension, **5** title markers. "Probe-calibration" from v2 is **dead** (no way to observe the result).

The shim stores `tab_id = $PTYXIS_TAB` when present, so L2 turns on automatically later with no redesign.

## 6. UI phases (revised)

**Phase 1: no Shell extension**
- `Gio.Notification` via a `Gio.Application` with a `.desktop` file; **resident**, with a **Go** action; `ActivationToken` forwarded to Ptyxis immediately (E4).
- **`AppIndicator3` tray with colour and a text label** (e.g. `2 ⛔ · 1 ✓`), menu = the wait queue (click to jump), the auto-approve toggle, and the recent auto-approved list. This is the persistent signal, since banners auto-dismiss even at `critical`.
- Sounds via `canberra-gtk-play` (`window-attention` for blocked, `complete` for done).
- `agentctl auto on|off [--session|--project|--global] [--for 30m]`, GNOME shortcut.
- `doctor`: lists sessions seen via `/proc` as agents but silent on hooks ("unmonitored").

**Phase 2 (optional now): Shell extension**
Only for what Phase 1 can't do: **focus-aware suppression** (R6) and richer popup UI. Thin, D-Bus client of the hub. Needs logout for first load; no `ReloadExtension`.

**Go extension-first only if** focus-aware suppression turns out to be a day-one need (research 05 G7).

## 7. Extensibility proof (so the Codex test is meaningful)

Pass criterion for "extendable": **a new agent works with a TOML mapping and fixtures, with no hub code change**.

- **Layers**: (1) *Replay* recorded native payloads through `hub-hook --agent X` against golden normalized events (Bob and Claude today); (2) *Recorder*: opt-in `HUB_RECORD`, scrubbed, guided scenarios; (3) *Live smoke*: scripted session, asserts the **state sequence** and emits a **capability report** that becomes the agent's declared `capabilities`.
- **Scenarios S1–S14** (research 06 §A4.6): start→end; approve; deny; auto-allow golden reply; guardrail hit; **forced prompt after allow**; question; form; idle; SIGKILL → lost; two interleaved sessions; **secret canary** (a planted secret must never appear in socket bytes, logs or notifications); hub down fail-open; latency p95 < 30 ms.
- **Acceptance levels**: **L0 observe** (S1, S9, S10, S12, S13) → **L1 attention** (+S2, S3, S7, S11) → **L2 decide** (+S4, S5, S6, S14).
- **Pre-registered Codex unknowns** (answered when access arrives): does `PermissionRequest` fire for `request_user_input`? any idle signal? how does hash-pinned `/hooks` trust interact with installation? what happens on a forced prompt after `allow`? does the hook block the TUI while running?
- Bob and Claude fixtures get recorded **now** from the labs (`lab/bob/events.jsonl`, `lab/claude/events*.jsonl`, scrub before committing).

## 8. Experiments still to run (in priority order)

| ID | Question | Method | Notes |
|---|---|---|---|
| **E2′** | Does a forged `vte.shell.preexec/precmd` written to a background tab's tty raise Ptyxis's own notification, and does clicking it focus **that tab**? | In a throwaway Ptyxis window with two plain-shell tabs | Safe; **you** run it |
| **E4** | Does a forwarded activation token raise Ptyxis (not just flash)? | Prototype notification + `Actions.Activate focus-tab-by-uuid` with `activation-token` | Needs a real tab UUID: use `PTYXIS_TAB` from a throwaway `ptyxis -s` build, or `Application.Activate` for window-level |
| **E3** | Can we set a tab title / marker on a Bob tab without Bob overwriting it, and does `-T` interfere? | Write OSC 2 to the pts from the shim | |
| **E9** | Does `bob.db` (`tasks.locked_by`, `task_pending_approvals`) serve as a reconciler? | Read-only queries during a live prompt | Counts/timestamps only |
| **E10** | Claude: resolve inference rule, registry file behaviour, `auto`/`bypass` modes, kill/close | Extend `lab/claude` | |
| **E13** | Bob `DONT_TRUST` behaviour; forced prompt via `.bob/settings.json`; `Notification` for forced prompts | Extend `lab/bob` | Avoid clobbering the lab hook config |
| **E12** | Shim latency with TOML mapping | `time` × 200 | |
| **E14** | `critical` vs DND | One labelled test notification | |
| **E-C\*** | Codex unknowns | Conformance live run | After access |

## 9. Risks (updated)

| Risk | Mitigation |
|---|---|
| Exact-tab jump not available on stock Fedora Ptyxis | Ladder §5; `PTYXIS_TAB` optional; L0/L3 already remove most pain |
| Hook protocol drift (Bob docs lag the binary; Codex marks some fields "fail closed today") | Record agent version; replay tests in CI; "tested versions" in each mapping |
| No `resolved` event for Claude/Codex ⇒ stale "waiting" | Inference rules + reconcilers + **max-age → "state unknown"** |
| Hooks silently skipped (untrusted folder, Codex hash trust) | `unmonitored` state and `doctor` |
| Auto-approve misuse | Off by default, scoped, time-boxed, guarded, visible, audited, fail-safe; question tools never auto-answered |
| Privacy: payloads contain commands, file bodies, user answers (`tool_response`) | Scrub in the shim; ≤120–200-char summaries; secret-canary test; in-memory only |
| Third-party code risk | Reference only; no dependency on talpy-den/others; stdlib-only runtime |
| Go 1.21.13 installed is EOL | Python stdlib for shim and hub; use a current Go only if ever needed |
| Lab artefacts contain recorded payloads | They hold only harmless lab prompts; scrub before reuse or sharing (research 02 notes one local peer token was echoed into a tool output, not into files) |

## 10. Decisions needed from you

1. **Ptyxis tab ID**: pursue a local **backport of `PTYXIS_TAB`** (½–1 day, exact tab jump, replaces the system terminal until Fedora ships it), or accept L0/L3 now and wait? And are you willing to run **E2′** (5 minutes) first?
2. **Phase 2**: tray + resident notifications first; extension only if focus-aware suppression proves necessary. OK?
3. **Auto-approve defaults** (unchanged questions): guarded default? default duration (30 min / until `Stop` / until off)? scopes (session + global, plus per-project)? guardrail list? how to flip (tray, shortcut, notification button)?
4. **Sounds** on/off and per class.
5. **Tabs vs windows**: do your Bob/Claude sessions live as tabs in one Ptyxis window or separate windows?
6. **Scope of agents for v1**: Bob + Claude now, Codex adapter validated later. OK?
7. **Name**: "Agent Attention Hub" (generic) instead of "Bob Notify Hub"? Folder rename deferred until you decide.
8. **Follow-up labs** (E9, E10, E13): approve more model usage in the scratch workspaces? (The first round used 6 Bob sessions and about 14 short Claude turns on a small model.)

## 11. Plan

| Phase | Deliverable | Size |
|---|---|---|
| 0 | Close open items: E2′, E4, E3, E12, E14, E9/E10/E13; record Bob + Claude fixtures | 1–2 days |
| 1 | Shim (`--agent bob|claude`), mapping files, hub, resident notifications, tray with label, sounds, `agentctl`, auto-approve (guarded, time-boxed, audited), `doctor`, replay tests | 3–4 days |
| 1b | `PTYXIS_TAB` backport (if chosen) → exact-tab jump | ½–1 day |
| 2 | Shell extension: focus-aware suppression, richer popup (if needed) | 2–3 days |
| 3 | **Codex**: TOML mapping + conformance run; fix only the mapping if the claim holds | when access arrives |
| 4 | Containers/SSH, IDE sessions, phone push | as needed |

Suggested layout:

```
agent-attention-hub/
  DESIGN-v3.md          ← this file (DESIGN.md = v2, history)
  research/             ← evidence (01–07)
  lab/                  ← experiment harnesses and recorded payloads (scrub before sharing)
  hook/                 ← hub-hook shim + adapters/ + agents.d/*.toml
  hub/                  ← daemon: registry, policy, alerts, sinks, terminal drivers
  ctl/                  ← agentctl
  extension/            ← optional GNOME Shell extension
  conformance/          ← fixtures, scenarios, recorder, live smoke
  systemd/              ← user units
```

## 12. Addendum: sandbox-readiness and resource leases (from LINCE analysis, research/07)

Decision: do **not** adopt LINCE (needs Zellij, no desktop notifications, no Ptyxis tab jump, stale Bob mapping, own security review says sandbox is not a hard boundary). Borrow: per-agent event map (already ours), "sandbox + auto-approve" as the safe allow-all profile.

Sandbox-readiness requirements for Phase 1 (cheap now, costly to retrofit):
1. A single launcher `agent-run <bob|claude|codex> [--sandbox <profile>]` registers the session with the hub BEFORE the agent starts, and captures the tab locator outside any sandbox.
2. Session identity = launcher-issued `AGENT_HUB_SESSION` token + connection/heartbeat liveness; PID/`/proc` locators remain only as the unsandboxed fallback.
3. Hub socket at a fixed path (`$XDG_RUNTIME_DIR/agent-hub/hub.sock`, 0600); a sandbox bind-mounts only that socket.
4. Policy may take the sandbox profile into account (a sandboxed session can be granted a broader/longer allow-all).

Phase 3 (new): resource leases — worktree per session, advisory `repo:`/`port:` leases in the hub, port offsets injected via `SessionStart`, optional `bwrap --unshare-net` + `pasta` private loopback (both installed). Lease API is reserved in the hub protocol now; implemented later.
