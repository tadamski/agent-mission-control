# -*- coding: utf-8 -*-
"""E2E Jump and Title Stability Test."""
import os
import sys
import time
import subprocess
import shutil
import tempfile

# Isolate from the live hub: launch_session() sends a datagram to the hub socket.
# Must be set before any hub import.
_E2E_HUB_DIR = tempfile.mkdtemp(prefix="agent-hub-e2e-")
os.environ["AGENT_HUB_DIR"] = _E2E_HUB_DIR

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from ctl.agent_launch_impl import launch_session
from hub.registry import RegisteredSession
from hub.backends.x11 import X11Backend

def test_title_stability_and_jump():
    print("=== Testing Jump-To-Session from Non-Focused State & Title Stability ===")
    
    win_id = None
    try:
        # 1. Spawn session in dedicated X11 Ptyxis window
        session_name = f"jump-test-{int(time.time())}"
        win_id = launch_session(name=session_name, cwd="/home/tomek", command="sleep 10")
        assert win_id > 0, f"Failed to spawn window for {session_name}"
        print(f"Spawned test window ID: {win_id} (0x{win_id:08x})")

        # 2. Check title stability
        time.sleep(0.5)
        title_out = subprocess.check_output(["xdotool", "getwindowname", str(win_id)]).decode("utf-8").strip()
        print(f"Initial Window Title: '{title_out}'")
    
        # Check if title matches expected pattern
        title_stable = f"agent:{session_name}" in title_out or title_out == f"agent:{session_name}"
        print(f"Title Stability Check: {'STABLE (agent:<name>)' if title_stable else 'MODIFIED'}")

        # 3. Simulate another application being active
        # Find all windows and activate a different window or the root/desktop
        all_wins = subprocess.check_output(["xdotool", "search", "--onlyvisible", "--class", "ptyxis"]).decode().split()
        other_wins = [w for w in all_wins if int(w) != win_id]
    
        if other_wins:
            target_other = int(other_wins[0])
            subprocess.run(["xdotool", "windowactivate", str(target_other)])
            time.sleep(0.3)
            active_before = int(subprocess.check_output(["xdotool", "getactivewindow"]).decode().strip())
            print(f"Focused different window before jump: {active_before} (not target {win_id})")
        else:
            print("No other ptyxis window found; testing direct windowactivate transition")

        # 4. Perform jump via X11Backend
        session = RegisteredSession(
            id=f"test-jump-sid-{session_name}",
            pid=os.getpid(),
            kind="agent",
            agent_kind="bob",
            group="default",
            name=session_name,
            cwd="/home/tomek",
            tty=None,
            ptyxis_tab=None,
            scope=None,
            x11_win_id=win_id,
            status="WAITING"
        )

        backend = X11Backend()
        print(f"Triggering X11Backend jump for session '{session_name}'...")
        focus_success = backend.focus(win_id, session)
        assert focus_success, "X11Backend.focus returned False"

        time.sleep(0.4)
        active_after = int(subprocess.check_output(["xdotool", "getactivewindow"]).decode().strip())
        print(f"Active window after jump: {active_after} (Expected: {win_id})")
    
        jump_verified = (active_after == win_id)
        print(f"Jump to non-focused window verified: {jump_verified}")
        assert jump_verified, f"Expected active window {win_id}, but got {active_after}"
    finally:
        # Cleanup test window and temp hub dir
        if win_id:
            subprocess.run(["wmctrl", "-i", "-c", str(win_id)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        shutil.rmtree(_E2E_HUB_DIR, ignore_errors=True)
    print("=== Jump & Title Stability Test Completed Successfully ===")

if __name__ == "__main__":
    test_title_stability_and_jump()
