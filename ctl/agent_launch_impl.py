# -*- coding: utf-8 -*-
"""Agent Attention Hub — Launch Implementation Helper."""
import os
import sys
import time
import json
import shlex
import socket
import subprocess
import tomllib

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MCH_TAB = os.path.join(PROJECT_ROOT, "ctl", "mch-tab")
NAME_MAX = 80

class NewTabError(Exception):
    """A new-tab request that was refused or failed; the message is safe to show the user."""

# Env vars an agent sets for its own children; a console started with them says "Nested session not allowed".
# BOB_SESSION / BOB_SUPERVISED: found in Bob's process environment (/proc/<pid>/environ, names only).
# CLAUDECODE: set by Claude Code for its children (name present in the claude binary).
NESTING_ENV_VARS = ("BOB_SESSION", "BOB_SUPERVISED", "CLAUDECODE")

def clean_env(env: dict = None) -> dict:
    """Copy of `env` (default: os.environ) without the agent-nesting variables."""
    return {k: v for k, v in (os.environ if env is None else env).items() if k not in NESTING_ENV_VARS}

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

class LaunchResult(int):
    """Window id (0 if not found) that also carries `hub_ok`: False if the hub never got the registration."""
    def __new__(cls, win_id: int, hub_ok: bool = True):
        obj = super().__new__(cls, win_id)
        obj.hub_ok = hub_ok
        return obj

def _register_with_hub(sock_path: str, event: dict) -> bool:
    """Connect-only probe, then a blocking (1s timeout) send. True only if the datagram was handed to the hub."""
    try:
        probe = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            probe.connect(sock_path)
        finally:
            probe.close()
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            sock.settimeout(1.0)
            sock.sendto(json.dumps(event).encode("utf-8"), sock_path)
        finally:
            sock.close()
        return True
    except OSError:
        return False

def _notify_failure(msg: str) -> None:
    """Best-effort desktop notification; ignored if notify-send is missing or slow."""
    try:
        subprocess.run(["notify-send", "-u", "critical", "-a", "Agent Attention Hub",
                        "Agent session not registered", msg],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=3)
    except (OSError, subprocess.SubprocessError):
        pass

def launch_session(name: str = None, agent: str = "bob", cwd: str = None, command: str = None) -> LaunchResult:
    # Default directory is always user home (/home/tomek) unless explicitly overridden
    default_home = os.path.expanduser("~")
    cwd = os.path.abspath(cwd or default_home)
    if not name or not name.strip():
        name = f"{agent}-{time.strftime('%m%d-%H%M')}"
    name = name.strip()

    title = f"agent:{name}"
    cmd = command or shlex.quote(agent)

    # Constant script text: name and cwd travel via the environment / `-d`, never interpolated into a shell string.
    # (`command` is the caller's explicit shell command and is passed as data in AGENT_HUB_CMD.)
    wrapper_cmd = 'eval "$AGENT_HUB_CMD"; exec bash'

    env = clean_env()
    env["GDK_BACKEND"] = "x11"
    env["AGENT_HUB_SESSION"] = name
    env["AGENT_HUB_TITLE"] = title
    env["AGENT_HUB_CMD"] = cmd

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

    # Immediately register session with hub daemon so it appears on HUD / Tray instantly.
    # Failure here must never be silent: the user would see a window the hub never hears about.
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
    hub_ok = _register_with_hub(sock_path, init_event)
    if not hub_ok:
        msg = (f"[Launcher] ERROR: hub not reachable at {sock_path}; session '{name}' will NOT appear "
               f"in HUD/tray. Run: systemctl --user restart agent-hub.service")
        print(msg, file=sys.stderr, flush=True)
        _notify_failure(msg)

    return LaunchResult(win_id or 0, hub_ok)

# ---------------------------------------------------------------------------------------------------------------
# Named Ptyxis tabs (agentctl new-tab, HUD "New Session"): the tab runs ctl/mch-tab, which registers itself.
# ---------------------------------------------------------------------------------------------------------------

def validate_name(name) -> str:
    """The user-chosen session name: non-empty, <= NAME_MAX chars, printable, no control chars/newlines."""
    if not isinstance(name, str) or not name.strip():
        raise NewTabError("name must not be empty")
    name = name.strip()
    if len(name) > NAME_MAX:
        raise NewTabError(f"name is longer than {NAME_MAX} characters")
    if not name.isprintable():
        raise NewTabError("name contains control or non-printable characters")
    return name

def known_agents() -> list:
    """Agent kinds configured in agents.d/*.toml (the single source of agent knowledge)."""
    from hub import config
    kinds = []
    try:
        names = sorted(os.listdir(config.AGENTS_DIR))
    except OSError:
        return kinds
    for fname in names:
        if not fname.endswith(".toml"):
            continue
        try:
            with open(os.path.join(config.AGENTS_DIR, fname), "rb") as f:
                kinds.append(tomllib.load(f).get("agent", {}).get("kind") or os.path.splitext(fname)[0])
        except (OSError, tomllib.TOMLDecodeError):
            continue
    return kinds

def name_in_use(name: str) -> bool:
    """True if a live registry row already has this name or id (the hook binds agent rows by name)."""
    from hub import config
    try:
        with open(config.REGISTRY_PATH, "r", encoding="utf-8") as f:
            sessions = json.load(f).get("sessions", {})
    except (OSError, ValueError):
        return False
    for sid, s in sessions.items():
        if isinstance(s, dict) and name in (sid, s.get("name")) and os.path.exists(f"/proc/{s.get('pid')}"):
            return True
    return False

def new_tab(name: str, cwd: str = None, agent: str = None, command: str = None) -> str:
    """Open a Ptyxis tab titled `name` in the active window running ctl/mch-tab. Returns the validated name.

    Everything is passed as argv (never a shell string). The tab itself registers with the hub, so the card
    carries the real pid and tty. Raises NewTabError with a user-presentable message.
    """
    name = validate_name(name)
    if agent and command:
        raise NewTabError("choose either an agent or a command, not both")
    cwd = os.path.abspath(os.path.expanduser(cwd or "~"))
    if not os.path.isdir(cwd):
        raise NewTabError(f"working directory does not exist: {cwd}")
    argv = [MCH_TAB, "--name", name]
    if agent:
        if agent not in known_agents():
            raise NewTabError(f"unknown agent '{agent}' (configured: {', '.join(known_agents()) or 'none'})")
        argv += ["--agent", agent]
    elif command is not None:
        if not isinstance(command, str) or not command.strip() or "\x00" in command:
            raise NewTabError("command must be a non-empty string")
        argv += ["--cmd", command]
    if name_in_use(name):
        raise NewTabError(f"a live session is already named '{name}'")
    try:
        proc = subprocess.Popen(["ptyxis", "--tab", "-T", name, "-d", cwd, "--"] + argv, env=clean_env(),
                                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                                start_new_session=True)
    except OSError as e:
        raise NewTabError(f"could not run ptyxis ({type(e).__name__})")
    try:
        rc = proc.wait(timeout=5)   # hands the request to the running Ptyxis and exits; None = it became the app
    except subprocess.TimeoutExpired:
        rc = 0
    if rc != 0:
        raise NewTabError(f"ptyxis exited with status {rc}")
    return name
