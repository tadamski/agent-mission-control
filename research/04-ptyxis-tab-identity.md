# 04 — Ptyxis tab identity: can an external process learn and focus "its" tab?

Date: 2026-12-04. Installed: `ptyxis 50.1-6.fc45`, `vte291-gtk4 0.84.1-1.fc45` (VERIFIED-LOCAL, `rpm -q`).
Method: read-only. Source cloned to `/tmp` only; nothing modified, no action activated, nothing written to any tty.

Labels: **SOURCE** (file:line @ tag), **DOCS**, **VERIFIED-LOCAL**, **INFERENCE**.

## Sources used

- Canonical repo: `https://gitlab.gnome.org/GNOME/ptyxis.git` (`chergert/ptyxis.git` is the same project; `main` HEAD was identical `faac6b8` at fetch time). The man page and NEWS point to `chergert/ptyxis`.
- Exact tag **50.1** = commit `0f045a6` (`git clone --branch 50.1` → `/tmp/ptyxis-50.1`). Latest tag in the repo is 50.1 (no 51.x/52.x tags). Branch `gnome-50` (head `381b736`, 2026-11-02) exists.
- `main` (`/tmp/ptyxis-src`) is **52.alpha, unreleased**.
- VTE 0.84.1 tag cloned to `/tmp/vte-0.84.1` (matches the installed VTE).

All `file:line` below are at tag **50.1** unless marked `main`.

## Executive verdict

**The scope UUID read from `/proc/<pid>/cgroup` can NOT be passed to `focus-tab-by-uuid`.** The two UUIDs are independent random values (P1).

**A fix already exists upstream but is not released.** Commit `fb9b536` (2026-10-21, "client: export PTYXIS_TAB to the child environment", fixes issue #599) exports the tab UUID to the child as `PTYXIS_TAB`. It is only on `main` (52.alpha). It is not in tag 50.1 and not in `gnome-50`.

On 50.1 there is **no clean, supported way** for a process to learn its tab UUID. Two workable routes exist:
1. A local backport of that commit. It is a ~7-file, ~10-line change.
2. A hack that makes Ptyxis post its *own* tab-specific notification (see P3).

---

## P1 — Tab UUID vs scope UUID

| Item | Evidence |
|---|---|
| Tab UUID generated in `ptyxis_tab_init`: `self->uuid = g_uuid_string_random ();` | SOURCE `src/ptyxis-tab.c:1507` @50.1 |
| Exposed via `ptyxis_tab_get_uuid` | SOURCE `src/ptyxis-tab.c:1959-1963` |
| Scope UUID generated in the agent's run context: `g_autofree char *uuid = g_uuid_string_random ();` then `--unit=ptyxis-spawn-%s.scope` | SOURCE `agent/ptyxis-run-context.c:1138,1146` @50.1 (only occurrence of `ptyxis-spawn` in the tree) |
| The tab's UUID is **never passed to the spawn path**. `ptyxis_tab_respawn` calls `ptyxis_application_spawn_async (app, container, profile, cwd_uri, pty, argv, …)` with no tab uuid. | SOURCE `src/ptyxis-tab.c:600-607` |
| Env set for the child is only `PTYXIS_PROFILE`, `PTYXIS_VERSION`, `COLORTERM`, `TERM`, `VTE_VERSION` | SOURCE `src/ptyxis-client.c:667-673` |
| The agent receives only `cwd, argv, fds, env` over D-Bus (`ptyxis_ipc_container_call_spawn`), so it has no tab id to derive from | SOURCE `src/ptyxis-client.c:777-784` |
| Real child env on this machine: `PTYXIS_PROFILE`, `PTYXIS_VERSION=50.1`, `VTE_VERSION=8401`, `TERM`, `COLORTERM`. No tab id. | VERIFIED-LOCAL (`/proc/1218068/environ`) |

**Verdict:** two independent `g_uuid_string_random()` calls in two different processes (`ptyxis` and `ptyxis-agent`). Neither is derived from the other. A tab's `focus-tab-by-uuid` compares against `ptyxis_tab_get_uuid` only (SOURCE `src/ptyxis-window.c:2585-2611`; `ptyxis-application.c:2068-2095`), so a scope UUID is a silent no-op.

I did not run E1, as instructed. The source makes the expected result "fail".

Consequences:
- The scope UUID stays useful as a **stable per-tab grouping and liveness key**. All processes of one spawn share it (VERIFIED-LOCAL: bob and its MCP children share one scope). If the tab respawns after exit, it gets a new scope (INFERENCE: respawn goes through the same agent path).
- It is not an identity for the Ptyxis API.

### The upstream fix (main only)

- SOURCE `main` `src/ptyxis-client.c:756-758`: `if (tab_uuid != NULL) env = g_environ_setenv (env, "PTYXIS_TAB", tab_uuid, TRUE);`
- SOURCE `main` `src/ptyxis-tab.c`: `ptyxis_tab_respawn` passes `ptyxis_tab_get_uuid (self)`.
- SOURCE `main` `man/ptyxis.1.in:343-358`: documents `PTYXIS_TAB` as the argument of `focus-tab-by-uuid`, with the exact `gdbus` call.
- Commit `fb9b536`, 2026-10-21, by an external contributor. It is not an ancestor of `gnome-50` (checked with `git merge-base --is-ancestor`). `ls-remote` shows no tag later than 50.1. Fedora has 50.1-6.fc45 only (`dnf list --available`).
- NEWS `main` lists it under "Ptyxis 52.alpha (unreleased)".
- INFERENCE: it will ship in the next stable (~March 2027, GNOME cadence). A Fedora backport is possible but not promised.
- Unverified: whether Bob's hook subprocess inherits the env. `PTYXIS_PROFILE` is present in the bob process (VERIFIED-LOCAL), and hooks are children of bob, so inheritance is likely. The E5 dump should confirm.

---

## P2 — What else reaches the child / is there an id query?

- **Env:** only the five variables above on 50.1 (SOURCE, VERIFIED-LOCAL). `PTYXIS_PROFILE` is the *profile* UUID, shared by many tabs, so it is useless as a tab id. On `main`, `PTYXIS_TAB` is added.
- **Shell integration:** `/etc/profile.d/vte.sh` (VERIFIED-LOCAL) only emits OSC 7 (cwd), OSC 133 prompt marks and OSC 666 termprops `vte.shell.precmd!`, `vte.shell.preexec!` and `vte.shell.postexec=<n>`. It sends **no identity**. The data flows terminal → app only, not back to the child.
- **Termprops (VTE 0.84.1):** the registry has `vte.cwd`, `vte.cwf`, `xterm.title`, `vte.container.*`, `vte.shell.pre/postexec`, `vte.progress.hint/value`, `vte.icon.color/image`, plus free-form `vte.ext.*`. None carries a tab or window id. SOURCE `/tmp/vte-0.84.1/src/vte/vteglobals.h:53-245`.
- **Querying:** OSC 666 query (`name?`) is only answered in `VTE_DEBUG` test mode. In normal builds it returns a single dummy reply. SOURCE `vte-0.84.1/src/vteseq.cc:1825-1855` and the "Reserved for future extension" comment near line 1990. So **there is no escape-sequence query that returns a tab or window id.**
- **D-Bus:** `/org/gnome/Ptyxis` exposes `org.gtk.Actions` (`new-window, preferences, new-tab, make-default, about, edit-profile, focus-tab-by-uuid`) and `org.gtk.Application` only. VERIFIED-LOCAL via `Actions.List` and `gdbus introspect`. There is no tab list, no process→tab mapping and no way to read a tab's uuid from `Describe`. `ptyxis-agent` talks to the UI over a private peer connection (SOURCE `agent/org.gnome.Ptyxis.Agent.xml`; INFERENCE that it is not on the session bus).
- **`main`** also adds `org.freedesktop.Terminal1.LaunchCommand` (SOURCE `main` `src/org.freedesktop.Terminal1.xml`). It returns nothing and so gives no tab id.

---

## P3 — Ptyxis's own notifications

SOURCE `src/ptyxis-tab-notify.h` @50.1:

- **Only one call site** of `g_application_send_notification` (line 99); there is no other `g_notification_new`.
- **Trigger:** the terminal emits `shell-precmd` / `shell-preexec`. They come from the VTE termprops `vte.shell.precmd` / `vte.shell.preexec` (SOURCE `src/ptyxis-terminal.c:1455-1462`). On preexec it records `command_start_time` and polls the agent for the foreground command line (`:148-168`). On precmd, if elapsed ≥ 250 ms (`TIME_WATERMARK_MSEC`, `:34`, `:122`) **and** `current_cmdline != NULL`, it calls `show_notification`.
- **Show conditions:** (`:65-103`)
  - Window active **and** this tab is the active tab → nothing.
  - Window **active**, tab not active → no desktop notification, but the tab gets `needs-attention` (a dot on the tab page, cleared on selection) via `ptyxis_tab_set_needs_attention (…, TRUE)` at `:103`. Cleared in SOURCE `ptyxis-window.c:485` and `ptyxis-tab.c:660-673`.
  - Window **not active** → a GNotification titled "Command completed", body = the foreground command line, plus the needs-attention dot.
- **Click target:** `g_notification_set_default_action_and_target (n, "app.focus-tab-by-uuid", "s", uuid)` with `uuid = ptyxis_tab_get_uuid (tab)` (`:96-98`). The notification id is also that uuid (`:99`). So it is the **tab's own UUID**; it is exact.
- **Raise on click:** `focus_tab_by_uuid` does `ptyxis_window_set_active_tab` + `gtk_window_present` + `ptyxis_tab_grab_focus` (SOURCE `src/ptyxis-window.c:2603-2607`). NEWS (installed `/usr/share/doc/ptyxis/NEWS`, 47.x) says "Fix raising of window when activating shell notification." So E4 should pass for Ptyxis's own notification. For our hub's own notification with an activation token forwarded as `platform_data` to `Actions.Activate`, the raise relies on the Wayland token (unverified; E4).
- **No settings:** there is no "notify when command finishes" gsetting in the 50.1 schema (`grep notify src/org.gnome.Ptyxis.gschema.xml.in` is empty). VERIFIED-LOCAL: only `audible-bell`, `visual-bell`, `ignore-osc-title` exist among bell/notify-ish keys.

**Can a program in a tab trigger one?**

- **OSC 9 / bell / OSC 777 "notify":** NO. Ptyxis does not connect any notification signal. The only `OSC 777` handling is `enable-legacy-osc777=true` (SOURCE `src/ptyxis-terminal.ui:26`). In VTE (`vteseq.cc:2008-2062`, 0.84.1) legacy OSC 777 only maps `precmd`, `preexec`, `notify;Command completed` (→ `vte.shell.postexec`, which Ptyxis does not listen to) and `container;push|pop`. OSC 9 only does `9;4` progress (`vteseq.cc` `conemu_extension`).
- **YES, indirectly, by forging shell integration:** writing `ESC ] 666 ; vte.shell.preexec ! ESC \`, waiting ≥ 250 ms, then `ESC ] 666 ; vte.shell.precmd ! ESC \` (or the legacy `ESC ] 777 ; preexec/precmd`) to that tab's pty makes Ptyxis think a command ran and finished.
  - Syntax is verified by `/etc/profile.d/vte.sh` (VERIFIED-LOCAL).
  - Result is a native, **exact-tab** notification if the Ptyxis window is not active. If it is active, only the tab dot appears.
  - The body can't be customised (it is the polled foreground cmdline, e.g. the `node …/bob` command).
  - **This was NOT tested** (it would change what the user sees); it is derived from source (INFERENCE, high confidence). It should be tested once on a throw-away tab (E2′).

---

## P4 — Titles, bell, progress, overview

- **OSC 0/2:** supported through VTE `window-title`. `ptyxis_tab_dup_title` uses it unless `ignore_osc_title`, else falls back to `command[0]` or the initial title. SOURCE `src/ptyxis-tab.c:1630-1652`. The title gets `" — <command_line>"` appended when a non-shell foreground process runs (`:1655-1659`), so Bob's tabs show a suffix anyway.
- **`ignore-osc-title`** global gsetting (default false; user's value false, VERIFIED-LOCAL). It is also set **per tab whenever `-T/--title` is passed**: `should_ignore_osc_title` returns TRUE for any non-empty title (SOURCE `src/ptyxis-application.c:125-133`). So `-T` makes a title **static** and later OSC 2 from the hub or Bob is ignored for that tab. Static prefix means title markers in tabs launched with `-T` persist across TUI redraws (INFERENCE).
- **Window title = active tab's title** (SOURCE `src/ptyxis-window.c:2205`, `g_binding_group_bind_full (…"title"…)`). A GNOME Shell extension (Meta.Window title) can therefore only see the *active* tab's title.
- **Tab overview** (`AdwTabOverview`, `ptyxis-window.ui:381`) has human-facing search. It is not scriptable.
- **Bell:** VTE emits `bell`. Ptyxis handles it only for the **active tab**: the window's `active_tab_signals` group connects `bell` → `ptyxis_window_visual_bell` (SOURCE `src/ptyxis-window.c:2158-2161`, `:805-811`, `:2526-2547`). The visual bell is a CSS animation on `.visual-bell-area`, 3 px padding when the tab bar is shown (`src/style.css:170-177`), 0.3 s animation, 500 ms class timeout. The colour comes from the palette's visual-bell scarf (a mix of Color11 and the titlebar background; `man/ptyxis.1.in` 238-244).
  - **This is almost certainly the "barely visible blue line"** (INFERENCE).
  - **A bell from a background tab shows nothing at all.** `tab.bell` doesn't set `needs-attention`. The audible bell is off (VERIFIED-LOCAL).
- **OSC 9;4 progress:** `vte.progress.hint/value` → tab page `indicator-icon` (SOURCE `src/ptyxis-tab.c:2455-2500`, binding `ptyxis-window.c:2327`, `ptyxis-tab.ui:~58`). Error state shows a `dialog-error-symbolic` icon in the tab, active shows a pie progress icon, indeterminate shows nothing. This is visible in a **background** tab. (NEWS 47.x added 9;4 support.)
- **`needs-attention`:** set on a non-active tab by command-completed (P3), and by a process-leader kind change (ssh/sudo/container) (SOURCE `ptyxis-tab.c:2054`).
- **Writing to `/dev/pts/N` from another process:**
  - Permissions: `crw------- tomek:tty` (VERIFIED-LOCAL on `/dev/pts/1` and `/dev/pts/10`), so the same user can open it for write.
  - Data written to the slave is just terminal *output*, so VTE parses it like program output (INFERENCE, standard pty semantics).
  - Open with `O_WRONLY|O_NOCTTY` so a daemon doesn't acquire it as its controlling terminal.
  - Interleaving risk: a single small `write()` is practically atomic, but if Bob's TUI is mid-escape-sequence across two writes, our bytes can land inside it. It is low probability, non-zero (INFERENCE).
  - It does not touch Bob's stdin, so there is no keystroke-injection risk.
- **Net:** setting a tab's title from outside works only for tabs **without** `-T`, and Bob may overwrite it (T3 unchanged). Rings are useless for background tabs. OSC 9;4 and forged precmd/preexec are the only ways to produce a background-tab indicator.

---

## P5 — CLI / D-Bus for listing and creating tabs

- Options (SOURCE `src/ptyxis-application.c:1142-1165` and `ptyxis --help`, VERIFIED-LOCAL): `--tab`, `--tab-with-profile=UUID`, `--new-window`, `-T/--title`, `-x/--execute`, `-- CMD`, `-d`, `-s`, `--maximize`, `--fullscreen`, `--preferences`. No list/query option.
- The command-line handler returns only an exit status (SOURCE `ptyxis-application.c:405-690`). **It returns no UUID, prints no UUID, and there is no `-e`/`-x` option to set the env of the child.** The `-x` option just parses a command. There is no env injection.
- `--tab` goes into the **most-recently-used window**; the caller cannot choose a window (`get_current_window`, `ptyxis-application.c`).
- `-T` sets `title_prefix` and ignore-osc-title (above).
- **Important:** `-x` / `--` *without* `--tab`/`--new-window` triggers **standalone mode** (`G_APPLICATION_NON_UNIQUE`): a separate `ptyxis` process with its own PID (SOURCE `src/main.c:55-78,98` + `ptyxis-application.c:168-171`). Every such window is then a separate process, matchable by PID in a Shell extension (INFERENCE; not tested). The current user's Ptyxis is a single `--gapplication-service` process (VERIFIED-LOCAL).
- **There is no way for a wrapper to learn the tab uuid on 50.1.** On `main`, the launched process itself reads `$PTYXIS_TAB`.
- A launcher can still start `ptyxis --tab -T "bob:<id>" -x bob`, which gives a **known title marker** and makes the tab easy for a human to find. It can't give a machine-readable identity.

---

## P6 — Ranked strategies for "jump to the exact tab"

| # | Strategy | Result | Effort | Risk / notes |
|---|---|---|---|---|
| 1 | **Backport `fb9b536` (PTYXIS_TAB) into a local Ptyxis rebuild** (Fedora SRPM + patch, `rpmbuild`/mock/COPR). Shim reads `PTYXIS_TAB` from its own env (or `/proc/<bob>/environ`). The hub then calls `focus-tab-by-uuid` with it, forwarding the activation token. | **Exact tab, supported API** | M (½–1 day incl. packaging) | Replaces the system terminal; needs a local release number higher than the Fedora one and a re-sync on updates. Only tabs spawned **after** the new build carry the var; old tabs keep working only through the fallbacks. Goes away when Fedora ships the release containing it (INFERENCE, ~spring 2027). |
| 2 | **Wait for Fedora's release containing it** | Same as 1 | none | Not available today; no date. Design the shim so `PTYXIS_TAB` is **optional** and use it automatically when present. |
| 3 | **Forged `preexec`/`precmd` to the tab's tty** → Ptyxis posts its own "Command completed" notification (exact tab, raises on click) + tab dot | Exact tab, **only when the Ptyxis window is not active**, generic body | S (≤ 1 h to test, ~20 lines) | Uses internals, not a public API; verbose duplicated notification beside the hub's own; interleaving risk; depends on `vte.sh`-style termprops staying as they are. **Not tested.** Worth a single user-run test (E2′). |
| 4 | **Launcher wrapper `bobt`**: `ptyxis --new-window -T "bob:<name>" -x bob` (one window per session), then a **Shell extension** matches the window by title (active tab title = the only tab's title) and calls `Main.activateWindow`/`window.activate()`. Alternative: `-x` without `--new-window` = one process per session, matched by PID. | **Window level (L1) exact**, tab = the only tab | M–L (needs the Phase 2 extension) | User loses tabbed workflow for those sessions; ptyxis appends `— <cmdline>` to the title (match on a prefix). |
| 5 | **Title marker + human eyes** (`-T` marker, or OSC 2 without `-T`; the tab overview search; OSC 9;4 error/progress icon for a background-tab indicator) | Recognisable landing (L3), not automated | S | Bob may overwrite OSC titles; `-T` makes OSC 2 ignored; bells give nothing in background tabs. |
| 6 | Window-level raise only (`org.gtk.Actions.Activate`/GNOME activation of the Ptyxis app, or `new-window`/`about` side effects) | Ptyxis comes to the front; wrong tab possible | S | Fallback only. Don't call any Ptyxis action blindly: `new-tab`/`new-window` create new things. |
| ✗ | Probe-calibration (fire `focus-tab-by-uuid` for candidate uuids) | Impossible: UUIDs are random v4 and there is no candidate set (scope UUIDs are not candidates) | — | **Drop it from DESIGN §6.5.** |
| ✗ | Keystroke injection | Rejected (already in DESIGN §5) | | |

### Other terminals as `TerminalLocator` adapters (high level)

| Terminal | Identity a process can read | Focus API | Status |
|---|---|---|---|
| **Ptyxis** | `PTYXIS_TAB` (main only) | `org.gtk.Actions focus-tab-by-uuid` | P1 above |
| **kitty** | `KITTY_WINDOW_ID` (INFERENCE from docs; not shown on the fetched page); `kitten @ ls` returns ids, titles, pids per window (DOCS) | `kitten @ focus-window/focus-tab --match …` (DOCS), requires `allow_remote_control` and a `--listen-on` socket for use from outside (DOCS) | Real API. Whether it raises the OS window under Wayland/GNOME is **unverified**. |
| **WezTerm** | `WEZTERM_PANE` (DOCS, on the `activate-pane` page) | `wezterm cli activate-pane --pane-id` (DOCS, since 20230326) | Real API; OS-window raise on Wayland unverified. |
| **tmux** (installed here, VERIFIED-LOCAL) | `$TMUX_PANE` | `tmux select-window/select-pane` | Selects inside tmux only; still need a terminal raise; the user rejected tmux (DESIGN §1). |
| **GNOME Terminal** | `GNOME_TERMINAL_SCREEN` = D-Bus object path of the screen (DOCS: a StackOverflow snippet, weak source) | no verified focus method | Unknown; not recommended. |
| **Ghostty** | none found | no scripting API found (project discussion #4914 "Scripting API" is a feature request) | Not usable today (weak evidence). |
| **Konsole** | not checked | not checked | INFERENCE only (D-Bus session API exists), unverified; irrelevant on GNOME. |

Assessment: an adapter layer (`identify(pid, env) → locator`, `focus(locator, token)`) is **realistic and cheap** (kitty, WezTerm and Ptyxis adapters would each be small). Switching terminals purely for this is **not justified**: Ptyxis will have the needed identity upstream soon (P1), and kitty/WezTerm's Wayland raise behaviour is unverified. Keep the hub's session record's `locator` as an opaque `{kind, ids}` so adapters can be added.

---

## Changes recommended for DESIGN.md (not applied)

1. **§2 table row "scope `ptyxis-spawn-<uuid>`… strong candidate":** now refuted by source (`ptyxis-run-context.c:1138` vs `ptyxis-tab.c:1507`). Keep it as the *tab-grouping/liveness key*, not a focus id.
2. **§2 add:** `PTYXIS_TAB` exists on upstream `main` (`fb9b536`, 2026-10-21) but not in 50.1 or `gnome-50`.
3. **§6.1 enrichment:** read `PTYXIS_TAB` from the shim's env (fall back to `/proc/<bob_pid>/environ`); store `{tty, scope_uuid, ptyxis_tab (optional)}`. The "go" action uses the uuid only when present.
4. **§6.5:**
   - L2 is "certain **if** `PTYXIS_TAB` is available (backport/new release); otherwise not achievable by scope UUID".
   - Delete the "probe-based calibration" bullet (impossible).
   - The `bobt` wrapper (`ptyxis --tab -T`) gives a *title marker only*. It returns no uuid; `--tab` can't pick a window; `-x` without `--tab` yields a separate process; `-T` disables OSC titles for that tab.
   - Add the forged-precmd/preexec notification trick as an *optional experiment*.
5. **§6.4 / T3:** OSC 2 only works on tabs without `-T`; the window title only shows the active tab; **BEL in a background tab shows nothing**; OSC 9;4 gives a tab icon; `needs-attention` can only be set via forged shell-integration.
6. **T1:** change "probably a different value" to "confirmed different (source)". "No tab UUID is in the environment" → "not in 50.1".
7. **E1:** mark "resolved by source: expected fail; do not run". Replace with **E1′**: after a backport (or a newer Ptyxis), `echo $PTYXIS_TAB` in a tab, switch away, run `Actions.Activate focus-tab-by-uuid` → tab comes to front.
8. **E2:** result from source: Ptyxis does **not** convert OSC 9 / OSC 777 notify / bell to notifications; only forged precmd/preexec works. Add **E2′**: forged precmd/preexec on a throw-away background tab with the window unfocused.
9. **E3:** add the `-T` caveat and the bell and indicator facts above. Open the pty with `O_NOCTTY`.
10. **E4:** Ptyxis raises via `gtk_window_present` in `focus_tab_by_uuid`; NEWS says shell-notification raise was fixed in 47.x. Remaining unknown: our own activation token being honoured.
11. **§6.5 L1 (window raise):** an extension can read only the active tab's title via the window title; prefer `PTYXIS_TAB` over title matching.

## Remaining unknowns

- Whether hook subprocesses inherit `PTYXIS_TAB` (expected yes; check in the E5 dump).
- Whether the forged-notification trick behaves as the source suggests (untested, intentionally).
- Whether our own notification's activation token raises the window on GNOME 51 Wayland (E4).
- Whether Bob's TUI emits BEL or OSC titles itself (that would explain the blue line / title overwrites).
- Fedora's timeline for a Ptyxis release containing `PTYXIS_TAB`, and whether the Fedora maintainer would backport it.
- Wayland raise behaviour of kitty/WezTerm remote control; GNOME Terminal and Ghostty focus APIs.
