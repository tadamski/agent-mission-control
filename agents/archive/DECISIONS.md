# DECISIONS — closed questions. Do not reopen without new evidence.

Anything listed here has been tested and settled. If a design doc, report, or task
proposes one of these again, that document is wrong. Reopening requires a *new fact*
(a version change, a new API), not a new hypothesis.

Last updated: 2026-12-13 (D11)

---

## D1. Ptyxis cgroup scope UUID is NOT the tab UUID — CLOSED, refuted twice

`focus-tab-by-uuid` cannot be driven from the `ptyxis-spawn-<uuid>.scope` cgroup UUID.

- First refuted by source analysis in `research/04-ptyxis-tab-identity.md` line 19:
  "The two UUIDs are independent random values (P1)."
- Re-tested live on 2026-12-11 against three different Bob tabs
  (`69ea0a61…`, `8384ecbb…`). All calls returned `()` rc=0. **No tab changed.**

`focus-tab-by-uuid` silently no-ops on an unknown UUID, so rc=0 and an empty reply
are **not** evidence of success. Never treat them as such.

Consequence: there is no way to obtain a real tab UUID on Ptyxis 50.1.
`PTYXIS_TAB` does not exist before Ptyxis 52 (upstream commit `fb9b536`, unreleased).

## D2. Exact jump into a regular Ptyxis tab WORKS on 50.1 — SOLVED 2026-12-11

**This reverses the earlier "impossible" conclusion.** Verified live.

`focus-tab-by-uuid` works correctly when given the **real tab UUID**. It needs no
activation token and works from a plain unprivileged script:

```
gdbus call --session --dest org.gnome.Ptyxis --object-path /org/gnome/Ptyxis \
  --method org.gtk.Actions.Activate focus-tab-by-uuid "[<'<REAL-TAB-UUID>'>]" "{}"
```

User confirmed: the view switched to the exact target tab, from a different tab,
with no gesture and no token.

Every previous failure was caused by passing the **cgroup scope UUID** (see D1), not by
any missing token or Wayland restriction.

### How to obtain the real tab UUID

Ptyxis publishes it in its own desktop notification. Captured from
`dbus-monitor --session "interface='org.gtk.Notifications'"`:

```
method call ... member=AddNotification
   string "org.gnome.Ptyxis"
   string "5f0a0c08-0a1e-4914-abd8-420a4a37c08f"      <- notification id == tab uuid
   dict "default-action"         -> "app.focus-tab-by-uuid"
   dict "default-action-target"  -> "5f0a0c08-0a1e-4914-abd8-420a4a37c08f"
```

Ptyxis emits this when a shell command completes in a tab **while its window is
unfocused**, which requires VTE shell integration to be active in that shell
(`source /etc/profile.d/vte.sh`; not enabled by default on this system).

So the hub can harvest the real tab UUID per session by monitoring `org.gtk.Notifications`
for `AddNotification` from `org.gnome.Ptyxis` and reading `default-action-target`.

This is generic: it works for agent tabs and for ordinary build/test tabs alike.

## D3. X11 window-per-session — NO LONGER NEEDED, superseded by D2

The `xdotool` / `GDK_BACKEND=x11` / `skip_taskbar` "invisible kitchen sink" scheme was a
correct workaround for a problem that no longer exists. It remains verified working
(xdotool did raise an XWayland window over a focused Wayland window) and may stay as a
fallback for the MCH-launched windows that already use it.

**Do not build new work on it.** Regular Ptyxis tabs are now fully supported, which is
the workflow the user actually has. Window-per-session, forced XWayland, and taskbar
hiding are all unnecessary complexity under D2.

## D4. Ptyxis backport of `fb9b536` — CLOSED, cancelled

Corporate IT security will not accept a self-built RPM replacing the system terminal.
`PTYXIS_TAB` may arrive free when Fedora ships Ptyxis 52; until then it does not exist.
Design the backend so `PTYXIS_TAB` is used automatically *if present*, and never required.

## D5. kitty — CLOSED, rejected

Caused Wayland regressions on this desktop. Not to be proposed again regardless of its
remote-control API being technically superior.

## D6. VTE attention dot / TTY escape injection — CLOSED, rejected

Rejected by the user. Also risks triggering Ptyxis's own "command completed" notification
and corrupting a TUI mid-redraw. Covered by invariant INV-4.

## D7. Window focus cannot be observed programmatically on GNOME 51 Wayland — CLOSED

`org.gnome.Shell.Introspect.GetWindows` → AccessDenied. `org.gnome.Shell.Eval` → disabled.
`xprop _NET_ACTIVE_WINDOW` sees XWayland windows only.

Therefore **any jump claim for a Wayland window requires human confirmation.** Automated
tests that assert `getactivewindow` prove nothing about Wayland windows, only X11 ones.
Do not report a jump as verified on the basis of a log line or an rc=0.

## D8. TTY calibration exception — ACCEPTED by the user 2026-12-11

`hub/calibrate.py` may write forged VTE termprops (`vte.shell.preexec`, then `vte.shell.precmd`
>=250 ms later) to a session's tty **from the daemon**, only to learn the real Ptyxis tab uuid
(see D2). This is a deliberate, narrow exception to D6; the jump path itself still writes nothing
to any tty (INV-4).

Evidence: `top` survived 8 forged cycles intact; a live Bob session was identified and jumped to;
the user confirmed both.

- Kill switch: `config.TTY_CALIBRATION = False`.
- Failure mode is benign: no uuid is learned and Jump stays disabled with its reason.
- It only yields a uuid while the Ptyxis window is unfocused; it retries every 30 s for about an hour
  while the session is not WORKING.

## D9. Product identity — DECIDED 2026-12-13

- **Display name:** Agent Mission Control
- **CLI binary:** `amc`
- **Repository:** `agent-mission-control`
- **Application ID:** `io.github.tadamski.AgentMissionControl`

### Rejected name families and evidence (do not re-propose):

| Rejected | Why |
|---|---|
| `AgentDeck` | ~9 existing products, incl. two direct competitors: asheshgoplani/agent-deck ("terminal session manager for AI coding agents") and puritysb/AgentDeck ("which sessions are working or waiting, with approvals") |
| `AgentBoard` | hkust-nlp/AgentBoard is a NeurIPS 2024 Oral paper; agentboard.cc auto-detects Claude Code / Codex / Gemini CLI sessions |
| `ShellBoard` | phona/shellboard — "vendor-neutral web cockpit for persistent coding-agent shells"; calmbit-sro/shellboard — a terminal emulator |
| Any `Agent<Noun>` or `<Qualifier>Board` | Saturated namespace. Three for three. Don't search further in these families. |
| `Helm` | CNCF Helm — **already at `/usr/bin/helm` on this machine** |
| `Nexus`, `Synapse`, `Sentry`, `Argus`, `Prism`, `Aura` | Sonatype Nexus (in user's Maven ecosystem); Matrix Synapse; Sentry.io; Argus network monitor & GNOME "Argos" extension; PrismJS; Arch `aura` helper |
| Anything cockpit-themed | **Cockpit is a Red Hat product**, shipped in Fedora. Keep out of name, tagline, and README. |
| `Blip`, `Hangar` | Each covers only half the product — monitoring or workspace, not both |

## D10. `gsd-media-keys` cannot supply an XDG activation token — CLOSED

`gnome-settings-daemon-51.1`: `strings` on `/usr/libexec/gsd-media-keys` returns no match for `activation`, `startup-id`, or `DESKTOP_STARTUP`, and `nm -D` shows it spawns through a base `GAppLaunchContext`, whose `get_startup_notify_id()` returns NULL by construction. `XDG_ACTIVATION_TOKEN` is always empty on that path. The only working route is a compositor-side keybinding — already implemented via `Main.wm.addKeybinding`.

## D11. `skip_taskbar` has no setter on Wayland — CLOSED

`nm -D /usr/lib64/libmutter-51.so.0` exports `meta_window_is_skip_taskbar` only; `Meta-51.typelib` contains `skip-taskbar` but no `set_skip_taskbar`. The property is read-only. The shipped `Object.defineProperty` + `notify()` approach works because window-list reads the property from JavaScript on the same cached GJS wrapper — but it is a cross-extension hack and must be re-verified after any GNOME Shell update.

---

## Standing rule on acceptance

A feature is "done" only when the user observes it working **on the sessions they
actually run**, not on probe sessions created by the test harness. Lab tests and smoke
suites are regression guards, never acceptance evidence.
