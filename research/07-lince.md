# 07 — LINCE analysis (lince.sh, RisorseArtificiali/lince)

Evidence: source read from a shallow clone (/tmp/lince, commit as of 2026-11-29). Nothing was run. [V] = read in source/docs, [I] = inference.

## What it is
- Zellij WASM-plugin dashboard managing up to ~8-9 agents (Claude, Codex, Bob, Gemini, OpenCode, Aider, custom) as panes in ONE Zellij session. [V]
- MIT, young (first commit 2026-06-10, tags to v0.0.5, pre-1.0), one main author (176/234 commits). Installer is `curl | bash` and also installs a Zellij binary. [V]
- Optional bubblewrap sandbox (`agent-sandbox`) wrapping each agent; Seatbelt on macOS. [V]

## Fit against our requirements
| Requirement | LINCE | Verdict |
|---|---|---|
| Keep plain Ptyxis tabs, no multiplexer | Needs Zellij panes | FAIL (user rejected multiplexers) |
| Desktop notification on permission prompt | None. Attention bar exists only inside Zellij; sandbox hides D-Bus/Wayland | FAIL |
| Bob permission detection | Bob event_map has only Pre/PostToolUse, SessionStart, UserPromptSubmit, Stop; docs say Bob has no Notification event. No `PermissionRequest`/`PermissionResolved` | FAIL (stale vs Bob 2.1.0) |
| Jump to exact terminal tab | Alt+1-9 pane switch inside Zellij; nothing for Ptyxis | FAIL |
| Overview of sessions | Yes (5 states: Running, INPUT, PERMISSION, Stopped, unknown) | OK but inside Zellij only |
| Allow-all switch | Static: runs `bob chat --auto-approve --trust` inside sandbox, chosen at launch. Not live-switchable, not time-boxed | PARTIAL |
| Repo locks / ports | None found. No worktrees, no port offsets. Network open in `normal`/`permissive` so host ports shared | FAIL |

## Useful ideas
1. Per-agent TOML `event_map` — same idea as our mapping file. Confirms the design.
2. Sandbox + auto-approve as the safe form of "allow all" (approval fatigue answer). Adopt as an OPTIONAL profile.
3. Profile levels and always-on measures: read-only root, tmpfs home, writable project dir, PID ns, cleared env, git-push blocking.

## Risks
- Its own `security-review-2026-09-05.md` states the sandbox is NOT a reliable boundary against adversarial agents (reproduced escape through the Zellij socket; not stopped by `paranoid`). Marked as historical; later commits (mount masking, #402) improved some parts; I did not verify the escape is closed. [V]
- `paranoid` (unshare-net) is unsupported for Bob because Bob needs IBM endpoints. [V]
- Bob 2.1.0 behaviour inside LINCE untested. [D]

## Verdict
Not a replacement. Wrong UI model (Zellij), no desktop notification, no tab jump, stale Bob mapping. Cost to adapt it > cost of our hub. Borrow ideas only.

## Sandboxing later: is it cheap to add to our design?
Yes, if three things are designed in now. Installed here: `bwrap`, `pasta` (zellij not installed).

1. **Socket reachability.** bwrap with tmpfs `/run` hides `$XDG_RUNTIME_DIR`. Bind-mount ONLY the hub socket (and nothing else of /run/user) into the sandbox. Shim talks to a fixed path, e.g. `$XDG_RUNTIME_DIR/agent-hub/hub.sock`.
2. **Identity without host PIDs.** PID namespace breaks `/proc/<pid>` liveness and `CLAUDE_PID`. Use a launcher-issued session handle (random token in env `AGENT_HUB_SESSION`, passed via the launcher, registered with the hub BEFORE the agent starts) plus heartbeat/connection-liveness; keep PID-based locators as the non-sandbox fallback.
3. **Locators.** Tab locator (`PTYXIS_TAB`, or window-per-session) is captured by the launcher OUTSIDE the sandbox and registered with the hub; the shim inside never has to discover it.
4. **Permission-bypass trust.** The hub's "allow all" decision should be able to read the sandbox profile ("sandboxed" session may get a longer/broader allow-all than an unsandboxed one).

A launcher wrapper (`agent-run bob|claude|codex [--sandbox profile]`) is the single place for 1-3. This is a small addition (~100-200 LOC) versus adopting a framework.

## Ports and repo locks (not LINCE; separate feature)
Candidate mechanisms, cheapest first:
- **git worktree per session** — solves repo contention (no two agents editing one checkout). The launcher creates/records it; hub shows repo+branch per session and warns when two sessions share a worktree.
- **Hub lease registry** — advisory locks `repo:<path>` and `port:<n>`; shim/launcher claims on session start, hub shows conflicts. Cheap, advisory only.
- **Port offset per session** — hub hands out an offset (e.g. WildFly `-Djboss.socket.binding.port-offset=N`), injected through the `SessionStart` hook stdout / env.
- **Private network namespace** — `bwrap --unshare-net` + `pasta` gives each session its own loopback (every session can bind :8080) while keeping outbound internet; `pasta` is installed. Strongest, but host browser access to the session's ports needs `pasta -t` port forwards (hub-allocated).
Recommendation: treat as Phase 3 "resource leases"; design lease API in the hub now, implement worktree + advisory leases first, netns after.
