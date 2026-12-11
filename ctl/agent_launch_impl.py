# -*- coding: utf-8 -*-
"""Agent Attention Hub — Launch Implementation Helper."""
import os
import sys
import time
import json
import socket
import subprocess

def _apply_window_hygiene(win_id: int, timeout: float = 3.0) -> bool:
    """Apply skip_taskbar/skip_pager and verify via _NET_WM_STATE, retrying until mapped."""
    deadline = time.monotonic() + timeout
    while True:
        try:
            subprocess.run(
                ["wmctrl", "-i", "-r", str(win_id), "-b", "add,skip_taskbar,skip_pager"],
                stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=2,
            )
            state = subprocess.run(
                ["xprop", "-id", str(win_id), "_NET_WM_STATE"],
                capture_output=True, text=True, timeout=2,
            ).stdout
            if "_NET_WM_STATE_SKIP_TASKBAR" in state and "_NET_WM_STATE_SKIP_PAGER" in state:
                return True
        except (subprocess.TimeoutExpired, OSError):
            pass
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.1)

def launch_session(name: str = None, agent: str = "bob", cwd: str = None, command: str = None) -> int:
    # Default directory is always user home (/home/tomek) unless explicitly overridden
    default_home = os.path.expanduser("~")
    cwd = os.path.abspath(cwd or default_home)
    if not name or not name.strip():
        name = f"{agent}-{time.strftime('%m%d-%H%M')}"
    name = name.strip()

    title = f"agent:{name}"
    cmd = command or agent

    wrapper_cmd = (
        f"export AGENT_HUB_SESSION='{name}'; "
        f"export AGENT_HUB_TITLE='{title}'; "
        f"cd '{cwd}'; "
        f"{cmd}; "
        f"exec bash"
    )

    env = os.environ.copy()
    env["GDK_BACKEND"] = "x11"
    env["AGENT_HUB_SESSION"] = name
    env["AGENT_HUB_TITLE"] = title

    print(f"[Launcher] Starting {agent} in dedicated window '{title}' (CWD: {cwd})...")
    proc = subprocess.Popen(
        ["ptyxis", "-s", "-T", title, "-d", cwd, "--", "bash", "-i", "-c", wrapper_cmd],
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL
    )

    # Wait up to 3s for window creation
    win_id = None
    for _ in range(15):
        time.sleep(0.2)
        try:
            out = subprocess.check_output(
                ["xdotool", "search", "--name", f"^{title}$"],
                stderr=subprocess.DEVNULL
            ).decode("utf-8").strip().split()
            if out:
                win_id = int(out[-1])
                break
        except Exception:
            pass

    if win_id:
        print(f"[Launcher] Window created with ID: {win_id} (0x{win_id:08x})")
        # Apply window hygiene: hide from taskbar and pager
        if _apply_window_hygiene(win_id):
            print(f"[Launcher] Window hygiene applied: skip_taskbar, skip_pager ✓")
        else:
            print(f"[Launcher] Warning: window hygiene could not be verified for window {win_id}")
    else:
        print(f"[Launcher] Warning: Window title search timed out. Window will be matched by PID.")

    # Immediately register session with hub daemon so it appears on HUD / Tray instantly
    try:
        runtime_dir = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
        sock_path = os.path.join(os.environ.get("AGENT_HUB_DIR") or os.path.join(runtime_dir, "agent-hub"), "hub.sock")
        init_event = {
            "schema_version": 2,
            "ts": time.time(),
            "agent": {"kind": agent, "version": None},
            "session": {
                "id": name,
                "pid": proc.pid,
                "name": name,
                "group": "default",
                "cwd": cwd,
                "project_name": os.path.basename(cwd)
            },
            "terminal": {
                "tty": None,
                "scope": None,
                "ptyxis_tab": None,
                "kitty_window_id": None,
                "x11_win_id": win_id
            },
            "event": {
                "type": "activity",
                "tool": "session_spawn",
                "summary": f"Starting {agent} in {cwd}"
            }
        }
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        sock.setblocking(False)
        sock.sendto(json.dumps(init_event).encode("utf-8"), sock_path)
        sock.close()
    except Exception:
        pass

    return win_id or 0
