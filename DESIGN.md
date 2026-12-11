> **SUPERSEDED by [`DESIGN-v3.md`](DESIGN-v3.md)** (multi-agent, research-backed). Kept for history. Known corrections: the allow reply is the **nested** `hookSpecificOutput…decision.behavior` form (not flat); the cgroup scope UUID **cannot** be used with `focus-tab-by-uuid`; Bob `Ctrl+Y` fires no hook events; MCP forms cannot occur in Bob Shell 2.1.0; `critical` notifications do not stay on screen.


# Bob Notify Hub — design spike

Status: **DRAFT v2 for discussion** (no code written yet)
Date: 2026-12-04
Author: Bob + Tomek

Changes in v2 (after feedback):
- The core concept is now **"waiting for your feedback"** in *all* its forms, not just permission prompts (§4).
- New first-class feature: a **switchable auto-approve ("allow all") mode** controlled from the hub, live, across running sessions (§8).

## 1. Problem

Working with many Bob Shell sessions at once, each in its own tab or window of the regular Fedora terminal (Ptyxis).

1. **I can't tell when Bob is waiting for me.** This is the main pain. "Waiting" covers permission prompts, follow-up questions, MCP forms, and "I'm done, what next?". Today most of these produce no signal at all.
2. **Signals are weak.** When something does fire, it is an awful sound or a barely visible blue line.
3. **No overview.** I can't see at a glance which of N agents is working, blocked on me, or finished.
4. **No way back.** Even when I know which agent needs me, I have to hunt for its tab.
5. **Approval fatigue.** I want to tell Bob "allow all" while I'm in a trusting phase and flip it back when I'm not: a *switchable mode*, never the default, ideally for sessions already running.

Non-goal: replacing the terminal. No tmux, split panes or xterm-style multiplexing (tried and rejected).

## 2. What the environment gives us (verified on this machine)

| Fact | Evidence | Consequence |
|---|---|---|
| GNOME Shell 51.1 on **Wayland** | `XDG_SESSION_TYPE=wayland` | No `wmctrl`/`xdotool`. A normal app can't raise itself or stay always-on-top. A Shell extension or a notification activation token can. |
| Terminal is **Ptyxis 50.1** (VTE) | `PTYXIS_VERSION=50.1` | It has a D-Bus action API. |
| Ptyxis exports `org.gtk.Actions` with **`focus-tab-by-uuid`** (string param) | `gdbus ... Actions.List` | We can jump to an exact tab from outside, if we know its UUID. |
| Every Ptyxis terminal runs in its own scope `ptyxis-spawn-<uuid>.scope` | `/proc/<bob pid>/cgroup` | Strong **candidate** for the tab UUID. Must verify (E1). |
| Ptyxis NEWS mentions raising the window when activating a shell notification, and tab notifications | `/usr/share/doc/ptyxis/NEWS` | A tab-aware notification path may exist (E2). |
| Ptyxis `audible-bell=false`, `visual-bell=true` | `gsettings` | The "barely visible blue line" is probably the visual bell. |
| `appindicatorsupport` and `window-list` extensions **enabled** | `gsettings enabled-extensions` | Tray icons work. I'm already running extensions, so a custom one is acceptable. |
| `notify-send`, `gdbus`, `gjs`, `socat`, `pw-play`/`canberra-gtk-play`, freedesktop sounds | `command -v` | Everything needed for a prototype is installed. |
| Python 3.15 + PyGObject + Gtk4 + libadwaita import OK | probe | Hub and UI can be Python without extra installs. |
| Node 22; Go **1.21.13** | `--version` | Go 1.21 is EOL. Don't use it (security rule); a current Go release if a compiled shim is wanted. |
| `python3` stdlib startup ≈ 18 ms | timed | Fast enough for a hook that briefly blocks Bob's prompt. |
| `~/.bob/settings/settings.json` has **no `hooks` yet**, but has a large `approval.allowedExecutors` list | `read` | Clean slate for hooks. Merge, never overwrite. |

### What Bob gives us: lifecycle hooks

Bob Shell runs a command (or HTTPS POST) on lifecycle events and passes JSON on stdin.

| Event | Fires | Use for |
|---|---|---|
| `SessionStart` / `SessionEnd` | session begins / ends (`SessionEnd` not on kill or terminal close) | register / unregister |
| `UserPromptSubmit` | I submit a prompt | → **working** |
| `PermissionRequest` | **Bob is about to show an approval prompt**; Bob *waits* for the handler. Payload has `tool_name`, `tool_input`. The handler **may return `allow` or `deny`**. | → **waiting: permission**; also the **auto-approve hook point** |
| `PermissionResolved` | approval wait ended: `approved` / `rejected` / `cancelled`. Also fires when a hook answered. | → back to **working** |
| `PreToolUse` / `PostToolUse` matched on `^ask_followup_question$` | Bob asks me a question. **No `Notification` is ever sent for follow-up questions.** | → **waiting: question** / clear |
| `Notification` | delayed nudge, once each: `permission_prompt` and `elicitation_dialog` / `elicitation_url_dialog` after 6 s, `idle_prompt` after 60 s. Bob doesn't wait for it. | **MCP forms** (the only signal for them) and **escalation** timers |
| `Stop` | turn finished; payload has `last_assistant_message` | → **waiting: next prompt** |

Constraints from the docs:
- Hooks run in trusted folders. `~/.bob/trustedFolders.json` here trusts `/home/tomek`; folders with no entry count as trusted; only an explicit `DONT_TRUST` blocks hooks (verify per E6).
- `command` handlers default to a 10 s timeout and **fail open**.
- `http` handlers must use **`https://`** with a certificate trusted by Node, so a plain localhost endpoint is out. We use a `command` handler and a Unix socket.
- `PermissionRequest` / `PermissionResolved` **block Bob** until the handler returns, so the handler must be tiny.
- `PermissionRequest` runs only when Bob **would show a prompt**. Bob's own checks (denied commands, workspace limits, policy rules) run *before* the hook, so a hook `allow` **cannot override them**. Calls that always need a person (writes to `~/.bob` or `.bob/settings.json`, security-flagged commands, work outside the workspace) **still show the prompt after an `allow`**. A `deny` from any handler beats an `allow`.
- Bob already has its own switches: `Ctrl+Y` / `/permissions` per session (in-terminal only), and `approval.*` in `settings.json` (read at **session start**, so it doesn't affect running sessions).

**Insight:** Bob already emits the right events. The gap is on the receiving side: nothing good consumes them, and nothing can flip approval behaviour live from outside.

## 3. Requirements

Must:
- **R1** Every moment Bob is **waiting for me** produces a signal I can't miss: strongest when Bob is *blocked* (permission, question, MCP form), calmer when it is simply *done*.
- **R2** One place shows all sessions: state, project, **what it's asking**, **how long it has waited**. It's visible without hunting.
- **R3** One click or key takes me to the right terminal tab.
- **R4** Reliable: no false "all clear". A dead session must not look like a working one.
- **R5** Low latency: the hook must not noticeably delay Bob's prompt (< ~30 ms).
- **R6** Quiet when I'm already looking at that session.
- **R7** **Auto-approve mode (switchable):** off by default; on/off live from the hub for running sessions; scoped, time-boxed, **unmistakably visible**; fail-safe to "ask me" whenever anything is uncertain.
- **R8** Even in auto-approve mode, anything Bob still asks me (forced prompts, questions) must alert me as normal.

Should:
- **R9** Show *what* is being asked (tool + short command summary, question text) so I can judge urgency.
- **R10** Escalation: unanswered 6 s, then 60 s, gets progressively more insistent.
- **R11** Do Not Disturb and per-event sound/visual config.
- **R12** Zero-config for new sessions: install once, applies to all future sessions.
- **R13** Audit trail of auto-approved calls (tool + short summary + time) that I can review.

Could (later):
- Interactive approve/deny from a notification (needs the hook to block; see §8.6).
- Bob IDE / ACP sessions (no tty; `SessionEnd` not sent).
- Containers / SSH sessions.
- Phone push as an extra sink.

Security constraints (workspace rules): local-only (Unix socket 0600, never bind 0.0.0.0); no secrets or payloads in logs; truncate payloads; no EOL tooling.

## 4. Core concept: the "Waiting for you" queue

Every non-`working` state is really "the agent is waiting on me". They differ in **how stuck** it is, and that drives urgency:

| Wait kind | Agent is | Signal source | Urgency |
|---|---|---|---|
| **Permission** | **blocked** | `PermissionRequest` | 🔴 high |
| **Question** (`ask_followup_question`) | **blocked** | `PreToolUse[^ask_followup_question$]` | 🔴 high |
| **MCP form / link** (elicitation) | **blocked** | `Notification[elicitation_*]` (6 s delay; only signal) | 🔴 high |
| **Done, next prompt** | idle after a turn | `Stop` | 🟡 medium |
| **Idle > 60 s** ("forgot me?") | idle | `Notification[idle_prompt]` | 🟢 low reminder |

The widget's primary view is this queue: **sorted by urgency, then by longest wait**, each row showing project, branch, the actual question or command, and elapsed wait time, with a **Go** action. Sessions that are `working` collapse into a quiet summary ("3 working").

## 5. Options considered

### Where does the "widget" live?

| Option | Always visible? | Click → focus tab | Effort | Risk |
|---|---|---|---|---|
| **A. GNOME Shell extension** (top-bar indicator + popup) | **Yes**: the panel is always on screen | Yes; can activate windows and call Ptyxis `focus-tab-by-uuid` | Medium | Shell API churn each GNOME release (51 is very new); logout needed to first load on Wayland; bugs run inside gnome-shell |
| **B. Standalone GTK4/libadwaita app + freedesktop notifications + tray (SNI)** | Tray yes (appindicator already on). A window can't float on top on Wayland. | Yes via notification activation token → Ptyxis | Low-Medium | Window is easy to bury; tray is small and menu-only |
| **C. Terminal-native only** (OSC 777 / bell / tab title) | Per tab only | Native | Very low | No overview |
| **D. Web dashboard** | Only if kept on screen | No | Low | Fails R3 |
| **E. Phone/chat push** | Out of band | No | Low | Good extra sink later |

### Where do events go?

| Option | Verdict |
|---|---|
| Hook → `http` to localhost | **No.** HTTPS with a trusted cert is required. |
| Hook → `command` → Unix datagram socket in `$XDG_RUNTIME_DIR` | **Yes.** Fast, local, permission-protected, fail-open. |
| Hub tails Bob's logs | No. Undocumented, unstable. |

### How to implement "allow all"?

| Option | Live on running sessions? | Central / external control? | Visible? | Verdict |
|---|---|---|---|---|
| Bob native `Ctrl+Y` / `/permissions` | Yes, but **per session, typed in that terminal** | No | No | Keep; complement, don't replace |
| Edit `approval.*` in `settings.json` | **No**: read at session start | Static | No | Wrong tool for a switch |
| **`PermissionRequest` hook returns `allow`, driven by a hub-owned mode file** | **Yes** | **Yes** (tray, shortcut, CLI) | **Yes** (tray, top bar, cards) | **Chosen** |
| Keystroke injection into the terminal | n/a | n/a | n/a | Rejected: fragile and unsafe, and TIOCSTI is not a dependable mechanism on modern kernels |

## 6. Recommended architecture

Layered: each layer is useful on its own, so we get value early and can stop when it's good enough.

```mermaid
flowchart LR
  subgraph Terminals["Ptyxis tabs/windows"]
    B1["bob #1"]
    B2["bob #2"]
    B3["bob #N"]
  end
  B1 & B2 & B3 -- "hook events (stdin JSON)" --> SHIM["bob-notify-hook<br/>shim, fail-open"]
  MODE[("auto-approve.json<br/>$XDG_RUNTIME_DIR/bob-hub/<br/>atomic, with expiry")]
  SHIM -- "reads mode (no round trip)" --> MODE
  SHIM -- "allow decision (stdout) when mode on<br/>and no guardrail hit" --> B1
  SHIM -- "datagram: event + decision taken<br/>bob-hub.sock (0600)" --> HUB
  subgraph HUB["bob-hub (systemd --user, socket-activated)"]
    SM["Session registry +<br/>wait-queue state machine"]
    POL["Alert policy<br/>(escalation, DND, focus suppression)"]
    LIVE["Liveness poller (/proc/pid)"]
    AUD["Auto-approve audit<br/>(in-memory ring buffer)"]
  end
  HUB -- "writes" --> MODE
  HUB -- "freedesktop notifications<br/>(actions, urgency, resident)" --> GN["GNOME notifications"]
  HUB -- "sounds" --> SND["Audio"]
  HUB <-- "D-Bus: org.bob.Hub" --> EXT["Tray / Shell extension<br/>queue + mode toggle"]
  CLI["bobctl auto on|off ..."] --> HUB
  HUB -. "focus-tab-by-uuid<br/>+ activation token" .-> PTX["Ptyxis (org.gtk.Actions)"]
```

### 6.1 Hook shim (`bob-notify-hook`)

- One executable registered globally in `~/.bob/settings/settings.json` (absolute path) for: `SessionStart`, `SessionEnd`, `UserPromptSubmit`, `PermissionRequest`, `PermissionResolved`, `Notification`, `Stop`, and `PreToolUse` / `PostToolUse` matched on `^ask_followup_question$`.
- Reads the event JSON, **enriches** it, and sends one datagram to the hub socket. Enrichment from the shim's position as a child of `bob`:
  - `bob_pid` (parent) → `/proc/<pid>/fd/0` → **tty**;
  - `/proc/<pid>/cgroup` → **`ptyxis-spawn-<uuid>`** (candidate tab UUID);
  - `cwd`, git branch (cheap `.git/HEAD` read), timestamp.
- Strips `tool_input` to a short human summary before sending (§9).
- For `PermissionRequest` **only**: reads the mode file, evaluates scope + expiry + guardrails, and, if everything says yes, prints the `allow` decision JSON on stdout. Otherwise prints nothing, and the normal prompt appears.
- **Always exits 0 and never waits on the hub.** Hub down, socket missing, or mode file unreadable → no decision (**fail-safe to manual approval**) and no error.
- Language: Python 3 stdlib for the spike (≈18 ms start, no build). If latency matters with many sessions, rewrite as a small static binary in a *current* Go release.

### 6.2 Hub daemon (`bob-hub`)

- `systemd --user` service with **socket activation**: starts on first event and restarts on crash. The mode file lives in tmpfs (`$XDG_RUNTIME_DIR`), so it is gone after reboot (auto-approve never survives a restart by accident).
- **Session registry** keyed by `session_id`: project, branch, terminal locator (tty, scope UUID), wait kind and since-when, pending request summary, auto-approve flags.
- **Liveness poller**: every ~5 s check `/proc/<bob_pid>`; gone → `lost` (covers kill, crash, closed terminal).
- **Alert policy** engine (§10) and **auto-approve manager** (§8).
- **State in memory only**, rebuilt from the next events. Sessions started before the hub existed appear on their next hook.
- Language: Python 3 + PyGObject (Gio D-Bus/notifications, GLib main loop). No extra dependencies.

### 6.3 UI layers

**Phase 1: notifications + tray + CLI (no Shell extension)**
- One GNOME notification per blocked wait, `urgency=critical` (persistent, not auto-dismissed). Title `⛔ api-gateway needs approval`, body `execute_command: mvn -o test …`. For questions: the question text. Action **Go to terminal**.
- Click → hub receives the **activation token** and forwards it as `platform_data` into `org.gtk.Actions.Activate("focus-tab-by-uuid", [uuid])` on `org.gnome.Ptyxis`. This is the standard Wayland-legitimate way to raise a window.
- Tray icon: colour = most urgent wait across sessions (red blocked, yellow done, grey all working); **an obvious "AUTO" marker when auto-approve is on**. Menu: the queue (click to jump), the auto-approve toggle and its scope.
- `bobctl auto on|off [--session X|--project P|--global] [--for 30m]`, bindable to a GNOME keyboard shortcut.
- Distinct short sounds per class (blocked ≠ done).

**Phase 2: GNOME Shell extension (the "widget")**
- Top-bar item: count badge and colour; pulsing for blocked waits; red "AUTO" pill when auto-approve is on.
- Popup: the wait queue as cards: `🔴 api-gateway · main · permission · 02:14 · execute_command: mvn …  [Go]`, plus the mode switch and a "recently auto-approved" list.
- Knows which window has focus → focus-aware suppression (R6).
- Talks to the hub over D-Bus and contains **no business logic**, so API churn only affects a thin layer.

### 6.5 "Take me to that session": what is certain and what is not

| Level | Result | Certainty | Needs |
|---|---|---|---|
| **L0: know which session** | The alert says exactly which one (project, branch, tty, question) | **Certain** | hub only |
| **L1: raise the right Ptyxis *window*** | Correct window comes to front | **Likely**; needs one window per session or a unique window title | Shell extension (can activate a specific window on Wayland) |
| **L2: select the right *tab*** | `focus-tab-by-uuid` jumps to the exact tab | **Unknown**; only if the scope UUID turns out to equal the tab UUID, or we find another way to learn it (E1) | E1 passes |
| **L3: recognisable landing** | Raise Ptyxis and make the tab easy to spot: unique title glyph via OSC 2 (`⛔ api-gateway`), plus the tab overview's search | **Likely**; Ptyxis shows tab titles and a tab overview | E3 passes |

Ways to improve L2 if E1 fails:
- Launch sessions through a tiny wrapper (`bobt`) that opens `ptyxis --tab -T <name> -- bob`, giving each session a unique, known title, then locate it by title through the extension.
- Use **one window per session** for sessions that matter (L1 is then exact).
- Probe-based calibration: the extension fires `focus-tab-by-uuid` for candidate UUIDs and watches which one changes the active window title to a session's marker (hacky, causes visible flicker; one-time per session).

L0 plus L3 already removes the "which one is it?" problem; L1/L2 only make the last step a click instead of a glance.

### 6.4 Terminal-native extras (cheap, per tab)

Optional, from the shim: tab-title glyph (`⛔ project`, `⚡ AUTO project`) via OSC 2 to the session's tty, and possibly Ptyxis's own tab indicators (E2/E3). Independent of the hub.

## 7. Session state model

| State | Entered by | Left by | Priority |
|---|---|---|---|
| `wait:permission` | `PermissionRequest` with no allow decision, **or** an auto-allow that didn't resolve within ~1 s (forced prompt, see §8.4) | `PermissionResolved` | **1** |
| `wait:question` | `PreToolUse[ask_followup_question]` | `PostToolUse[ask_followup_question]`, `UserPromptSubmit` | **1** |
| `wait:form` | `Notification[elicitation_*]` | `UserPromptSubmit` / next tool event | **1** |
| `wait:next_prompt` | `Stop` | `UserPromptSubmit` | 2 |
| `idle` | `Notification[idle_prompt]` | `UserPromptSubmit` | 3 |
| `working` | `UserPromptSubmit`, `PermissionResolved`, `PostToolUse`, auto-allow | `Stop`, `PermissionRequest` | 4 |
| `ended` / `lost` | `SessionEnd` / pid gone | n/a (removed after a grace period) | n/a |

Rules:
- The overall indicator = highest-priority state among live sessions.
- `lost` is shown distinctly from `ended` ("Bob vanished"), so a crash is visible and not silent.

## 8. Auto-approve ("allow all") mode

### 8.1 Behaviour

- **Off by default**, after every hub start and every reboot.
- When **on**, the shim answers `PermissionRequest` itself with `{"behavior": "allow"}`. The prompt never appears; Bob proceeds. `PermissionResolved` still fires (`approved`), so the hub sees the outcome.
- Works on **already-running sessions** (the mode file is read per request), unlike editing `settings.json`.
- Bob's own `Ctrl+Y` / `/permissions` keep working independently.

### 8.2 Scope and expiry

| Dimension | Options |
|---|---|
| Scope | **global** · **per project** (cwd prefix) · **per session** |
| Duration | until switched off · **time-boxed** (`--for 30m`, default suggestion) · until the session's next `Stop` ("just this turn") |
| Control surfaces | tray menu · Shell-extension switch · `bobctl` (+ GNOME shortcut) · an action button on a notification ("Auto-approve this session") |

Precedence: most specific scope wins; any **expiry in the past ⇒ off**.

### 8.3 Guardrails (the "all" in "allow all" has a small, explicit exception list)

Bob's own hard rules still apply (§2). On top of that, the mode file carries a **guardrail list**; if a request matches, the shim returns *no decision*, so the normal prompt appears and the hub raises a normal alert. Proposed defaults, all editable:

- destructive/irreversible: `rm -rf`, `git push --force`, `git reset --hard`, `git clean -f`, `drop`/`truncate`;
- privilege or remote-execution: `sudo`, `curl|sh`, `wget|sh`, `ssh`/`scp` to non-listed hosts;
- publishing: `mvn deploy`, `npm publish`, `gh release`, `docker push`;
- paths: anything outside the session's `cwd`, `~/.ssh`, `~/.bob`, `~/.config`.

Two profiles keep it simple: **"Allow all (guarded)"** is the recommended default, and **"Allow all (no guardrails)"** is explicit, shows a stronger warning colour, and is always time-boxed.

### 8.4 Failure behaviour (fail-safe is always "ask me")

| Situation | Result |
|---|---|
| Hub down / mode file missing or corrupt / clock skew | No decision → normal prompt |
| Mode expired | No decision |
| Guardrail match | No decision → prompt + alert |
| Bob forces a prompt anyway (flagged command, `~/.bob` write, outside workspace) | Prompt shows; hub sees no `PermissionResolved` within ~1 s → `wait:permission` + **normal critical alert** (R8) |
| Hook crashes or times out | Bob fails open to the normal prompt |

### 8.5 Visibility and audit (a switch you can't see is a hazard)

- Persistent **AUTO** indicator in the tray / top bar, colour-coded by profile, with a countdown if time-boxed.
- Tab title marker `⚡` (if E3 passes).
- **Audit ring buffer** (last ~200 auto-approved calls): time, project, tool, ≤120-char summary. Shown in the UI as "Recently auto-approved". In-memory only; no full commands or file bodies persisted.
- When a time-boxed mode expires: a calm notification ("Auto-approve ended: N calls approved").

### 8.6 Not in v1: interactive approve/deny from the widget

The hook could *block* for a few seconds waiting for a click, but then the terminal prompt is delayed until it times out, which is annoying when I walk to the terminal instead. Auto-approve already covers "stop bothering me", and notifications cover "take me there". Revisit only if still wanted.

### 8.7 Security note

Auto-approving gives the model direct access to commands and files without review. Bob's own docs warn about data loss and worse. The design therefore defaults to **off**, **scoped**, **time-boxed**, **guarded**, **visible** and **fail-safe**. It is *not* a way to bypass Bob's built-in protections, since the hook cannot override those by design.

## 9. Data and privacy

- Events contain `tool_input` (full commands, **entire file bodies for `write_file`**) and `last_assistant_message`, which may include secrets.
- The shim forwards only: tool name; for `execute_command`, the first ~120 chars of the command; for file tools, just the path; for questions, the question text capped at ~200 chars; for `Stop`, ~160 chars. The rest is dropped **in the shim**.
- Guardrail matching runs **in the shim on the full command**; only the verdict and the short summary are sent.
- The hub keeps state and the audit buffer **in memory only**; logs carry event names, short session IDs and states, never payloads.
- Socket `$XDG_RUNTIME_DIR/bob-hub.sock` and the mode directory are mode 0600/0700. No network exposure. Notifications use the local session bus only.

## 10. Alert policy

Escalation for any **blocked** wait (permission, question, form):

| t | Signal |
|---|---|
| 0 s | Persistent critical notification + tray/top bar red + short, distinctive sound |
| ~6 s (Bob's own `Notification` event) | Still unanswered → second, different sound; badge pulses |
| 60 s | One reminder (not a loop) |
| resolved | Notification withdrawn (via `PermissionResolved` / `PostToolUse`), indicator recalculated |

For `wait:next_prompt` (done): calm notification, soft sound, auto-expires. When several agents finish together, **coalesce** into one "5 sessions waiting for you".

Suppression and quiet:
- **Focus-aware (R6):** if the session's window (and, if resolvable, tab) is focused → no sound or popup, just update state. Reliable only with the Shell extension. Phase 1 is best-effort: a wait that resolves within ~1 s is withdrawn silently.
- **Do Not Disturb:** follow GNOME DND where possible, plus a toggle.
- **Flap guard:** ignore waits that resolve within ~1 s (including auto-approved ones).
- Config in `~/.config/bob-notify-hub/config.toml`: sounds per class, timers, guardrails, default auto-approve duration, project-name overrides.

## 11. Risks and open technical questions

| # | Risk / unknown | Mitigation |
|---|---|---|
| T1 | **Jump-to-exact-tab is the least certain part.** `focus-tab-by-uuid` needs Ptyxis's *internal* tab UUID. Probe results: Ptyxis exposes no tab list over D-Bus (only `/org/gnome/Ptyxis/window/N` with `tab.read-only` and `interface-style`); its own notifications look driven by shell-integration termprops (`vte.shell.precmd/preexec`), not by anything a process can trigger; no tab UUID is in the environment. The `ptyxis-spawn-<uuid>` scope UUID is *generated at spawn time* (NEWS: "generated UUID suffix to systemd unit scopes"), so it is **probably a different value** from the tab UUID. | E1 decides. Fallback ladder, see §6.5. |
| T2 | Wayland focus-stealing prevention may block raising from the hub | Notification/extension activation token (E4) |
| T3 | Bob's TUI redraws may overwrite title/OSC output | E3. The hub design doesn't depend on it |
| T4 | Shell extension API breaks on GNOME upgrades | Keep it thin; Phase 1 is usable without it |
| T5 | Hooks might not fire in some workspace | E6; add a "doctor" check |
| T6 | IDE/ACP sessions have no tty and no `SessionEnd` | Out of scope for v1; show without a Go action |
| T7 | A hook `allow` might not skip the prompt exactly as documented, or `PermissionResolved` timing differs | **E7** |
| T8 | `PermissionRequest` blocks Bob while the shim runs | One file read + one non-blocking `sendto`; budget < 30 ms (E5) |
| T9 | Guardrail regexes are never complete; auto-approve remains a real risk | Time-boxing, visibility, audit, "guarded" default, Bob's built-in hard checks; prefer per-session or per-project scope over global |
| T10 | Stale mode file after a hub crash keeps allowing | Expiry timestamp in the file and tmpfs location; the shim treats an expired file as off |
| T11 | Bob's native `Ctrl+Y` may suppress `PermissionRequest` events, so the hub could not see that a session is auto-approving | E8. If so, show the session as "approval state unknown" rather than "working" |
| T12 | `ask_followup_question` payload shape (question text, options) unknown | E5 dump |

## 12. Spike experiments (before real code)

| ID | Question | Method | Pass criteria |
|---|---|---|---|
| **E1** | Is the cgroup scope UUID usable with `focus-tab-by-uuid`? (**Probably not**, see T1.) | In tab A run `cat /proc/self/cgroup` (UUID after `ptyxis-spawn-`), switch to tab B (plain shells, no Bob prompts), then `gdbus call --session --dest org.gnome.Ptyxis --object-path /org/gnome/Ptyxis --method org.gtk.Actions.Activate focus-tab-by-uuid "[<'<uuid>'>]" {}` | Tab A comes to front |
| **E2** | Does Ptyxis turn OSC 777 / OSC 9 from a tty into a tab-aware notification that raises the right tab? | Send the sequence to a background tab's pty | Notification appears; click focuses that tab |
| **E3** | Can we set the tab title or ring the bell from outside while Bob's TUI runs? | Write OSC 2 to the tty from another process | Title persists across Bob's redraws |
| **E4** | Can a notification click (activation token) raise Ptyxis on Wayland? | `notify-send --action` + `gdbus` activate with token | Window is raised, not just flashing in the dock |
| **E5** | Event coverage, payload shapes and shim latency | Dump hook stdin for every event in a real session, incl. a follow-up question and an MCP form; time the shim | All needed events seen, shim < 30 ms |
| **E6** | Does a hook fire in all my usual workspaces? | Install a logging hook in global settings | Fires everywhere |
| **E7** | Does a hook `allow` skip the prompt, and what does `PermissionResolved` look like? What happens for a "forced" prompt? | Throwaway hook returning `allow` for harmless calls, and for a flagged one | Harmless call runs with no prompt and a `PermissionResolved: approved`; flagged call still prompts |
| **E8** | What does Bob's `Ctrl+Y` do to hook events? | Toggle in a test session; watch the event dump | Know whether `PermissionRequest` still fires |

E1/E2 decide how magic jump-to-tab can be; E5 and E7 de-risk the whole "waiting" model and the auto-approve switch.

## 13. Delivery plan

| Phase | Deliverable | Value | Size |
|---|---|---|---|
| 0 | E1–E8 and the event dump | Facts instead of guesses | ½–1 day |
| 1 | Shim + hub + critical notifications + Go-to-tab + tray + sounds + **auto-approve mode (guarded, time-boxed, CLI + tray toggle, audit)** | Fixes missing/weak signals and approval fatigue | 2–3 days |
| 2 | Shell extension: top-bar badge, queue popup, mode switch, focus-aware suppression | The real "widget" | 2–3 days |
| 3 | Interactive approve/deny from notifications (only if still wanted) | Convenience | 1 day + review |
| 4 | Containers/SSH, IDE sessions, phone push | Reach | as needed |

Suggested layout (when we start):

```
bob-notify-hub/
  DESIGN.md        ← this file
  hook/            ← shim (stdin → socket; mode file → decision)
  hub/             ← daemon (state machine, policy, notifications, mode manager)
  ctl/             ← bobctl CLI
  extension/       ← GNOME Shell extension (Phase 2)
  systemd/         ← bob-hub.socket / bob-hub.service (user units)
  docs/            ← protocol, config reference
```

## 14. Decisions needed from you

1. **Widget form.** Is "tray + persistent notifications + `bobctl`" (Phase 1) enough to start, with the Shell extension next if I still lose track? Or extension first?
2. **Second monitor?** If so, a plain always-open dashboard window parked there is a cheap alternative.
3. **Auto-approve defaults:** (a) guarded profile as the default, with an explicit "no guardrails" option? (b) default duration (30 min? until the next `Stop`? until switched off?) (c) scope: is per-session + global enough, or do you want per-project?
4. **Guardrail list:** is the default in §8.3 right, or do you want something stricter or looser?
5. **How should you flip it?** Tray menu, GNOME keyboard shortcut, notification action button, all of them?
6. **Sounds.** Sound at all, or visual only? Short and distinct per class, silent for "done"?
7. **Scope of v1.** Ptyxis only, or do other terminals, the Bob IDE or containers matter on day one?
8. **Naming.** Is `project · branch` a good session label, or do you want to name sessions yourself (for example via an env var read by the shim)?
9. **Language.** Python for hub and shim (zero build, same stack as GNOME) is my default. OK?

## 15. Recommendation

Go with the layered design: **Bob hooks → Unix-socket shim → hub daemon → native notifications and tray (Phase 1) → thin Shell extension (Phase 2)**. Model everything as the **"Waiting for you" queue** ordered by how blocked Bob is and how long it has waited. Implement **auto-approve as a hub-owned mode file that the `PermissionRequest` shim reads**: off by default, scoped, time-boxed, guarded, visible, audited, and fail-safe to "ask me". Run E1–E8 first. Phase 1 needs no GNOME Shell code and no changes to Bob; it only adds a `hooks` entry to `~/.bob/settings/settings.json` (merged with the existing config).
