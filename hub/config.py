# -*- coding: utf-8 -*-
"""Agent Attention Hub — Configuration & Path Constants."""
import os

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
AGENTS_DIR = os.path.join(PROJECT_ROOT, "agents.d")
HOOK_PATH = os.path.join(PROJECT_ROOT, "hook", "hub-hook")

XDG_RUNTIME_DIR = os.environ.get("XDG_RUNTIME_DIR") or f"/run/user/{os.getuid()}"
HUB_RUNTIME_DIR = os.environ.get("AGENT_HUB_DIR") or os.path.join(XDG_RUNTIME_DIR, "agent-hub")

SOCKET_PATH = os.path.join(HUB_RUNTIME_DIR, "hub.sock")
REGISTRY_PATH = os.path.join(HUB_RUNTIME_DIR, "registry.json")
POLICY_PATH = os.path.join(HUB_RUNTIME_DIR, "policy.json")
AGENTS_CACHE_PATH = os.path.join(HUB_RUNTIME_DIR, "agents-cache.json")

AUTO_APPROVE_DEFAULT_SECONDS = 8 * 3600  # default auto-approve duration; 0 = until disarmed (explicit opt-in only)
AUTO_EXPIRY_WARN_SECONDS = 600           # warn once when this many seconds remain

# Tab calibration (DECISIONS D6 exception, calibration path ONLY, never the jump path): when a session waits and its
# tab uuid is unknown, forge Ptyxis shell-integration termprops on its tty so Ptyxis announces the tab uuid.
# Enabled after the throwaway `top` test (8 forged cycles, no corruption, user-confirmed). Set False to disable.
TTY_CALIBRATION = True
CALIB_PREEXEC_DELAY_SECONDS = 1.0   # Ptyxis needs >=250ms plus time to poll the foreground command line
CALIB_WINDOW_SECONDS = 3.0          # AddNotification arriving this long after the forged precmd is attributed
CALIB_RETRY_SECONDS = 30.0          # between attempts for one session
CALIB_MAX_ATTEMPTS = 20             # ~10 min of retries per request while the session is not WORKING

DEBOUNCE_DELAY_SECONDS = 0.400  # 400ms debounce
IDLE_TIMEOUT_SECONDS = 60.0
PROCESS_SCAN_INTERVAL_SECONDS = 10.0
SOCKET_CHECK_INTERVAL_SECONDS = 5.0

def ensure_runtime_dir():
    """Create the runtime dir 0700; tighten an existing one we own (defence in depth)."""
    os.makedirs(HUB_RUNTIME_DIR, mode=0o700, exist_ok=True)
    st = os.stat(HUB_RUNTIME_DIR)
    if st.st_uid == os.getuid() and (st.st_mode & 0o777) != 0o700:
        os.chmod(HUB_RUNTIME_DIR, 0o700)
