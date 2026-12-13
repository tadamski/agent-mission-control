# Implementer Rules & Verification Protocol

When implementing features or bugfixes in `bob-notify-hub`:

## Mandatory Final Step: Service & HUD Restart

`mch` runs as a single-instance GTK4/Libadwaita application (`Adw.Application`). Simply closing the window or launching `mch` again will NOT reload modified Python files if the background process is running.

**Every implementer MUST run the following command as their final step before completing any task:**

```bash
# 1. Compile modified Python files to catch syntax errors
python3 -m py_compile hud/*.py hub/*.py ctl/*.py

# 2. Restart the background HUD process
pkill -f 'hud/main' || true
killall mch 2>/dev/null || true
/home/tomek/.local/bin/mch &

# 3. Restart the hub daemon
systemctl --user restart agent-hub.service
```
