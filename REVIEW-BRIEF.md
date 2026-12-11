# Review brief — Agent Attention Hub vs adopting LINCE

> Paste everything below the line to the reviewer. It is self-contained: **do not browse, clone or read files** unless a claim is tagged [U] (unverified) and you judge it decision-critical. Tags: [V] verified by running locally, [S] read in source, [D] docs only, [I] inference, [U] unverified.

---

## 0. Your task (read first)

You are a senior reviewer. Decide **build our own small hub vs adopt (or contribute to) LINCE** and find flaws in the design below.
**Output rules (token budget):** ≤ 700 words. No preamble, no restating the input, no praise. Use this exact structure:
1. **Verdict** — BUILD / ADOPT LINCE / HYBRID, confidence %, 3 decisive reasons.
2. **Top 5 flaws or risks in our design**, ranked, each ≤ 2 lines + a concrete fix.
3. **What to cut or defer** (YAGNI) — bullet list.
4. **Answers to Q1–Q6** (§6), one line each.
5. **Ask-the-user list** — only questions whose answer would change the verdict.
Do not repeat facts back; cite by section number (e.g. "§3 row 4"). If you need a fact not given here, say "needs X" instead of guessing.

**Bias warning (important):** the author may be biased toward building ("not invented here"). Adopting LINCE, or contributing the missing pieces to it, is a legitimate option. Choose it **if and only if** it is demonstrably cheaper or better for the user's stated needs. Judge on cost, risk and fit, not on pride. Equally, do not recommend LINCE merely to avoid work if it forces a workflow the user rejected, unless you argue the benefit outweighs that cost.

## 1. User context
- One developer, Fedora, GNOME 51 Wayland, **Ptyxis 50.1** terminal, many parallel agent CLI sessions each in its own tab: **IBM Bob Shell 2.1.0**, **Claude Code 2.1.336**, **OpenAI Codex soon** (not installed).
- Pain: no notification when an agent waits for permission/answer; existing ones are a bell or a barely visible blue line (visual bell of the *active* tab only). Dislikes tmux/xterm splitting/multiplexers (stated preference, after trying them; may be negotiable if the benefit is large).
- Wants: (1) strong notification whenever an agent waits for the human (permission > question > form > turn done > idle); (2) overview of all sessions; (3) jump to exact tab; (4) switchable "allow all" auto-approve: off by default, live on running sessions, scoped, time-boxed, guarded, visible; (5) generic: Bob + Claude now, Codex provable later by config+fixtures, not code.
- Possible later: run several repos in parallel without port/repo conflicts (locks), optional sandboxing.
- Constraints: IBM security rules — Unix sockets 0600 only, no 0.0.0.0, no secrets/payloads in logs, no EOL tooling, maintained packages only, never overwrite user agent settings (merge only). Installed Go 1.21 is EOL ⇒ Python stdlib.

## 2. Verified facts that shape the design
| # | Fact | Tag |
|---|---|---|
| 1 | Bob, Claude and Codex hooks share a wire format: JSON on stdin; reply `{"hookSpecificOutput":{"hookEventName":"PermissionRequest","decision":{"behavior":"allow"}}}` skips the prompt (Bob: `PermissionResolved` follows ~25 ms) | V Bob/Claude, S Codex |
| 2 | Bob has `PermissionRequest`, `PermissionResolved`, `Stop`, `Notification` (permission_prompt at 6 s, idle_prompt at 60 s). Its mapping in LINCE lacks the first two. Bob `ask_followup_question` = `PreToolUse` only (no Permission/Notification). Bob `Ctrl+Y` auto-approve fires **no** events | V |
| 3 | Bob forced prompts (e.g. write outside workspace) still appear after a hook `allow`, with no Resolved event ⇒ hub rule "no resolved ≤100 ms ⇒ real wait" | V |
| 4 | Claude: immediate `PermissionRequest`/`Elicitation`; `AskUserQuestion` also fires `PermissionRequest` (shim must filter, never auto-answer); **no resolved event** (infer; undocumented `~/.claude/sessions/<pid>.json`); sets OSC 0 title glyphs | V |
| 5 | Codex: same format, 14 events, hash-pinned hooks (each change re-triggers trust review), no idle event | S only |
| 6 | Ptyxis 50.1 **cannot** be told "focus tab X": the cgroup scope UUID ≠ tab UUID. Upstream commit `fb9b536` exports `PTYXIS_TAB` but is only on main (52.alpha). Options: local backport (½–1 d), wait for Fedora, untested forged-`precmd` trick (E2′), window-per-session | S |
| 7 | GNOME: `critical` urgency doesn't keep a banner; persistence = resident notification + `AppIndicator3` tray with text label (works, extension already enabled). Focus-awareness impossible outside a Shell extension on Wayland (extension needs logout to load) | V |
| 8 | Untrusted Bob folder ⇒ hooks silently dropped (⇒ "unmonitored" state needed). Closed terminals send no `SessionEnd` ⇒ liveness polling needed | V |
| 9 | Ptyxis only notifies on VTE shell-integration "command completed"; OSC 9/777/BEL do nothing | S |

## 3. Our design (Agent Attention Hub, ~3–4 days for Phase 1, no code yet)
- **Shim** `hub-hook --agent KIND` (stdlib Python, ≤30 ms, fail-open) registered in each agent's hook config; reads native JSON; maps via per-agent `agents.d/KIND.toml` (event map, field paths, reply template, locator rule, capabilities) to a **normalized event** (≤2 KB datagram to a 0600 Unix socket; no native payload copied); optional ≤150-line adapter class if wire format differs.
- **Hub** (systemd --user, socket-activated): session registry + wait queue; states `wait:permission|answer|form|next_prompt`, `idle`, `working`, `lost/ended`, `unmonitored`; alert escalation; liveness via `/proc`; optional read-only reconcilers (Claude registry file, Bob `bob.db`, unverified).
- **Sinks**: resident `Gio.Notification` with Go action (forward activation token), `AppIndicator3` tray label + wait-queue menu + auto-approve toggle, canberra sounds; optional thin Shell extension (Phase 2) for focus-aware suppression; `agentctl auto on|off [--session|--project|--global] [--for 30m]`; `doctor`.
- **Auto-approve**: hub-owned mode file in tmpfs, read by the shim per request (live); expired/unreadable ⇒ no reply ⇒ normal prompt; guardrails; never answers question tools; audit in memory (≤120-char summaries).
- **Jump ladder**: L0 alert names exact session; L3 recognisable landing (title markers); L1 window raise; L2 exact tab via `PTYXIS_TAB` when available.
- **Extensibility proof**: replay recorded payloads → golden normalized events; recorder; live smoke producing a capability report; scenarios S1–S14 (incl. forced-prompt-after-allow, secret canary, hub-down fail-open, p95 <30 ms); acceptance levels observe → attention → decide. Pass = new agent works with TOML + fixtures, zero hub code.
- **Sandbox-readiness (cheap now)**: launcher `agent-run <agent> [--sandbox profile]` registers the session before start and captures tab locator outside the sandbox; identity = launcher token + heartbeat (PID polling breaks in a PID namespace); hub socket at fixed path, only it bind-mounted; policy may consider sandbox profile.
- **Phase 3 resource leases**: worktree per session, advisory `repo:`/`port:` leases, port offsets via `SessionStart`, optional `bwrap --unshare-net` + `pasta` private loopback (both installed).
- Prior art surveyed earlier: nothing supports Bob; others need tmux/own pty; talpy-den (MIT GNOME extension) is Claude-only, GNOME 49/50.

## 4. LINCE (read from source, **not run**; Zellij not installed here)
- Zellij WASM-plugin dashboard; agents (Claude, Codex, **Bob**, Gemini, OpenCode, Aider, custom; ≤8–9) run as panes **inside one Zellij session**. MIT; young (first commit 2026-06-10, v0.0.5, pre-1.0, one author ≈75% of commits); installer `curl | bash` fetches a prebuilt WASM + Zellij. Active (last commit 2026-11-29).
- Status via native hooks → `zellij pipe`/status file; per-agent TOML `event_map` (similar to ours); states Running/INPUT/PERMISSION/Stopped/unknown; pane-exit reconciliation; Codex PTY observer.
- **Bob mapping stale**: only PreToolUse/PostToolUse/SessionStart/UserPromptSubmit/Stop; docs say Bob has no Notification ⇒ PERMISSION never shown; lacks PermissionRequest/PermissionResolved (a small TOML fix in principle, [I]).
- **No desktop notifications**; attention bar only inside Zellij; sandbox hides D-Bus/Wayland. **No Ptyxis tab jump** (Alt+1–9 pane switch inside Zellij). **Auto-approve** = launch-time `bob chat --auto-approve --trust` inside the sandbox, not a live/timed switch.
- **Sandbox** (bubblewrap; Seatbelt on macOS): read-only root, tmpfs home, writable project dir, PID ns, cleared env, git-push blocking, hides D-Bus/Wayland. Network **open** in `normal`/`permissive` (shared host ports; no port/repo-lock features found, no worktrees). `paranoid` = `--unshare-net` but unsupported for Bob (needs IBM endpoints).
- **Security**: own `security-review-2026-09-05.md` says it's **not a reliable boundary against adversarial agents** (escape via the Zellij socket, not stopped by `paranoid`); marked historical, later mount-masking work exists; closure **unverified [U]**.
- Unverified [U]: that LINCE runs here (Fedora 45, Wayland, Ptyxis hosting Zellij); behaviour with Bob 2.1.0.

## 5. Adoption options to evaluate honestly
| Option | What it means | Known costs | Known benefits |
|---|---|---|---|
| A. Build (our design) | New hub, 3–4 d Phase 1 + maintenance | Our time; we own bugs; every agent upgrade | Fits exactly: plain Ptyxis tabs, desktop notifications, live auto-approve, tab jump (partial), Codex by config |
| B. Adopt LINCE as-is | User moves all sessions into Zellij panes inside one Ptyxis tab | Rejects stated workflow; still no desktop notification; stale Bob mapping; no live allow-all; sandbox not a hard boundary; pre-1.0 | Dashboard, sandbox, community, multi-agent out of the box, little to build |
| C. Adopt + contribute | Use LINCE; send upstream (i) Bob event map fix, (ii) a desktop-notification/D-Bus bridge (sandbox hides D-Bus ⇒ needs host-side pipe consumer), (iii) live auto-approve | Still Zellij; depends on maintainer acceptance; work ≈ same order as A for (ii)+(iii) [I] | Shares maintenance; gets sandbox + registry |
| D. Hybrid | Our hub for notifications/jump/auto-approve; optionally launch agents under LINCE's `agent-sandbox` (bwrap wrapper) or ours later | Integration of two systems | Keeps tabs; sandbox reuse without Zellij [I: verify `agent-sandbox` is usable standalone, [U]] |

## 6. Questions
- **Q1.** Does anything in §2–§5 make option B/C cheaper than A *for the stated needs*, accounting for the user dropping tab workflow? Quantify (days, risk).
- **Q2.** Is the hub+shim+normalized-event architecture over-engineered for 2–3 agents? What is the minimum that still proves "Codex by config"?
- **Q3.** Is hook-based detection with inferred resolution (Claude/Codex) reliable enough, or is a PTY/OSC observer needed? Any failure mode we missed (race, hook latency blocking TUI, silent hook drop)?
- **Q4.** Is auto-approve via hook `allow` (live mode file) safe enough? Missing guardrails? Is sandbox+auto-approve a better default than guarded unsandboxed allow-all?
- **Q5.** Exact-tab jump: backport `PTYXIS_TAB` vs window-per-session vs forged-precmd trick vs accept L0/L3 — which would you pick and why?
- **Q6.** Ports/repo locks: is a lease service in the hub the right home, or should it be separate (worktrees + netns launcher)? Any cheaper approach?
