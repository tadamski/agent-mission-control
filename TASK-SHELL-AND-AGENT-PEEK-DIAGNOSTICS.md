# TASK SPECIFICATION: Active Command Spinner & Running State for Shells

## 1. Dynamic Shell Process State ([`hud/window.py:660`](hud/window.py:660))
- **Live Command Detection**: Checks the process tree of the shell PID in real-time, reading `/proc/<pid>/cmdline` and resolving command wrappers (e.g. `mvn` from `java ... Launcher`, `npm` from `node ... npm-cli.js`, `pytest` from `python3 -m pytest`, wrapper scripts).
- **Running Wheel Spinner (`Gtk.Spinner`)**: When a command is actively executing, the card displays the active spinning wheel indicator and the blue `card-working` highlight.
- **Card Subtitle Icon & Tooltip**: Displays the clean gear icon `⚙️` without cluttering the card with long command text. Hovering over `⚙️` displays the exact full command line in the tooltip (e.g. `⚙️ Running: mvn clean install -DskipTests (PID 12345)`).
- **Activity Peek Popover**: Formats execution diagnostics clearly as `⚙️ Command: mvn clean install ... (PID 12345)` with CPU% and elapsed time.
- **Idle State**: When the command finishes and returns to the prompt, the card immediately transitions to idle (`done`), displaying the green checkmark with a clean subtitle.
