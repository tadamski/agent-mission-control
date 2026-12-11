# Plan: MCH (Mission Control HUD) Session Launcher & Workspace Default

## Top-Level Overview
Add direct session launching from the MCH (Mission Control HUD) GUI. When the user clicks the `[+ New Session]` button in the MCH header, a clean Libadwaita dialog prompts for a session name. The launcher then starts Bob in the user's home directory (`/home/tomek`) in a dedicated X11 window with taskbar hygiene applied (`skip_taskbar`, `skip_pager`) and instant jump indexing.

---

## Sub-Tasks

### Sub-Task 1: Launcher Working Directory Default (`/home/tomek`)
- **Intent:** Guarantee that all Bob sessions spawned via the launcher default to `/home/tomek` rather than an arbitrary current directory.
- **Expected Outcomes:** Spawning a session without an explicit `cwd` always opens in `/home/tomek`.
- **Todo List:**
  1. [x] Update `ctl/agent_launch_impl.py` to default `cwd` to `/home/tomek` (`os.path.expanduser("~")`).
  2. [x] Ensure the shell command cd-s into `/home/tomek` before executing `bob`.
- **Relevant Context:** `ctl/agent_launch_impl.py`
- **Status:** `[x] done`

---

### Sub-Task 2: MCH Modal Launch Dialog & HeaderBar Button
- **Intent:** Provide a clean, keyboard-friendly GUI prompt in MCH to input a session name and spawn an agent.
- **Expected Outcomes:**
  - A prominent `[+ New Session]` button appears on the left side of the MCH HeaderBar.
  - Clicking the button (or pressing `<Control>n`) opens an `Adw.AlertDialog` modal dialog containing a text input field for the session name.
  - Pressing Enter or clicking "Start" launches the session in `/home/tomek` and shows a confirmation toast.
  - If the input is empty, generates a clean timestamped default name (e.g. `bob-1211-1045`).
- **Todo List:**
  1. [x] Add `[+ New Session]` button to `_build_header_controls()` in `hud/window.py`.
  2. [x] Implement `_on_new_session_clicked()` using `Adw.AlertDialog` with an embedded `Gtk.Entry`.
  3. [x] Wire dialog response to call `ctl.agent_launch_impl.launch_session(name=session_name, agent="bob", cwd="/home/tomek")`.
  4. [x] Display toast notification in MCH confirming the launch.
- **Relevant Context:** `hud/window.py`, `ctl/agent_launch_impl.py`
- **Status:** `[x] done`

---

### Sub-Task 3: End-to-End Verification in MCH
- **Intent:** Verify that clicking `[+ New Session]` in MCH prompts for a name, starts Bob in `/home/tomek`, hides the window from the taskbar, and indexes it in MCH for single-click jump.
- **Expected Outcomes:**
  - Launching from MCH creates a dedicated window starting in `/home/tomek`.
  - Window appears in MCH session list with the chosen name.
  - Clicking **[Jump to Console →]** in MCH raises the exact window.
- **Todo List:**
  1. [x] Run automated test asserting `launch_session` defaults to `/home/tomek` with user-defined names.
  2. [x] Run MCH GUI smoke test.
- **Relevant Context:** `lab/smoke_test.py`, `hud/window.py`
- **Status:** `[x] done`
