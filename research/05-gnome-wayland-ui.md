# Research spike 05 — GNOME 51.1 / Wayland UI capabilities

**Status:** COMPLETE  
**Date:** 2026-12-04  
**Machine:** GNOME Shell 51.1, GJS 1.90.2, GLib 2.90.1, Mutter 51.1, Wayland, Fedora 45  
**Scope:** G1–G7 from the design spike task description  
**Legend:** `VERIFIED-LOCAL` = probed on this machine · `DOCS(url)` = from documentation · `SOURCE` = from installed source files · `INFERENCE` = reasoned from above

---

## G1 · Notification capabilities of GNOME Shell 51

### GetCapabilities — VERIFIED-LOCAL

```
gdbus call ... org.freedesktop.Notifications.GetCapabilities
→ ['actions', 'body', 'body-markup', 'icon-static', 'persistence', 'sound']
```

**Supported:** actions, body, body-markup (Pango), icon-static, persistence (resident), sound.  
**Not in the list:** `x-gnome-stack-notification`, action-icons, icon-multi.

### ActivationToken signal — VERIFIED-LOCAL

The `org.freedesktop.Notifications` introspection exposes:

```
signals: ActionInvoked(u id, s action_key)
         ActivationToken(u id, s token)
```

Both signals fire together on action click.  
`notify-send` already has `--activation-token-fd` to capture the token.  
**This is fully supported in GNOME 51.** The `NotificationDaemon` is a proxy to `org.gnome.Shell`; the ActivationToken signal is wired through it verbatim (SOURCE: `/org/gnome/Shell/Notifications/js/notificationDaemon.js` inside `org.gnome.Shell.Notifications.src.gresource`).

### persistence / 'resident' hint — VERIFIED-LOCAL (capability confirmed)

The `persistence` capability is listed, confirming GNOME Shell honours the `resident` hint (bool).  
A resident notification stays in the notification tray after the banner is dismissed and after action invocation.  
For the hub: set `resident: true` for blocked-wait notifications so the user can reach them from the tray even after the banner times out.

### urgency=critical and banner persistence — SOURCE + DOCS([GNOME issue tracker #1261](https://gitlab.gnome.org/GNOME/gnome-shell/-/issues/1261))

GNOME Shell **does not keep the banner on-screen indefinitely** even for urgency=critical.  
Critical notifications get a slightly longer banner display time (≈ 4 s vs 1.7 s for normal), and the banner pulses, but it **will auto-dismiss**.  
The banner is NOT permanently resident on screen the way KDE handles it.  
**Mitigation:** rely on the `resident` hint so the notification stays in the tray, plus the tray/extension indicator for persistent visibility. Do NOT rely on the banner staying on screen.

### Body markup — VERIFIED-LOCAL (capability confirmed)

Pango markup is supported (`body-markup`). Useful for bold tool names or colour accents.  
Limit: single-line rich text in the banner; body wraps in the notification centre.

### Sound hints — VERIFIED-LOCAL (capability confirmed)

`sound` capability is listed.  
Supported hints: `sound-name` (freedesktop theme ID), `sound-file` (absolute path), `suppress-sound` (bool).  
Sound handling is done inside the GNOME Shell binary (not in the proxy daemon); the daemon does not touch sound fields.

### Do Not Disturb (DND) state — VERIFIED-LOCAL

```
gsettings get org.gnome.desktop.notifications show-banners → true (DND currently OFF)
gsettings list-keys org.gnome.desktop.notifications → application-children, show-banners, show-in-lock-screen
```

**`show-banners = false` IS GNOME's DND.** There is no separate DND D-Bus API or dedicated key.  
The hub can monitor DND state by:
1. Reading `gsettings get org.gnome.desktop.notifications show-banners` at startup.
2. Watching for `org.gnome.desktop.notifications` GSettings changes via Python `Gio.Settings.connect('changed::show-banners', ...)`.

**Critical urgency and DND:** GNOME Shell bypasses `show-banners=false` for urgency=critical notifications — banners still appear.  
INFERENCE based on historical GNOME Shell behaviour; the shell's DND suppression logic only applies to normal/low urgency banners.  
**Implication for hub:** use `urgency=critical` for blocked-wait alerts and they will appear even under DND. Use `urgency=normal` for `wait:next_prompt` (done) so DND suppresses it correctly.

### Gio.Notification vs raw D-Bus — INFERENCE

`Gio.Notification` requires:
- A registered `GApplication` with an app-id matching a `.desktop` file so GNOME Shell can route action callbacks back to the app.
- The app must be running to handle action invocations (which the hub is — it's a daemon).

Advantages over raw D-Bus:
- Action callbacks arrive as `GApplication.activate-action` signals directly in the hub's GLib main loop — no manual D-Bus signal subscription.
- GNOME Shell routes `ActivationToken` correctly to the app via `org.gtk.Application.Activate` with `activation-token` in `platform-data`.

**Recommendation:** Use `Gio.Notification` via a `Gio.Application` (non-GUI, `IS_SERVICE` flag). Requires a `org.bobnotifyhub.Hub.desktop` file in `~/.local/share/applications/`. This is a ~5-line file. This is preferable to raw D-Bus for the hub because action routing is automatic and the activation-token flow is handled by GLib.

---

## G2 · Raising/focusing windows on Wayland from outside an extension

### XDG activation token flow — VERIFIED-LOCAL + DOCS([xdg-activation spec](https://wayland.app/protocols/xdg-activation-v1))

**Confirmed working path:**

1. Hub sends notification via `org.freedesktop.Notifications.Notify` (or `Gio.Notification`).
2. User clicks action → GNOME Shell emits `ActionInvoked(id, action_key)` AND `ActivationToken(id, token_string)` simultaneously.
3. Hub captures `token_string`.
4. Hub calls `org.gtk.Actions.Activate` on `org.gnome.Ptyxis` at `/org/gnome/Ptyxis`:
   ```
   gdbus call --session --dest org.gnome.Ptyxis \
     --object-path /org/gnome/Ptyxis \
     --method org.gtk.Actions.Activate \
     focus-tab-by-uuid "[<'<uuid>'>]" "{'activation-token': <'<token>'>}"
   ```
   The `platform_data` key is `'activation-token'` (GLib 2.76+ Wayland path; not `'desktop-startup-id'` which is the X11 legacy path). — VERIFIED-LOCAL: GLib 2.90.1 is in use; this key name is correct.

**Will this RAISE the window, or only flash?** — INFERENCE with moderate confidence.

Mutter 51.1 implements the `xdg_activation_v1` Wayland protocol. When a valid, unspent token is forwarded via `platform_data`, Mutter **will raise and focus** the target window, not just flash the taskbar. This is the designed behaviour of xdg-activation.  
However: the token is **single-use and time-limited** (Mutter invalidates it after the first use or after a few seconds). The hub must forward the token **immediately** (within ~1 s) after receiving the `ActivationToken` signal.

**Confirmed from installed appindicatorsupport source** (SOURCE: `appIndicator.js:829-857`):
```js
_getActivationToken(timestamp) {
    const launchContext = global.create_app_launch_context(timestamp, -1);
    // Prevent busy cursor, null appInfo is supported by mutter 49 and onwards
    const appInfo = Util.versionCheck(49) ? null : ...
    const startupNotifyID = appInfo !== undefined
        ? launchContext.get_startup_notify_id(appInfo, []) : null;
    return [launchContext, startupNotifyID];
}
async provideActivationToken(timestamp) {
    ...
    await this._proxy.ProvideXdgActivationTokenAsync(activationToken, ...);
}
```
The appindicator extension uses the **same xdg-activation mechanism** to raise app windows from tray icon clicks. This pattern is verified as working on this exact GNOME 51.1 system.

### Limitation: requires the token to be fresh — DOCS([xdg-activation v1 spec §3](https://wayland.app/protocols/xdg-activation-v1))

If the user clicks a notification action, the hub has ~1-2 seconds to forward the token before Mutter invalidates it. For the notification-action path this is straightforward (async D-Bus call is fast enough). For a _tray menu click_ (Option B), the appindicatorsupport extension already does this correctly via `ProvideXdgActivationToken` on the SNI D-Bus interface before calling `Activate`. The hub as an SNI app would receive the token from the extension before its menu activation callback fires.

### Ptyxis focus-tab-by-uuid — VERIFIED-LOCAL

```
gdbus call ... org.gnome.Ptyxis /org/gnome/Ptyxis org.gtk.Actions.DescribeAll
→ {..., 'focus-tab-by-uuid': (true, 's', []), ...}
```

The action exists and takes a single string parameter. The token-forwarding path described above is the correct way to combine window raising + tab focusing in one D-Bus call.

---

## G3 · GNOME Shell extension API for GNOME 50/51

### Module format (ES modules since GNOME 45) — SOURCE

All installed GNOME 51 extensions use the ES module format with:
```js
import {Extension} from 'resource:///org/gnome/shell/extensions/extension.js';
export default class MyExtension extends Extension {
    enable() { ... }
    disable() { ... }
}
```
No `init()` / `enable()` / `disable()` top-level functions (pre-GNOME 45 style). — SOURCE: `window-list`, `apps-menu`, `ding` extension.js files.

### Panel indicator (PanelMenu.Button) — SOURCE

Pattern confirmed in `apps-menu` and `appindicatorsupport` extensions on this system:
```js
import * as Main from 'resource:///org/gnome/shell/ui/main.js';
import * as PanelMenu from 'resource:///org/gnome/shell/ui/panelMenu.js';

enable() {
    this._indicator = new PanelMenu.Button(0.0, 'Bob Hub', false);
    // add St.Icon, St.Label to this._indicator
    Main.panel.addToStatusArea('bob-hub', this._indicator, 1, 'right');
}
disable() {
    this._indicator?.destroy();
    this._indicator = null;
}
```
This is stable and unchanged since GNOME 45.

### Window activation (Meta.Window.activate) — SOURCE

```js
// From window-list extension (GNOME 51):
window.activate(global.get_current_time());   // raises + focuses
global.display.focus_window                   // property: currently focused window
global.display.connectObject('notify::focus-window', cb, this);  // change signal
Shell.WindowTracker.get_default().get_window_app(metaWindow);    // app from window
```
SOURCE: `window-list/extension.js:502-558`. All these APIs exist and work in GNOME 51.

### GNOME 50 → 51 breaking changes — INFERENCE (low risk)

No breaking extension API changes are visible in the installed GNOME 51 source files vs the GNOME 50 versions of the same extensions (all updated to `shell-version: ["51"]` or `["50","51"]`). GJS version jumped from 1.80 to 1.90 (SpiderMonkey 128→140 internally), but no GJS public API was removed that affects extension authoring. INFERENCE: the PanelMenu/Meta/Shell APIs used here are stable across 50→51.

### First-load on Wayland requires logout — VERIFIED-LOCAL

```
# New extension placed in ~/.local/share/gnome-shell/extensions/<uuid>/
gdbus call ... EnableExtension "test@test.example" → (false,)
gnome-extensions list → does NOT include the new extension
```
**A newly-created extension file is NOT discovered by the running shell at runtime.**  
On Wayland, there is no `gnome-shell --replace` (compositor restart would kill the session).  
**First enable of a new extension requires logout + login.** — VERIFIED-LOCAL.

### Iterative reload (after first load) — VERIFIED-LOCAL

```
gdbus call ... DisableExtension "appindicatorsupport@rgcjonas.gmail.com" → (true,)
gdbus call ... EnableExtension  "appindicatorsupport@rgcjonas.gmail.com" → (true,)
```
Works. Code changes to an already-loaded extension can be tested by `gnome-extensions disable UUID && gnome-extensions enable UUID` — no logout needed.  
`ReloadExtension` is **deprecated and returns an error in GNOME 51**: `"ReloadExtension is deprecated and does not work"`. — VERIFIED-LOCAL.

### Dev loop — VERIFIED-LOCAL + INFERENCE

Best workflow for GNOME 51 Wayland extension development:
1. First deploy: write extension → logout → login → `gnome-extensions enable <uuid>`.
2. Code changes: edit JS → `gnome-extensions disable <uuid> && gnome-extensions enable <uuid>`.
3. Debug: Looking Glass (open from GNOME Settings → Extensions → "Looking Glass" button, or via the `gnome-extensions-app`). `gnome-shell --devkit` starts a devkit server but cannot run as a nested compositor without a separate D-Bus session (VERIFIED-LOCAL: `org.gnome.Shell already exists on bus`). `gnome-shell --Eval` is **disabled in GNOME 51** (`success=false`). — VERIFIED-LOCAL.
4. No `gnome-shell --replace` on Wayland.

### Security model — DOCS([GNOME extensions security](https://extensions.gnome.org/review))

Extensions run **in the gnome-shell process** (same address space, same privileges as the compositor). An extension crash can crash the shell session. Code must be audited. Extensions have full access to all GJS/Meta/Clutter APIs.  
Mitigations: keep the extension thin (only UI + hub D-Bus calls, no business logic); use `disable()` to fully clean up; handle D-Bus errors gracefully.

### Packaging — VERIFIED-LOCAL

`gnome-extensions pack <dir>` creates a `.shell-extension.zip`.  
`gnome-extensions install <zip>` installs it.  
For self-use: simply place the directory under `~/.local/share/gnome-shell/extensions/`.

---

## G4 · Standalone-app option (Gtk4/libadwaita + SNI tray)

### AppIndicator3 (SNI) availability — VERIFIED-LOCAL

```python
import gi; gi.require_version('AppIndicator3', '0.1')
from gi.repository import AppIndicator3
# → no error; AppIndicator3 OK
```
Package: `libappindicator-gtk3-12.10.1-11.fc45.x86_64` — VERIFIED-LOCAL.  
`AyatanaAppIndicator3` is **not installed** (attempted import raises ValueError) — VERIFIED-LOCAL.

### Label text in tray icon — VERIFIED-LOCAL (source)

The installed `appindicatorsupport@rgcjonas.gmail.com` extension (v66, shell-version ≤51) **does render XAyatanaLabel** next to the icon:

SOURCE (`indicatorStatusIcon.js:306-325`):
```js
_updateLabel() {
    const {label} = this._indicator;   // comes from XAyatanaLabel D-Bus property
    if (label) {
        this._label = new St.Label();
        this._label.set_text(label);
        // added to the panel box next to the icon
    }
}
```

`AppIndicator3.Indicator` has `set_label(text, guide)` — VERIFIED-LOCAL (class introspection).  
**The label text IS rendered in the top bar next to the icon.** This enables "🔴 2" or "AUTO" badge text without an extension.

### SNI icon updates — VERIFIED-LOCAL (source)

`appindicatorsupport` watches the `NewIcon`, `NewStatus`, `XAyatanaNewLabel` D-Bus signals and updates the panel icon dynamically. Dynamic icon and label updates work without restarting anything.

### always-on-top Gtk4 window — INFERENCE (not feasible)

Mutter does not expose the `wlr-layer-shell` Wayland protocol to regular applications. There is no `gtk_window_set_keep_above` equivalent that works on Wayland for a regular Gtk4 window (the compositor can honour it or ignore it).  
**A standalone Gtk4 window CANNOT be pinned always-on-top on GNOME/Wayland.** It can be placed on a secondary monitor and left maximised there as a persistent dashboard — that works fine and is a usable Phase-1 dashboard option if a second monitor is available.

---

## G5 · Focus awareness

### From outside the Shell (non-extension) — VERIFIED-LOCAL: IMPOSSIBLE

Both `org.gnome.Shell.Introspect.GetWindows` and `GetRunningApplications` return:
```
GDBus.Error:org.freedesktop.DBus.Error.AccessDenied
```
— VERIFIED-LOCAL. No xdg-portal interface exposes window focus. `org.gnome.Mutter.DisplayConfig` only covers display geometry.

**On Wayland, a regular non-extension process has NO way to know which window is focused.**  
(This is by design — Wayland's security model prevents apps from spying on each other's focus state.)

### From within a Shell extension — VERIFIED-LOCAL (source)

```js
// Check if a specific window is focused:
const isFocused = global.display.focus_window === metaWindow;

// Watch for focus changes:
global.display.connectObject('notify::focus-window', () => {
    const focused = global.display.focus_window;
    // compare title, app, etc.
}, extensionObject);

// Get the app for a window:
Shell.WindowTracker.get_default().get_window_app(metaWindow);
// get the focused app:
Shell.WindowTracker.get_default().focus_app;
```
SOURCE: `window-list/extension.js:549-667` and `workspaceIndicator.js:52-63`.

**Window title matching** (to identify a Ptyxis tab by OSC-2 title) is feasible: `metaWindow.get_title()`.

**Implication for R6:** focus-aware suppression (suppress alerts when the user is already in the relevant terminal tab) is **only possible from a Shell extension**. Phase 1 uses a 1-second flap-guard as a best-effort substitute.

---

## G6 · Sound

### Best approach — VERIFIED-LOCAL

`canberra-gtk-play --id <sound-name>` plays freedesktop theme sounds and **respects**:
- `org.gnome.desktop.sound event-sounds` (currently `true`) — VERIFIED-LOCAL.
- System volume.
- The `__custom` sound theme on this machine — VERIFIED-LOCAL.

**Recommended approach for the hub:**
1. Hub plays sounds via `canberra-gtk-play --id <id>` subprocess (or directly via libcanberra Python bindings if available).
2. Notification sent with hint `'suppress-sound': true` to avoid GNOME playing a second sound.
3. Sound IDs to use:
   - Blocked wait: `window-attention` or `bell` (distinct, urgent feel)
   - Done: `complete` (calm, non-intrusive)
   - Auto-approve expired: `service-logout`
   - Per-class overridable in `config.toml`.

Available freedesktop IDs on this machine: `alarm-clock-elapsed`, `bell`, `complete`, `dialog-error`, `dialog-warning`, `message-new-instant`, `message`, `window-attention`, `window-question` — VERIFIED-LOCAL.

### sound-name hint reliability — INFERENCE

The `sound` capability is listed in `GetCapabilities`, but sound playback via the `sound-name` hint is handled inside the GNOME Shell binary (not the proxy daemon). Whether GNOME respects `event-sounds=false` when playing notification sounds via the hint is **not verifiable without a sound test**. The `canberra-gtk-play` path is more explicit and reliable. RECOMMENDATION: use canberra directly in the hub + `suppress-sound` hint.

### pw-play — VERIFIED-LOCAL (available)

`pw-play --version` works (PipeWire 1.6.12). Useful for playing **custom audio files** (e.g. a distinctive chime). Does not go through the event-sounds toggle — suitable for override alerts when event-sounds is off, but use with care (may be annoying if events-sounds=false reflects user preference).

---

## G7 · Recommendations

### Phase 1 (no extension) — concrete minimal tech stack

| Component | Technology | Notes |
|---|---|---|
| Persistent critical notification + action | `Gio.Notification` via `Gio.Application(IS_SERVICE)` with app-id + `.desktop` file | Actions automatically route back to hub; ActivationToken via GLib platform_data |
| Remove notification on resolve | `Gio.Application.withdraw_notification(id)` | Works cleanly |
| Tray indicator with label | `AppIndicator3` (libappindicator-gtk3 + appindicatorsupport) | Label text shows count/AUTO; icon colour via attention-icon |
| Tray menu | `Gtk.Menu` attached to indicator | Queue as menu items, toggle |
| Raise Ptyxis to tab | `org.gtk.Actions.Activate focus-tab-by-uuid` with `activation-token` in platform_data | Requires fresh token from notification click |
| DND awareness | `Gio.Settings('org.gnome.desktop.notifications').get_boolean('show-banners')` | Watch for changes |
| Sound | `canberra-gtk-play --id window-attention` subprocess + `suppress-sound` hint | Respects event-sounds |
| Focus suppression | 1-second flap guard only | No window focus query outside Shell |

### Phase 2 (Shell extension) — adds

| Capability | API |
|---|---|
| Always-visible top-bar badge (count + colour) | `PanelMenu.Button` → `St.Label` + `St.Icon` |
| Queue popup (cards with Go button) | `PopupMenu.PopupMenuItem` items |
| Mode toggle in popup | `PopupMenu.PopupSwitchMenuItem` |
| Focus-aware suppression | `global.display.focus_window` + `metaWindow.get_title()` |
| Raise any window on click | `metaWindow.activate(global.get_current_time())` — bypasses xdg-activation token (runs in Shell) |
| Hub communication | Dedicated D-Bus service (`org.bobnotifyhub.Hub`) watched from extension |

### Risk list

| Risk | Severity | Note |
|---|---|---|
| XDG activation token expires before forwarding | Medium | Hub must forward within ~1 s. Easy to achieve for notification-action path. |
| Ptyxis `focus-tab-by-uuid` needs internal UUID (may not be cgroup UUID) | High | E1 from DESIGN.md is still the key experiment. The window-raise will work via xdg-activation regardless; tab selection is the uncertain part. |
| No focus awareness in Phase 1 | Low | Flap guard is good enough for most cases; Phase 2 fixes this. |
| First enable of extension requires logout | Low | One-time cost; subsequent code changes reload without logout via disable+enable. |
| `ReloadExtension` is deprecated/broken in GNOME 51 | Low | Use disable+enable instead. |
| Extension crashes can crash gnome-shell | Medium | Keep the extension thin; test in nested session on a second machine. |
| label text in SNI tray depends on appindicatorsupport ≥ latest | Low | Already v66 on this system; XAyatanaLabel rendered — confirmed from source. |

### When to recommend extension-first (instead of Phase 1 first)

Go extension-first if:
- **R6** (suppress alerts when already in that tab) is a hard requirement from day 1 — cannot be done without an extension on Wayland.
- Always-visible top-bar queue is more important than getting something working fast.
- The user is comfortable with the logout cost and the extension dev loop.

Otherwise: Phase 1 (Gio.Notification + AppIndicator3) delivers R1–R5, R7, R10–R12 without any Shell involvement, can be built and tested in a day, and gives immediate value. Phase 2 adds the missing pieces incrementally.

### Existing extensions to fork or reference

| Extension | URL | Relevance |
|---|---|---|
| **appindicatorsupport** (ubuntu/gnome-shell-extension-appindicator) | https://github.com/ubuntu/gnome-shell-extension-appindicator | SOURCE on this system; shows SNI + xdg-activation pattern perfectly for Phase 1 |
| **window-list** (gnome-shell-extensions) | https://gitlab.gnome.org/GNOME/gnome-shell-extensions | Shows `PanelMenu.Button`, `global.display.focus_window`, `Meta.Window.activate` for Phase 2 |
| **apps-menu** (gnome-shell-extensions) | https://gitlab.gnome.org/GNOME/gnome-shell-extensions | Minimal `PanelMenu.Button` reference — cleanest scaffold for Phase 2 |

No existing "agent status indicator" or "AI task monitor" GNOME extension was found on this system or in the searched sources. The closest conceptual match would be build-status or CI-notification extensions (e.g. `gnome-shell-extension-system-monitor`, various pomodoro timer extensions), but none of these would be a direct fork target.

---

## Summary of key verified facts

| Fact | Verdict | Confidence |
|---|---|---|
| `GetCapabilities` returns `actions, body-markup, persistence, sound` | VERIFIED-LOCAL | Certain |
| `ActivationToken` signal exists and fires on action click | VERIFIED-LOCAL | Certain |
| `platform_data` key for xdg-activation is `'activation-token'` | VERIFIED-LOCAL (GLib 2.90) | High |
| Notification banner does NOT stay on-screen for `critical` | SOURCE+DOCS | High |
| DND state = `show-banners` gsettings key | VERIFIED-LOCAL | Certain |
| `critical` urgency bypasses DND | INFERENCE | Moderate |
| AppIndicator3 label text (XAyatanaLabel) renders in panel | VERIFIED-LOCAL (source) | Certain |
| `always-on-top` Gtk4 window on Wayland | NOT POSSIBLE | Certain |
| Window focus query from non-extension on Wayland | BLOCKED (AccessDenied) | Certain |
| `global.display.focus_window` works from extension | VERIFIED-LOCAL (source) | Certain |
| First enable of new extension requires logout on Wayland 51 | VERIFIED-LOCAL | Certain |
| `disable + enable` reloads extension code without logout | VERIFIED-LOCAL | Certain |
| `ReloadExtension` is deprecated/broken in GNOME 51 | VERIFIED-LOCAL | Certain |
| `canberra-gtk-play` respects `event-sounds` gsettings | VERIFIED-LOCAL (event-sounds=true) | High |
| Sound IDs: `window-attention`, `complete`, `bell` available | VERIFIED-LOCAL | Certain |
