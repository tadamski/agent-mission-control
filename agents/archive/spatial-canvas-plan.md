# Spatial 2D Canvas for Mission Control HUD (MCH) — Implementation Plan

## Top-Level Overview
Transform the Mission Control HUD from a vertical categorized list into a freeform 2D spatial canvas. Each active agent shell tab is represented as a movable rectangle (card tile) on the canvas. Users can freely drag and organize agent tiles into custom spatial clusters (e.g., Upstream on the left, EAP test suites on the right, infrastructure in the center). Tile positions `(x, y)` are saved to disk and restored across HUD launches. All existing mechanics (native tab focus, auto-approval controls, audio alerts, and session launching) remain intact.

---

## Architecture & Visual Design

```
+-----------------------------------------------------------------------------------------+
| [New Session] [🔔 Sound]      [Spatial Canvas HUD]            [Auto-Approve: ON (30m)]  |
+-----------------------------------------------------------------------------------------+
|                                                                                         |
|   +-----------------------+                         +-------------------------------+   |
|   | ⛔ [BOB] auth-fix     |                         | ◐ [BOB] eap-testsuite         |   |
|   | ⚠️ Needs permission   |                         | 📁 /home/tomek/EAP7-2063      |   |
|   | [Jump to Tab →]       |                         | [Jump to Tab →]               |   |
|   +-----------------------+                         +-------------------------------+   |
|     (Upstream Cluster)                                (Downstream Cluster)              |
|                                                                                         |
|   +-----------------------+                                                             |
|   | ✓ [BOB] upstream-pr   |                                                             |
|   | Turn completed        |                                                             |
|   | [Jump to Tab →]       |                                                             |
|   +-----------------------+                                                             |
|                                                                                         |
+-----------------------------------------------------------------------------------------+
```

---

## Sub-Tasks

### Task 1: Persistent Canvas Coordinate Storage
- **Intent:** Manage persistent `(x, y)` tile positions for sessions so spatial layouts survive across HUD restarts and reloads.
- **Expected Outcomes:**
  - Coordinates stored in `~/.config/agent-hub/canvas.json` strictly keyed on session NAME.
  - Helper module `hud/canvas_store.py` providing `get_position`, `save_position`, and `allocate_slot_for_session`.
  - Coordinates clamped to `x >= 0, y >= 0` on load.
- **Status:** `[x] done`

---

### Task 2: Freeform 2D Canvas Container with Drag & Drop
- **Intent:** Replace vertical `Gtk.Box` in `hud/window.py` with an interactive 2D canvas (`Gtk.Fixed` inside `Gtk.ScrolledWindow`) supporting native `Gtk.GestureDrag`.
- **Expected Outcomes:**
  - Tiles can be dragged with mouse/trackpad to any `(x, y)` position on the canvas.
  - Threshold of 6px in `drag-update` before claiming sequence so child button clicks are not stolen.
  - Coordinate persistence triggered atomically on `drag-end`.
  - Dynamic `set_size_request(w, h)` computed to ensure scrolling works as cards are placed outward.
- **Status:** `[x] done`

---

### Task 3: Spatial Tile Visual Design & State Styling
- **Intent:** Design rich, distinct rectangles with live visual cues for agent state (Attention Required ⛔, Working ◐, Done ✓).
- **Expected Outcomes:**
  - **Attention Required (⛔):** High-contrast red/amber border with warning indicator.
  - **Working (◐):** Blue accent with spinner and active directory.
  - **Done / Idle (✓):** Clean green accent indicating turn completion.
  - **Jump Interaction:** Drag anywhere on card; Jump exclusively via `[Jump to Tab →]` button.
  - **Unidentified Tab Guard:** If tab UUID is not harvested yet, Jump button is disabled with descriptive tooltip.
- **Status:** `[x] done`

---

### Task 4: Real-time In-Place Reconciliation & Drag Protection
- **Intent:** Ensure real-time state changes from `HudStateClient` update existing tile contents in-place without resetting tiles being dragged.
- **Expected Outcomes:**
  - `HudWindow.refresh_ui()` maintains `name -> card_widget` map and updates labels/classes in-place.
  - Dragging a card is never interrupted or yanked back by background state refresh (tracks `self._dragging_name`).
  - Removed/dead sessions are cleanly unmapped from canvas.
- **Status:** `[x] done`

---

### Task 5: Testing & User Verification
- **Intent:** Validate canvas dragging, coordinate persistence, state indicators, and tab jumping.
- **Expected Outcomes:**
  - Tested coordinate storage in `lab/test_canvas_e2e.py` (PASS).
  - Verified `expires_at = 0` indefinite handling across all consumers.
- **Status:** `[x] done`
