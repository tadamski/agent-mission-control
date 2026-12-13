# AGENT-RULES.md — Standing Rules for Every Agent in AMC

> Every task in this project references this file instead of restating these rules.
> These rules cannot be overridden by task-specific instructions unless the task explicitly names the rule and says "Tomek approved".

---

## 1. Process Safety & Termination Invariants
- **NEVER execute broad `killall` or `pkill` on GUI applications (`amc`, `hud/main.py`) or editors.**
- Always identify specific PIDs (`pgrep -fa "hud/main.py|amc"`) and terminate only the specific process (`kill -TERM <pid>`).
- To launch the AMC GUI in the background during development:
  ```bash
  kill -TERM <pid> 2>/dev/null || true; sleep 0.5; /home/tomek/.local/bin/amc &
  ```
- To restart the daemon service:
  ```bash
  systemctl --user restart agent-hub.service
  ```

---

## 2. Shell & Resumption Invariants
- **Zero Command Re-Execution on Shell Restore**: Shell sessions (`kind: "shell"`) must **never** automatically re-execute past arbitrary bash commands upon restore or relaunch. Restoring a shell session opens a clean interactive bash prompt (`--rcfile ctl/mch-bashrc -i`) in the verified `cwd`.
- **Restored Agents Must Land Idle**: Restoring Bob (`bob --resume <hex_task_id>`) or Claude (`claude --resume <canonical_uuid>`) must open the prior conversation awaiting user prompt without auto-continuing a turn.
- **Idempotent Tab Spawning**: When launching or restoring tabs, always verify `name_in_use(name)` to prevent duplicate tabs for already-running sessions.

---

## 3. Data & Schema Invariants (`canvas.json` Schema v3)
- `version`: Strictly integer `3`.
- `kind`: Strictly one of `"bob"`, `"claude"`, `"shell"`, or `"unknown"`. Never guess agent kind from session name substrings.
- `kind_source`: `"observed"` (verified from hook or launch arguments) or `"unknown"`.
- `cwd_verified`: Boolean flag (`true` only when `cwd` was confirmed via `/proc/<pid>/cwd`, hook payload, or launch directory; never fallback to `$HOME` if unverified).
- `resume_id`:
  - **Bob**: strictly 32-character lowercase hex string (`^[0-9a-f]{32}$`).
  - **Claude**: strictly canonical UUID (`^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$`).
  - **Shell**: `null`.
- `closed_by_user`: Set to `true` when explicitly closed by the user (UI Close button or clean shell exit). Stays `false` across unexpected terminal crashes or system reboots.

---

## 4. Testing & Verification Requirements
- Every new feature, schema change, or bugfix must have automated unit tests in [`lab/`](../lab).
- Run the full test suite before committing or reporting task completion:
  ```bash
  python3 -m unittest discover -s lab -p "test_*.py"
  ```
- All tests must pass with zero failures and zero new warnings.

---

## 5. UI & Ergonomics Invariants (GTK4 / Libadwaita)
- **Spatial Grid Cards**: Dimensions are `CARD_WIDTH = 280`, `CARD_HEIGHT = 108`, with `20px` margins.
- **Session Name Space**: The session name label resides on its own dedicated middle row with full-width horizontal expansion to prevent premature ellipsis truncation.
- **Crash Recovery Banner**: Only surfaced when unclosed sessions (`closed_by_user: false`) died unexpectedly. A header bar `[↺ Restore]` button and `Ctrl+Shift+R` shortcut are available for on-demand restoration.
- **Icon Rendering**: Use [`create_agent_icon_widget(kind, name, pixel_size=24)`](../hud/icons.py:92).
