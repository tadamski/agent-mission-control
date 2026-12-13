# Task Specification: Shell Session Fix in HUD & Automatic Terminal Registration

**Target Components**: `hud/window.py`, `ctl/agent_launch_impl.py`, `ctl/mch-shell-hook.bash`, `ctl/agentctl`  
**Role**: Architectural Specification for Implementation Squad  
**Status**: Ready for Implementation  

---

## 1. Problem Statement & User Feedback

1. **"Shell" & "Command" Creation Bug in HUD (`New Session`)**:
   - In `hud/window.py`, selecting "Shell" or "Command" passed `agent = "manual"` to `new_tab()`.
   - `ctl/agent_launch_impl.py` checked `if agent not in known_agents(): raise NewTabError(...)`, rejecting `"manual"` because only `bob` and `claude` are in `known_agents()`.
   - Result: Creating a plain Shell or Command failed with `"unknown agent 'manual'"`.
2. **Auto-Register External Shells**:
   - When the user opens a regular terminal tab anywhere (in Fedora terminal/Ptyxis via `Ctrl+Shift+T` or CLI), it should automatically appear as an active session card in `mch` and remove itself when closed.

---

## 2. Detailed Technical Specifications

### 2.1 Fix HUD New Session Handler (`hud/window.py`)

In `hud/window.py` around line 916:
```python
chosen = types[type_dd.get_selected()]
if chosen == "Command":
    agent = None
    cmd = cmd_entry.get_text().strip()
    if not cmd:
        self.show_toast("Not created: command cannot be empty")
        return
elif chosen == "Shell":
    agent = None
    cmd = None
else:
    agent = chosen.split("Agent: ", 1)[1]
    cmd = None
```
*(Passing `agent=None, cmd=None` invokes `mch-tab --name NAME` which starts an interactive shell and registers as `kind="manual"`).*

---

### 2.2 Global Shell Integration Hook (`ctl/mch-shell-hook.bash`)

Create `ctl/mch-shell-hook.bash` for sourcing in `~/.bashrc`:

```bash
# Agent Attention Hub — Automatic Shell Tab Hook
if [[ -n "$PS1" && -z "$AGENT_HUB_SESSION" && -n "$XDG_RUNTIME_DIR" ]]; then
    _mch_sock="$XDG_RUNTIME_DIR/agent-hub/hub.sock"

    if [[ -S "$_mch_sock" ]]; then
        _mch_pid=$$
        _mch_sid="shell-$_mch_pid"
        _mch_name="shell-$(basename "$PWD")-$_mch_pid"

        # Capture cgroup scope for Ptyxis tab matching
        _mch_scope=$(grep ptyxis-spawn /proc/self/cgroup 2>/dev/null | cut -d: -f3)

        _mch_send() {
            local ev_type="$1"
            local summary="$2"
            local cwd="$PWD"
            local payload=$(python3 -c "
import json, time, os
print(json.dumps({
    'schema_version': 2,
    'ts': time.time(),
    'agent': {'kind': 'manual', 'version': None},
    'session': {
        'id': '$_mch_sid',
        'pid': $_mch_pid,
        'name': '$_mch_name',
        'name_locked': False,
        'kind': 'manual',
        'group': 'default',
        'cwd': '$cwd',
        'project_name': os.path.basename('$cwd')
    },
    'terminal': {
        'tty': os.readlink('/proc/self/fd/0') if os.path.exists('/proc/self/fd/0') else None,
        'scope': '$_mch_scope' if '$_mch_scope' else None,
        'ptyxis_tab': os.environ.get('PTYXIS_TAB')
    },
    'event': {'type': '$ev_type', 'tool': None, 'summary': '$summary'}
}))")
            python3 -c "
import socket
s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
try:
    s.sendto('''$payload'''.encode('utf-8'), '$_mch_sock')
finally:
    s.close()
" 2>/dev/null || true
        }

        # Initial Registration on Shell Startup
        _mch_send "manual_mark" "Interactive shell"

        # PROMPT_COMMAND hook for command status
        _mch_prompt_hook() {
            local rc=$?
            local sum="idle"
            if [[ $rc -ne 0 ]]; then
                sum="command failed (exit $rc)"
            fi
            _mch_send "activity" "$sum"
        }

        PROMPT_COMMAND="_mch_prompt_hook${PROMPT_COMMAND:+; $PROMPT_COMMAND}"

        # Cleanup on shell exit
        trap '_mch_send "session_end" "closed"' EXIT
    fi
fi
```

---

### 2.3 CLI Helper `agentctl shell-hook` (`ctl/agentctl`)

Add subcommands to `ctl/agentctl`:
- `agentctl shell-hook install`: Adds `source ~/workspace/bob-notify-hub/ctl/mch-shell-hook.bash` to `~/.bashrc`.
- `agentctl shell-hook uninstall`: Removes the line from `~/.bashrc`.
- `agentctl shell-hook status`: Checks if the hook is installed and active.

---

## 3. Mandatory Verification & Process Bounce

1. `python3 -m py_compile hud/window.py ctl/agent_launch_impl.py ctl/agentctl`
2. `kill -15 $(pgrep -f 'bin/mch') 2>/dev/null || true; sleep 0.2; /home/tomek/.local/bin/mch &`
3. Verify:
   - In HUD: `Ctrl+N` -> Select "Shell" -> Click "Open Tab" opens tab successfully.
   - Sourcing `ctl/mch-shell-hook.bash` in any new terminal tab registers it in MCH and removes it on `exit`.
