# Technical Question for Frontier Agent: Instant Wayland Window Activation & Taskbar Exclusion in GNOME Shell 51 (GTK4 / Libadwaita)

## 1. System Environment
- **OS**: Fedora 45 x86_64 (Kernel 7.3.4)
- **Desktop Environment**: GNOME Shell 51.2 (Wayland Session, Mutter Compositor)
- **Active Extensions**:
  - `window-list@gnome-shell-extensions.gcampax.github.com` (GNOME Classic Bottom Taskbar)
  - `mch-toggle@agent-hub` (Local user extension on the top bar)
- **Application Framework**: Python 3.15, PyGObject, GTK4 (`Gtk.Window`), Libadwaita (`Adw.Application`, `Adw.ApplicationWindow`), GIO / D-Bus.
- **Keybinding Setup**: GNOME Custom Keybinding configured in GSettings:
  - Path: `org.gnome.settings-daemon.plugins.media-keys.custom-keybinding:/org/gnome/settings-daemon/plugins/media-keys/custom-keybindings/mch/`
  - Name: `'Toggle MCH'`
  - Binding: `'<Super>a'` (Win+A)
  - Command: `'/home/tomek/.local/bin/mch'`

---

## 2. The Problems to Solve

### Problem A: Unsolicited Window Activation ("<App> is ready" Notification)
When the user is working in an active terminal (e.g. Ptyxis) or browser and presses **Win+A** (`<Super>a`):
- Instead of immediately raising and focusing the Mission Control HUD (`mch`) window, GNOME Shell / Mutter intercepts the activation and displays a notification banner at the top of the screen:
  ```
  "Agent Mission Control is ready"
  ```
- The user is forced to manually click the notification banner to actually bring the window to the foreground.
- **Desired Behavior**: Pressing **Win+A** must **instantly bring the window to the foreground and focus it with ZERO notification banners**, and pressing it again while active should minimize/toggle it.

### Problem B: Taskbar / Bottom Bar Suppression
- The HUD is a quick-access utility/overlay canvas.
- It must **not** appear as an item in the bottom taskbar (`window-list@gnome-shell-extensions.gcampax.github.com`).
- **Desired Behavior**: Exclude the window from the bottom taskbar (`skip_taskbar`) reliably on GNOME Wayland.

---

## 3. What Has Been Attempted & Results

1. **GApplication Activation (`app.activate()` / `window.present()`)**:
   - Secondary CLI invocations forward activation via D-Bus to the primary `Adw.Application` daemon.
   - Calling `self.window.present()` triggers Mutter's Focus Stealing Prevention because Mutter considers the background GApplication activation as unauthenticated/unsolicited. Result: Top notification banner appears.

2. **XDG Activation Token Forwarding (`HANDLES_COMMAND_LINE | SEND_ENVIRONMENT`)**:
   - Configured `Adw.Application` with `Gio.ApplicationFlags.HANDLES_COMMAND_LINE | Gio.ApplicationFlags.SEND_ENVIRONMENT`.
   - In `do_command_line`, extracted `token = command_line.getenv("XDG_ACTIVATION_TOKEN")` and called `self.window.set_startup_id(token)` before `self.window.present()`.
   - In `gsd-media-keys` spawned commands, `XDG_ACTIVATION_TOKEN` is often empty or unpropagated across the D-Bus activation boundary, still resulting in the notification banner.

3. **AT-SPI Accessibility Action (`Atspi.Action.do_action` / `default.activate`)**:
   - Located the accessibility frame for the HUD and invoked `default.activate`.
   - Resulted in partial focus or still intercepted by Mutter's focus-stealing rules.

4. **GNOME Shell Extension Compositor-Side Activation (`meta_window.activate(global.get_current_time())`)**:
   - Local extension `mch-toggle@agent-hub` has access to `global.get_window_actors()`.
   - Setting `meta_window.skip_taskbar = true` works inside the extension loop, but bridging external `<Super>a` media-key executions into GNOME Shell's internal compositor context without D-Bus export errors or focus interception needs a robust pattern.

---

## 4. Specific Technical Questions for the Frontier Agent

1. **What is the canonical, battle-tested way in GNOME Shell 45–51 (Wayland) to bind a global shortcut (like `<Super>a`) so that an existing GTK4 window is raised and focused instantaneously without triggering Mutter's `"is ready"` focus-stealing banner?**
   - Should the keybinding be registered directly inside the GNOME Shell extension via `Main.wm.addKeybinding` with a custom GSettings schema, bypassing `gsd-media-keys` entirely?
   - If using `Main.wm.addKeybinding`, what exact GJS pattern correctly activates `Meta.Window` (`Main.activateWindow(win)` vs `win.activate(global.get_current_time())` vs `win.focus(global.get_current_time())`)?

2. **If keeping `gsd-media-keys` custom keybinding (`/home/tomek/.local/bin/mch`), how can a GTK4 / Libadwaita client obtain and pass a valid Wayland xdg-activation token (`xdg_activation_v1`) to Mutter so `Gtk.Window.present()` is unconditionally granted foreground focus?**

3. **What is the recommended method to permanently flag a GTK4 / Libadwaita top-level window as `skip_taskbar` on Wayland so that `window-list` and GNOME Dash ignore it without breaking keyboard focus and modal interaction?**
