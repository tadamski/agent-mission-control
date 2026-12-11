# 01 — Bob Shell hooks lab (E5, E6, E7, E8 + Q5–Q8)

Date: 2026-12-04 · Bob Shell **2.1.0** (commit `8afc0007b`, `~/.npm-global/bin/bob` → `@ibm/bob/dist/bob.js`) · Fedora, Ptyxis 50.1, Python 3.15.2, Node 22.
Scratch: `lab/bob/` (hook, harness, runs, `events.jsonl` = 82 raw hook records, `timing.jsonl`). DESIGN.md and all global config untouched
(`~/.bob/trustedFolders.json` and `~/.bob/settings/settings.json` md5 checked before/after: unchanged).

Labels: **VERIFIED-LOCAL** (observed in `events.jsonl` / `runs/*`), **DOCS** (IBM docs library `bob`, chunk ids), **SOURCE** (read from the installed `bob.js` bundle, which embeds a newer hooks guide than the IBM-docs index), **INFERENCE**.

Note on sources: the IBM docs index (`shell/configuration/lifecycle-hooks_internal.md`) is **older than 2.1.0**: it lists only 7 events and does not mention `PermissionRequest`, `PermissionResolved`, `Notification`, `SessionEnd`. The bundled guide in `bob.js` (SOURCE) documents all 11 and matches what was observed.

## 0. Method

* Project-scoped `lab/bob/ws/.bob/settings.json` registers `python3 …/lab/bob/hook.py` (plain `command` handler, default timeout) for all 11 events. `hook.py` logs one JSON line per event (timestamp, event, full stdin payload, `getppid()`, `/proc/<ppid>/fd/0`, `/proc/<ppid>/cgroup`, env var **names**, process chain) and takes its behaviour (allow/deny/sleep/exit code) from `control.json`, re-read per event.
* `harness.py` = stdlib `pty.fork` + `select` expect-style driver (keystrokes, ANSI-stripped screen matching, raw capture to `runs/*.raw`, timestamped chunks).
* 6 model sessions (s1–s6, each 1–2 short prompts) + 3 no-model sessions (startup, trust dialog, kill tests). Only harmless files were created inside `ws/` (+ one rejected write to `/tmp`).
* Not exercised: `PreCompact`, `PostCompact`, `SessionStart` with `source` ≠ `startup`, SessionEnd reasons other than `prompt_input_exit`.

## 1. Q1 / E5 — event sequences and payloads

All payloads carry `session_id` (32 hex chars, stable for the session), `cwd`, `hook_event_name`. **VERIFIED-LOCAL** (matches SOURCE guide).

### 1.1 Prompt + tool needing approval (`write_file`, no hook decision) — s1

```
+0.0  SessionStart        {"source":"startup"}
+10.0 UserPromptSubmit    {"prompt":"create a file hello.txt …"}
+11.9 PreToolUse          {"tool_name":"write_file","tool_input":{"path":"…/ws/hello.txt","content":"hello\n","line_count":1},"tool_use_id":"tooluse_…"}
+11.9 PermissionRequest   same fields as PreToolUse (26 ms after it)
+17.95 Notification       {"notification_type":"permission_prompt","message":"Bob needs your permission to use write_file","title":"Permission needed"}   ← 6.03 s after PermissionRequest
+22.2 PermissionResolved  PreToolUse fields + "decision":"approved"     (user pressed Enter)
+22.26 PostToolUse        PreToolUse fields + "tool_response":"Created file: hello.txt\n\n<result>\nhello\n\n</result>"
+23.6 Stop                {"last_assistant_message":"I created [`hello.txt`](hello.txt) …"}   (markdown text, not null)
+83.6 Notification       {"notification_type":"idle_prompt","message":"Bob is waiting for your input","title":"Waiting for input"}  ← exactly 60.0 s after Stop
+84.6 SessionEnd          {"reason":"prompt_input_exit"}     (Ctrl+C twice)
```

* PreToolUse fires for **every** tool (before the approval step); PermissionRequest follows 25–30 ms later (up to ~0.9 s in other runs when Bob did other work in between).
* Approval dialog options: *Approve Once / Approve edit tools for task / Reject / Modify with external editor* (+ *Block Outside Workspace* for outside-workspace targets).
* `PermissionRequest` payload has **no** extra field telling why a prompt is needed (no "outside workspace" flag).

### 1.2 Follow-up question (`ask_followup_question`) — s2

```
UserPromptSubmit
PreToolUse   {"tool_name":"ask_followup_question","tool_input":{"question":"Which colour would you like to focus on?","suggestion_a":"Blue","suggestion_b":"Green","suggestion_c":"Red"},"tool_use_id":"…"}
   … question shown (TUI list: Blue / Green / Red / "Or type your own answer"), unanswered for 10.6 s …
PostToolUse  same tool_input + "tool_response":"Agent asked: Which colour would you like to focus on?\n\nUser replied: Green"
Stop
SessionEnd   {"reason":"prompt_input_exit"}   (/exit)
```

* **Options ARE included**, as flat keys `suggestion_a`, `suggestion_b`, `suggestion_c` (… presumably up to N; only 3 tested). They are not an array.
* **No `PermissionRequest`/`PermissionResolved` and no `Notification`** for the question, even after 10.6 s unanswered (VERIFIED-LOCAL; DOCS/SOURCE say the same: "Follow-up questions never send a Notification").
* The answer is only visible in `PostToolUse.tool_response` (free text, `User replied: …`). The question's `PostToolUse` is the "resolved" signal; `UserPromptSubmit` is *not* sent for answers.
* Keep in mind: `tool_response` contains the user's answer → privacy-sensitive.

### 1.3 Turn end, session end

* `Stop` fires once per root task loop, ~1.3–2 s after the last `PostToolUse` (observed 1.3 s, 1.8 s, 1.7 s). Payload `last_assistant_message` (string). Stop is also sent after a turn that contained an answered follow-up question (s2), so `Stop` always means "Bob finished and waits for the next prompt".
* `SessionEnd` `{"reason":"prompt_input_exit"}` for both `/exit` and Ctrl+C ×2 (first Ctrl+C shows "Press Ctrl+C again to exit", no hook). **VERIFIED-LOCAL.**
* `SessionEnd` fires ~0.3–1 s after the key press; Bob waits for the handler before exiting (SOURCE/DOCS).
* **Terminal closed** (pty master closed → HUP): worker and supervisor both die, **no SessionEnd** (VERIFIED-LOCAL, s8). Sending SIGTERM only to the supervisor (`node bob`) did *nothing* within 4 s: worker and supervisor kept running (VERIFIED-LOCAL, odd; I killed the lab worker afterwards). So hub liveness polling of `/proc/<pid>` is required (matches design).

### 1.4 MCP elicitation form

* Could **not** be triggered in Bob Shell 2.1.0. I wrote a stdio MCP server (`mcp_form_server.py`) that sends `elicitation/create` (mode `form`) during a tool call. **VERIFIED-LOCAL:** Bob's MCP client (`mcp-use` 2.4.5) advertised only `capabilities:{"roots":{"listChanged":true}}` — no `elicitation` — and answered the server's request with JSON-RPC `-32601 Method not found`. No form, no `Notification`.
* **SOURCE:** `McpHub` is constructed with `elicitationEnabled = (host !== "cli")`; `onElicitation` is only wired when that flag (or an explicit handler) is set. The Shell TUI runs as host `cli` ⇒ elicitation is disabled. `notifyElicitation()` → `Notification{elicitation_dialog|elicitation_url_dialog}` (message `MCP server <name> needs your input`, title `Input needed`, 6 s timer `byr=6e3`) exists in code but is reachable only for non-CLI hosts (IDE/ACP/desktop).
* **Consequence:** for Bob Shell there is currently no MCP-form wait to detect; keep the `elicitation_*` handling as forward-compatible only. (Unverified: other transports, `bob acp`.)
* Side observation: an approved-by-user MCP tool call goes through the normal `PreToolUse → PermissionRequest → PermissionResolved → PostToolUse`; `tool_name` is `mcp__<server>__<tool>` (e.g. `mcp__labform__lab_form`), dialog options *Approve Once / Approve for task / Reject*.

## 2. Q2 / E7 — does `allow` skip the prompt?

Hook stdout used exactly: `{"hookSpecificOutput":{"hookEventName":"PermissionRequest","decision":{"behavior":"allow"}}}` (exit 0). s3.

| Case | Result (VERIFIED-LOCAL) |
|---|---|
| `execute_command: touch lab_a.txt` (needs approval), hook allows after sleeping 0.2 s | **No prompt ever rendered.** `PermissionResolved decision:"approved"` at **+0.225 s** after the PermissionRequest hook started (= 0.200 s sleep + ~25 ms Bob overhead + hook startup). `PostToolUse` +56 ms later. File created. |
| same, hook `deny` (`message:"lab deny"`) | No prompt. `PermissionResolved decision:"rejected"` **+25 ms** after hook start. Command not run. Model was told: cancelled with "lab deny". |
| `write_file` in `ws/.bob/lab-note.txt` (a non-`settings.json` file under `.bob/`), hook allows | **Not forced**: auto-approved, file created. (The docs' forced case is `.bob/settings.json` / `~/.bob`; I did not test it to avoid clobbering my hook config.) |
| `write_file` to `/tmp/bob-lab-outside.txt` (outside workspace), hook allows | **Forced prompt:** `PermissionRequest` fired, hook returned allow, but the dialog **still appeared** ("⚠ This operation affects files outside the workspace", 5 options incl. *Block Outside Workspace*). `PermissionResolved` arrived only when the (harness) user answered (here *Reject* → `rejected`, ~0.9 s later). No other signal distinguishes this from an unanswered normal prompt except the **absence of `PermissionResolved` shortly after the hook returned**. |
| Per-task grant ("Approve edit tools for task", s5) then a 2nd `write_file` | **No `PermissionRequest`/`PermissionResolved`** at all (only PreToolUse + PostToolUse). |

* `PermissionResolved.decision` ∈ {`approved`,`rejected`} observed (`cancelled` per SOURCE: task stopped before answered). It does **not** say *who* decided (hook vs user) — the shim must remember its own decision.
* The design's §8.4 rule "no `PermissionResolved` within ~1 s after an auto-allow ⇒ forced prompt" is supported: hook-answered resolution comes ≈ hook duration + 25 ms.
* **Unverified:** whether a forced prompt (hook said allow, dialog shown) still emits `Notification permission_prompt` at 6 s (docs: "A prompt answered by a hook never sends one" — ambiguous for forced prompts).

## 3. Q3 / E8 — Ctrl+Y and `/permissions` (s4, s5)

* **Ctrl+Y ON** (status line shows `Agent Mode (auto-approve)`): `touch lab_d.txt` ran with events `PreToolUse, PostToolUse` only — **no `PermissionRequest`, no `PermissionResolved`**. (VERIFIED-LOCAL; consistent with DOCS "never for auto-approved … tool calls".)
* Ctrl+Y OFF: `PermissionRequest → prompt → PermissionResolved` again.
* "Approve … for task" choices behave the same (§2 last row).
* `/permissions` is **not** an auto-approve toggle in 2.1.0: it opens *"Modify Trust Level"* for the folder (Trust folder / Trust parent / Don't trust) and states "This folder behaves as a trusted folder because one of the parent folders is trusted". (VERIFIED-LOCAL; the IBM docs index calls it an auto-approve toggle — outdated.) I did not select anything.
* **Design implication (T11 confirmed):** the hub cannot see per-session native auto-approval through hooks. Only inference: `PreToolUse` for a non-read tool followed by `PostToolUse` with no `PermissionRequest` in between ⇒ "auto-approved natively (Ctrl+Y / task grant / allow-list / read tools)". It must not be shown as "approval state unknown → blocked"; it is simply *working*.

## 4. Q4 / E6 — trust handling

* `ws/` is under `/home/tomek/workspace` → covered by the `TRUST_FOLDER` entry for `/home/tomek` (UI text: "This folder is trusted because a parent folder is trusted."). Project-level hooks (`ws/.bob/settings.json`) **fired for every event in all sessions**. **VERIFIED-LOCAL.**
* Folder with **no** trust entry (`/tmp/bob-lab-untrusted`, same project settings): interactive Bob shows a blocking dialog *"Do you trust this folder? 1 Trust folder / 2 Trust parent folder / 3 Don't trust"* while "Initializing…"; **no hook (not even `SessionStart`) had fired after 12 s** while the dialog was open. I did not answer (answering writes `~/.bob/trustedFolders.json`), then terminated the lab process. **VERIFIED-LOCAL.** So "folders with no entry count as trusted" (DESIGN §2) is only true headless (DOCS `shell/security/trusted-folders_internal.md_chunk_8`); **interactively the user must decide first**, and until then no hook runs.
* **DONT_TRUST not tested** (would need editing the global trust file; `HOME` override would lose credentials). **SOURCE:** `getHooks()` returns hooks only when `isFolderTrusted(cwd)`: both the workspace scope **and the global scope** are dropped for untrusted folders (`l = trusted && !disableGlobalHooks`; `getConfig()` for untrusted folders is reset to defaults). The bundled guide says "untrusted workspaces do not run hooks from either scope"; the IBM docs index (`lifecycle-hooks_internal.md_chunk_3`) says global hooks are unaffected by folder trust — **conflict; trust SOURCE until tested**. This matters: a global shim will *not* report sessions in DONT_TRUST folders.
* **No message when hooks are skipped** (DOCS: "silently skipped"; SOURCE: no log line found). Hub "doctor" must detect this itself (e.g. process with `BOB_SESSION` exists but no SessionStart arrived).
* Other switches (SOURCE): `disableGlobalHooks` in settings, per-workspace "workspace hooks enabled" toggle (Hooks tab) — both silently disable hooks.

## 5. Q5 — hook process facts (all VERIFIED-LOCAL, s0–s8)

Process tree at a hook invocation (`sh -c` is **not** in the chain; the shell `exec`s a single simple command):

```
python3 hook.py                 ← hook (stdin/stdout/stderr = unix sockets, NOT the tty)
└ parent: /usr/bin/node-22 …/bob    ← "worker"  (ppid of hook)   fd0/fd1 = /dev/pts/N
   └ parent: node …/bob               ← "supervisor" (session leader, pgrp=sid=pty fg group)
      └ parent: the user's shell
```

* `os.getppid()` == the Bob **worker** pid (comm `node-22`), a **direct child** relationship, stable for the whole session (same ppid for every event of a session; different between sessions). The supervisor is one level above (its pid = session id of the tty).
* `/proc/<ppid>/fd/0` → **`/dev/pts/N`** (the Ptyxis pty). Own `fd/0|1|2` of the hook are sockets, so the shim must go via ppid to find the tty.
* cgroup: hook's own cgroup == ppid's cgroup == inherited from the launching terminal. In my lab it is `…/app.slice/ptyxis-spawn-<uuid>.scope` of the tab running the agent that launched the lab (harness inherits it), so this proves **inheritance only**; whether the UUID equals Ptyxis' tab UUID remains E1.
* Env (76 names, identical for all events/sessions): includes `BOB_SESSION` (=set by Bob itself; Bob refuses to start nested if set), `BOB_SUPERVISED`, `PTYXIS_PROFILE`, `PTYXIS_VERSION`, `VTE_VERSION`, `TERM`, `COLORTERM`, `XDG_*`, `WAYLAND_DISPLAY`, `DISPLAY`, `DBUS_SESSION_BUS_ADDRESS`, `INVOCATION_ID`, `SYSTEMD_EXEC_PID`, `SHLVL`, `_`; custom var `LAB_MARK` set by the launcher was inherited. **No session id, tab id or tty-name variable** (no `PTYXIS_TAB`/UUID, no `BOB_SESSION_ID`). Hook `cwd` = workspace dir.
* `$PPID` is reliable **for the form `command: "python3 /abs/hook.py"`** (single simple command). INFERENCE: with `&&`, pipes or `cd x; cmd` the `sh` stays in between → ppid = `sh`. Robust approach: walk up from the hook until a process has `fd/0` → `/dev/pts/*` (first hit = worker), and use `session_id` (payload) as the registry key, `pid` as liveness handle.
* The `session_id` from the payload is **not** a pid; map it once via ppid.
* Python hook cost: bare `python3 -c 'import json,os,sys,time'` ≈ 17 ms; the heavy lab hook (chain walk + env + two file appends) ≈ 19 ms wall.

## 6. Q6 — latency, timeout, exit codes (s3, s5)

* Hook is **synchronous** for `PreToolUse`, `PermissionRequest`, `PermissionResolved`, `UserPromptSubmit`, `SessionEnd` (SOURCE; blocking confirmed for PermissionRequest). Sleeping 0.2 s in PermissionRequest delayed `PermissionResolved` by 0.225 s ⇒ Bob adds ~25 ms and waits for the full hook duration. **VERIFIED-LOCAL.**
* **Timeout** (default 10 s): hook sleeping 11 s before printing allow → Bob killed it at **10.00 s**, ignored its (never written) output, and showed the **normal prompt at 10.0 s** (fail-open to manual). The prompt was therefore delayed by 10 s. **VERIFIED-LOCAL.** → keep the shim far below 1 s; a hub hang must never be on the PermissionRequest path.
* **Non-zero exit**: hook printed a valid `allow` JSON **and exited 1** → decision ignored, normal prompt shown (the apparent 1.03 s in the log is a harness gate, not Bob). **VERIFIED-LOCAL; SOURCE** (`exit≠0,2` → "non-blocking failure: logged and ignored"; exit 2 on PermissionRequest is "logged but ignored; prompt opens").
* Stdout JSON is only parsed on exit 0 and must start with `{`.

## 7. Q7 — Notification in practice (s1, s5)

* `permission_prompt`: fired **6.03 s** after PermissionRequest when the prompt stayed unanswered. **VERIFIED-LOCAL.** Not fired when the prompt is answered earlier (s5: answered at ≤0.4 s) or when a hook auto-answered (s3, no Notification events at all).
* `idle_prompt`: fired **60.0 s** after `Stop` (exactly 60.000 s). **VERIFIED-LOCAL.** Timer is cancelled by new input (SOURCE `cancelIdlePrompt`).
* `elicitation_dialog` / `elicitation_url_dialog`: not observable in Shell (see §1.4). Follow-up questions: never.
* Notification payload: `notification_type`, `message`, `title` only (no tool details) — to know *what* is waiting, rely on the preceding PermissionRequest.

## 8. Q8 / E3 — terminal escape sequences from Bob (raw captures `runs/*.raw`, ~2.9 MB total)

* Bob **never emits OSC 0/2 (title), OSC 9, OSC 777 or a stand-alone BEL** in any of the 10 captured sessions (startup, approvals, questions, idle, exit). **VERIFIED-LOCAL.** SOURCE grep of `bob.js`: no title/OSC 9/777 emitters.
* Sequences that *are* emitted: OSC `11;?` (background-colour query, once at startup; I did not answer it), OSC 8 hyperlinks (`8;;file`, terminated with BEL), synchronized-output `?2026h/l` around every redraw (hundreds per session), cursor hide/show `?25l/h`, kitty-keyboard query `CSI ? u` once. No alt-screen switch (`?1049`), so the TUI redraws in the normal screen with relative cursor movement.
* **Implication for E3:** nothing in Bob will overwrite a title set by another writer (nobody sets one), so a title glyph written to the pty *should* persist (INFERENCE; the Ptyxis side — whether it accepts OSC 2 from a non-foreground writer and keeps it — is not testable from my harness). Writing a title/BEL does not move the cursor, so Ink's relative-redraw should be unaffected (INFERENCE, not tested). Bob itself will not ring the bell on prompts.

## 9. Summary table

| Question | Answer | Label |
|---|---|---|
| All 11 events registered OK | yes; 9 observed live; PreCompact/PostCompact not triggered | VERIFIED-LOCAL |
| Follow-up question payload | `PreToolUse/PostToolUse tool_name=ask_followup_question`, `tool_input.{question,suggestion_a,suggestion_b,suggestion_c}`, answer in `PostToolUse.tool_response` | VERIFIED-LOCAL |
| PermissionRequest `allow` skips prompt | yes (incl. MCP/exec/write); not for outside-workspace (forced prompt still shown) | VERIFIED-LOCAL |
| Resolved after hook allow | +25 ms after hook returns; `decision` approved/rejected | VERIFIED-LOCAL |
| Ctrl+Y / task grants | suppress PermissionRequest+Resolved entirely; PreToolUse/PostToolUse still fire | VERIFIED-LOCAL |
| `/permissions` | folder trust dialog, not an approval toggle | VERIFIED-LOCAL |
| Project hooks in `/home/tomek/workspace/**` | fire | VERIFIED-LOCAL |
| Untrusted/unresolved folder, interactive | blocking trust dialog, no hooks until answered | VERIFIED-LOCAL |
| DONT_TRUST | not tested; SOURCE: both scopes dropped silently | SOURCE |
| Hook ppid | Bob worker (`node-22`), fd0 = `/dev/pts/N`, cgroup inherited | VERIFIED-LOCAL |
| Timeout | 10 s default, fail-open to normal prompt | VERIFIED-LOCAL |
| Non-zero exit | decision ignored, prompt shown | VERIFIED-LOCAL |
| Notification timing | permission_prompt +6.0 s, idle_prompt +60.0 s after Stop | VERIFIED-LOCAL |
| MCP elicitation | not advertised by Shell (host `cli`); cannot be triggered | VERIFIED-LOCAL + SOURCE |
| Title/OSC from Bob | none | VERIFIED-LOCAL |

## 10. Design implications for bob-notify-hub

1. **DESIGN §2 "folders with no entry count as trusted"** → wrong for interactive sessions (trust dialog first). Add that a DONT_TRUST folder most likely disables the *global* hook too (SOURCE) and that skipping is silent → doctor/"unreported session" check.
2. **Follow-up question** state machine works as designed; extract `question` + `suggestion_*` from `PreToolUse`; clear on `PostToolUse` of the same `tool_use_id`. No Notification exists for it; there is also no PermissionRequest.
3. **`/permissions` ≠ approval toggle** and **Ctrl+Y / "approve for task" produce no PermissionRequest** → hub should treat "tool started, no PermissionRequest" as normal working, never as "unknown state" (resolves T11).
4. **MCP form** wait cannot occur in Bob Shell 2.1.0; drop `wait:form` from v1 or keep as dormant.
5. **Forced prompts**: after `allow`, expect `PermissionResolved` within ~100 ms (hook time + 25 ms); if absent → raise the normal critical alert (design §8.4 confirmed; use hook-finish time, not PermissionRequest arrival). `Notification permission_prompt` is a useful second trigger (unverified for forced prompts).
6. **Shim**: use `command` handlers as a single simple command (no `&&`), resolve tty via ppid → `fd/0`; keep PermissionRequest path < 50 ms and never block on the hub (10 s timeout delays the prompt by 10 s). Exit 0 always; a non-zero exit also falls open.
7. **Liveness poller is mandatory**: no SessionEnd on terminal close or kill; also, SIGTERM to the supervisor does not obviously stop the worker. Track the worker pid (ppid) *and* tty; also check the supervisor (its parent).
8. **Tab identification** still needs E1; env offers no tab/session id. Sessions can be keyed by `session_id` + worker pid; tty path `/dev/pts/N` is available for OSC writes (E3) and for matching a terminal.
9. **Title glyphs (E3)** are plausible: Bob never writes OSC 0/2 or BEL, so no overwrite fight; Ptyxis behaviour still to be tested outside Bob.
10. Payload privacy: `tool_response` (question answer, file contents), `tool_input.content` and `last_assistant_message` are in the payloads — truncate in the shim as already planned.

## 11. Still unverified

* `DONT_TRUST` behaviour (global + workspace hooks) and any skip message in that case.
* `PreCompact`/`PostCompact`, `SessionStart` sources `resume|clear|compact`, SessionEnd reasons `clear|resume|other`, `bob -p` / `bob run` hook behaviour.
* Forced `.bob/settings.json` / `~/.bob` write prompts; whether `Notification permission_prompt` fires for forced prompts; `interrupt:true` on deny.
* Elicitation via HTTP/ACP hosts; more than 3 `suggestion_*` keys; free-text answer shape.
* Ptyxis-side effects of OSC 2/777 writes (E2/E3) and the tab UUID question (E1).
* Hook behaviour with `sh` wrapper commands (ppid = sh) — inferred only.

## 12. Artefacts

`lab/bob/hook.py`, `harness.py`, `s1_normal.py … s8_kill.py`, `t0_startup.py`, `oscscan.py`, `showev.py`, `mcp_form_server.py`, `events.jsonl` (full payloads + process data), `timing.jsonl`, `runs/*.raw|chunks.jsonl|*.txt` (screens). `python3 lab/bob/showev.py 0` prints the event log compactly. Lab processes started by me were all terminated (the `lab/claude/*` processes belong to another task and were left alone); `/tmp/bob-lab-untrusted` is scratch.
