#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Agent Attention Hub — End-to-End Live Smoke Test Suite.

Exercises the complete Hub stack:
1. Hub Daemon startup & socket initialization (0600)
2. Hook Shim event processing & normalization (Schema v2)
3. State machine transitions (Debounce, Correlated Wait Sets, Audio, Notifications)
4. Auto-Approve policy engine & template injection
5. HUD State Client synchronization & GLib file monitoring
6. Pluggable Terminal Backends (Kitty & Ptyxis locate/focus drivers)
7. Process liveness & cleanup
"""
import sys
import os
import time
import json
import socket
import asyncio
import subprocess
import shutil
import tempfile
import io
import contextlib
import stat as _stat

# Isolate from the live hub: must be set before any hub/hud import (config reads it at import time).
_SMOKE_HUB_DIR = tempfile.mkdtemp(prefix="agent-hub-smoke-")
os.environ["AGENT_HUB_DIR"] = _SMOKE_HUB_DIR
# Never touch the real ~/.local/share/applications from tests.
_SMOKE_APPS_DIR = tempfile.mkdtemp(prefix="agent-hub-smoke-apps-")
os.environ["AGENT_HUB_APPS_DIR"] = _SMOKE_APPS_DIR

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from hub import config
from hub.registry import SessionRegistry, RegisteredSession
from hub.policy import PolicyManager
from hub.state_machine import StateMachine
from hub.backends import get_backend, KittyBackend, PtyxisBackend
from hub.jump import jump_to_session
from hud.state import HudStateClient

PASS = "✓ PASS"
FAIL = "✗ FAIL"

def run_shim(agent: str, payload: dict, env_extra: dict = None) -> tuple:
    env = os.environ.copy()
    env.pop("AGENT_HUB_SESSION", None)
    env.pop("AGENT_HUB_GROUP", None)
    if env_extra:
        env.update(env_extra)
    shim_path = os.path.join(PROJECT_ROOT, "hook", "hub-hook")
    p = subprocess.Popen(
        [sys.executable, "-I", "-S", shim_path, "--agent", agent],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        text=True
    )
    stdout, stderr = p.communicate(input=json.dumps(payload))
    return p.returncode, stdout, stderr

async def test_suite():
    print("=" * 70)
    print("      AGENT ATTENTION HUB — END-TO-END SMOKE TEST SUITE       ")
    print("=" * 70)

    transport = None
    spawned_win_id = None
    try:
        # 1. Clean runtime directory
        os.makedirs(config.HUB_RUNTIME_DIR, exist_ok=True)
        for f in (config.REGISTRY_PATH, config.POLICY_PATH, config.SOCKET_PATH):
            if os.path.exists(f):
                try: os.remove(f)
                except OSError: pass

        # Mock sinks for deterministic smoke test
        class MockNotif:
            def __init__(self):
                self.posted = []
                self.withdrawn = []
                self.notices = []
            def post_notice(self, notif_id, title, body):
                self.notices.append({"id": notif_id, "title": title, "body": body})
            def post_wait_notification(self, session_id, title, body, wait_type, ptyxis_tab=None):
                self.posted.append({"session_id": session_id, "title": title, "body": body, "type": wait_type})
            def withdraw_notification(self, session_id):
                self.withdrawn.append(session_id)

        class MockTray:
            def __init__(self):
                self.status = "IDLE"
                self.count = 0
            def update_badge(self, sessions, auto_active=False, time_remaining=0, sound_enabled=True):
                waiting = [s for s in sessions.values() if s.status == "WAITING" or s.total_waits_count() > 0]
                self.count = len(waiting)
                self.status = "WAITING" if self.count > 0 else "IDLE"

        registry = SessionRegistry()
        policy_mgr = PolicyManager()
        notif_mgr = MockNotif()
        tray_mgr = MockTray()

        from hub import toml_cache
        agents_cache = toml_cache.compile_agents_cache()

        state_machine = StateMachine(
            registry=registry,
            policy_mgr=policy_mgr,
            notif_mgr=notif_mgr,
            tray_mgr=tray_mgr,
            agents_cache=agents_cache
        )

        from hub.socket_server import start_socket_server, ensure_listening, HubDatagramProtocol
        transport = await start_socket_server(state_machine)
        print(f"\n[1] Hub Daemon Socket Initialized (0600): {PASS}")
        sock_stat = os.stat(config.SOCKET_PATH)
        assert (sock_stat.st_mode & 0o777) == 0o600, f"Socket mode is {oct(sock_stat.st_mode)}"

        # 2. Test HUD State Client & File Monitor
        hud_updates = []
        hud_client = HudStateClient(on_change=lambda: hud_updates.append(time.time()))
        print(f"[2] HUD State Client initialized: {PASS}")

        # 3. Test Scenario A: Bob Permission Request (needs_permission)
        test_pid = os.getpid()
        bob_perm_event = {
            "hook_event_name": "PermissionRequest",
            "session_id": "bob-smoke-1",
            "cwd": "/home/tomek/workspace/project-alpha",
            "tool_name": "execute_command",
            "tool_use_id": "call_12345",
            "tool_input": {
                "command": "git push origin main"
            }
        }

        rc, out, err = run_shim("bob", bob_perm_event, env_extra={"KITTY_WINDOW_ID": "42"})
        assert rc == 0, f"Shim failed with rc={rc}, err={err}"
        await asyncio.sleep(0.1) # Let socket receive datagram

        sess = registry.sessions.get("bob-smoke-1")
        assert sess is not None, "Session bob-smoke-1 not registered"
        assert sess.status == "WAITING", f"Expected WAITING, got {sess.status}"
        assert sess.kitty_window_id == 42, f"Expected kitty_window_id=42, got {sess.kitty_window_id}"
        assert sess.total_waits_count() == 1, f"Expected 1 wait item, got {sess.total_waits_count()}"
        print(f"[3] Hook Shim -> PermissionRequest ingested (WAITING): {PASS}")

        # Wait for debounce timer (config.DEBOUNCE_DELAY_SECONDS = 0.5s)
        await asyncio.sleep(0.6)
        assert len(notif_mgr.posted) == 1, f"Expected 1 notification posted, got {len(notif_mgr.posted)}"
        assert "git push origin main" in notif_mgr.posted[0]["body"]
        print(f"[4] Debounce & Correlated Notification Dispatch: {PASS}")

        # 4. Test Scenario B: Bob Ask Followup Question (needs_answer)
        bob_q_event = {
            "hook_event_name": "PreToolUse",
            "session_id": "bob-smoke-2",
            "cwd": "/home/tomek/workspace/project-beta",
            "tool_name": "ask_followup_question",
            "tool_use_id": "call_q_999",
            "tool_input": {
                "question": "Which deployment target do you want to use?",
                "suggestion_a": "Kubernetes staging",
                "suggestion_b": "OpenShift production"
            }
        }
        rc, out, err = run_shim("bob", bob_q_event)
        assert rc == 0
        await asyncio.sleep(0.1)

        sess2 = registry.sessions.get("bob-smoke-2")
        assert sess2 is not None
        assert sess2.status == "WAITING"
        wait_item = sess2.get_oldest_wait()
        assert wait_item["wait_type"] == "answer"
        assert "deployment target" in wait_item["summary"]
        print(f"[5] Question Special Rule -> needs_answer with summary extraction: {PASS}")

        # 5. Test Scenario C: Resolution of Wait (wait_resolved)
        bob_res_event = {
            "hook_event_name": "PermissionResolved",
            "session_id": "bob-smoke-1",
            "tool_name": "execute_command",
            "tool_use_id": "call_12345",
            "decision": "approved"
        }
        rc, out, err = run_shim("bob", bob_res_event)
        assert rc == 0
        await asyncio.sleep(0.1)

        sess = registry.sessions.get("bob-smoke-1")
        assert sess.total_waits_count() == 0, f"Expected 0 waits after resolution, got {sess.total_waits_count()}"
        assert sess.status == "WORKING", f"Expected WORKING, got {sess.status}"
        assert "bob-smoke-1" in notif_mgr.withdrawn, "Notification was not withdrawn"
        print(f"[6] Correlated Resolution -> FIFO wait pop & notification withdrawal: {PASS}")

        # 6. Test Scenario D: Turn Complete (turn_done)
        bob_stop_event = {
            "hook_event_name": "Stop",
            "session_id": "bob-smoke-1",
            "cwd": "/home/tomek/workspace/project-alpha"
        }
        rc, out, err = run_shim("bob", bob_stop_event)
        assert rc == 0
        await asyncio.sleep(0.1)

        sess = registry.sessions.get("bob-smoke-1")
        assert sess.status == "TURN_DONE", f"Expected TURN_DONE, got {sess.status}"
        print(f"[7] Stop Event -> TURN_DONE state & completion signal: {PASS}")

        # 7. Test Scenario E: Auto-Approve Policy & Fast-Path Template Injection
        policy_mgr.set_auto_approve(True, duration_seconds=1800)
        policy_mgr.save_to_disk()
        assert os.path.exists(config.POLICY_PATH)

        bob_auto_event = {
            "hook_event_name": "PermissionRequest",
            "session_id": "bob-smoke-3",
            "cwd": "/home/tomek/workspace/project-gamma",
            "tool_name": "execute_command",
            "tool_use_id": "call_auto_777",
            "tool_input": {
                "command": "npm test"
            }
        }
        rc, out, err = run_shim("bob", bob_auto_event)
        assert rc == 0
        assert '"behavior":"allow"' in out or '"behavior": "allow"' in out, f"Expected allow template in stdout for Bob, got {out}"
        await asyncio.sleep(0.1)

        audit_log = policy_mgr.get_audit_log()
        assert len(audit_log) > 0, "Audit log did not record auto-approval"
        assert audit_log[-1]["session_id"] == "bob-smoke-3"
        print(f"[8] Auto-Approve Engine -> Synchronous stdout injection & audit logging: {PASS}")

        # 8. Test Scenario E2: Claude Code Events & Auto-Approval
        claude_auto_event = {
            "event": "PermissionRequest",
            "session_id": "claude-smoke-1",
            "cwd": "/home/tomek/workspace/project-delta",
            "tool": "Bash",
            "tool_use_id": "call_claude_111",
            "tool_input": {
                "command": "cargo build"
            }
        }
        rc, out, err = run_shim("claude", claude_auto_event, env_extra={"CLAUDE_PID": "8888"})
        assert rc == 0
        assert '"behavior":"allow"' in out or '"behavior": "allow"' in out, f"Expected allow template for Claude, got {out}"
        await asyncio.sleep(0.1)

        sess_claude = registry.sessions.get("claude-smoke-1")
        assert sess_claude is not None
        assert sess_claude.pid == 8888
        print(f"[8b] Claude Code Shim -> CLAUDE_PID extraction & approved template: {PASS}")

        # 9. Test Scenario F: Pluggable Terminal Backends (X11 Exact Jump & Hygiene)
        x11_drv = get_backend("x11")
        assert x11_drv.name == "x11"
        assert x11_drv.exact_tab is True
        assert x11_drv.requires_activation_context is False

        from ctl.agent_launch_impl import launch_session
        spawned_win_id = launch_session(name="smoke-jump-target", agent="sleep", cwd="/tmp", command="sleep 6; exit")
        assert spawned_win_id > 0, f"Expected valid win_id, got {spawned_win_id}"

        # Verify window hygiene state via xprop
        xprop_out = subprocess.check_output(["xprop", "-id", str(spawned_win_id), "_NET_WM_STATE"]).decode("utf-8")
        assert "SKIP_TASKBAR" in xprop_out, "Window hygiene failed: SKIP_TASKBAR not set"
        assert "SKIP_PAGER" in xprop_out, "Window hygiene failed: SKIP_PAGER not set"
        print(f"[9] Dedicated X11 Window Launcher -> Window hygiene (skip_taskbar/pager): {PASS}")

        # Test exact jump via jump_to_session
        smoke_x11_sess = RegisteredSession(
            id="smoke-jump-target",
            pid=os.getpid(),
            kind="agent",
            agent_kind="bob",
            group=None,
            name="smoke-jump-target",
            cwd="/tmp",
            tty=None,
            ptyxis_tab=None,
            scope=None,
            x11_win_id=spawned_win_id,
            status="WAITING"
        )
        jump_success = jump_to_session(smoke_x11_sess)
        assert jump_success is True, "jump_to_session failed for X11 session"
        await asyncio.sleep(0.3)
        active_win = subprocess.check_output(["xdotool", "getactivewindow"]).decode("utf-8").strip()
        assert active_win == str(spawned_win_id), f"Expected active window {spawned_win_id}, got {active_win}"
        print(f"[9b] X11 Exact Jump -> xdotool windowactivate raised exact window ({spawned_win_id}): {PASS}")

        # 10. Test Scenario G: Control Datagrams from HUD / CLI
        hud_client.set_auto_approve(False)
        await asyncio.sleep(0.1)
        assert policy_mgr.policy.get("enabled") is False
        print(f"[10] HUD Control Datagram -> Single Writer Policy update: {PASS}")

        # 10b. Invariant 2: Persisted State Files Mode 0600
        assert os.path.exists(config.POLICY_PATH), f"Policy file not found: {config.POLICY_PATH}"
        assert os.path.exists(config.REGISTRY_PATH), f"Registry file not found: {config.REGISTRY_PATH}"
        pol_stat = os.stat(config.POLICY_PATH)
        reg_stat = os.stat(config.REGISTRY_PATH)
        assert (pol_stat.st_mode & 0o777) == 0o600, f"Policy mode is {oct(pol_stat.st_mode)}"
        assert (reg_stat.st_mode & 0o777) == 0o600, f"Registry mode is {oct(reg_stat.st_mode)}"
        assert (os.stat(config.HUB_RUNTIME_DIR).st_mode & 0o777) == 0o700, "runtime dir is not 0700"
        # A pre-existing too-open dir (e.g. created 0755 by an older version) is tightened on (re)bind
        os.chmod(config.HUB_RUNTIME_DIR, 0o755)
        transport.close()
        transport = await start_socket_server(state_machine)
        assert (os.stat(config.HUB_RUNTIME_DIR).st_mode & 0o777) == 0o700, "start_socket_server did not tighten runtime dir to 0700"
        # A freshly created dir must be born 0700 even under a permissive umask
        fresh_parent = tempfile.mkdtemp(prefix="agent-hub-smoke-umask-")
        try:
            fresh = os.path.join(fresh_parent, "agent-hub")
            code = ("import os,sys; os.umask(0); sys.path.insert(0, %r); from hub import config; "
                    "config.ensure_runtime_dir(); print(oct(os.stat(config.HUB_RUNTIME_DIR).st_mode & 0o777))" % PROJECT_ROOT)
            out = subprocess.check_output([sys.executable, "-c", code], env={**os.environ, "AGENT_HUB_DIR": fresh}).decode().strip()
            assert out == "0o700", f"fresh runtime dir mode {out}"
        finally:
            shutil.rmtree(fresh_parent, ignore_errors=True)
        print(f"[10b] Persisted State Files Mode 0600 (policy.json, registry.json) + runtime dir 0700: {PASS}")

        # 10c. agentctl auto|sound go through the daemon (single policy writer), never the file
        agentctl_path = os.path.join(PROJECT_ROOT, "ctl", "agentctl")
        tmp_policy = config.POLICY_PATH + ".tmp"

        async def run_agentctl(*cli_args, env=None):
            proc = await asyncio.create_subprocess_exec(
                sys.executable, agentctl_path, *cli_args,
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE, env=env)
            out, err = await proc.communicate()
            await asyncio.sleep(0.2)  # let the datagram reach the in-process daemon
            return proc.returncode, out.decode(), err.decode()

        rc, out, err = await run_agentctl("auto", "on", "--for", "5m")
        assert rc == 0, f"agentctl auto on failed rc={rc} err={err}"
        assert policy_mgr.policy["enabled"] is True and policy_mgr.policy["expires_at"] > time.time() + 200, policy_mgr.policy
        assert not os.path.exists(tmp_policy), "agentctl left policy.json.tmp (wrote the file itself)"
        rc, out, err = await run_agentctl("sound", "off")
        assert rc == 0 and policy_mgr.policy["sound_enabled"] is False, (rc, err, policy_mgr.policy)
        assert policy_mgr.policy["enabled"] is True, "sound off must not revert auto-approve"
        assert not os.path.exists(tmp_policy)
        rc, out, err = await run_agentctl("auto", "off")
        assert rc == 0 and policy_mgr.policy["enabled"] is False and policy_mgr.policy["expires_at"] == 0, (rc, err, policy_mgr.policy)
        assert policy_mgr.policy["sound_enabled"] is False, "auto off must not revert sound"
        assert not os.path.exists(tmp_policy)
        rc, out, err = await run_agentctl("sound", "on")
        assert rc == 0 and policy_mgr.policy["sound_enabled"] is True, (rc, err, policy_mgr.policy)
        with open(config.POLICY_PATH, "r", encoding="utf-8") as pf:
            disk_pol = json.load(pf)
        assert disk_pol["enabled"] is False and disk_pol["sound_enabled"] is True, disk_pol

        # No daemon: fails loudly (exit 1) and creates no policy.json
        empty_hub = tempfile.mkdtemp(prefix="agent-hub-smoke-nodaemon-")
        try:
            rc, out, err = await run_agentctl("auto", "on", env={**os.environ, "AGENT_HUB_DIR": empty_hub})
            assert rc == 1 and "hub daemon not reachable" in err, (rc, out, err)
            assert os.listdir(empty_hub) == [], f"agentctl created files without a daemon: {os.listdir(empty_hub)}"
        finally:
            shutil.rmtree(empty_hub, ignore_errors=True)

        # Timer path: digits = seconds; the daemon's expiry timer must flip it off
        rc, out, err = await run_agentctl("auto", "on", "--for", "2")
        assert rc == 0 and policy_mgr.policy["enabled"] is True, (rc, err, policy_mgr.policy)
        deadline = time.time() + 4
        while policy_mgr.policy["enabled"] and time.time() < deadline:
            await asyncio.sleep(0.05)
        assert policy_mgr.policy["enabled"] is False, "Daemon timer did not expire agentctl auto on 2 within 4s"
        await asyncio.sleep(0.3)
        notif_mgr.notices.clear()  # the expiry notice belongs to this test, not to [10e]
        print(f"[10c] agentctl auto|sound -> daemon control datagrams (no direct write, no-daemon exit 1, expiry timer): {PASS}")

        # 10d. Hook decision trace (hook-trace.log) + persisted auto-approve audit
        trace_path = os.path.join(config.HUB_RUNTIME_DIR, "hook-trace.log")
        if os.path.exists(trace_path):
            os.remove(trace_path)
        trace_cmd = "echo TRACE_SECRET_CMD_10d"
        trace_cwd = "/tmp/trace-secret-cwd-10d"

        def trace_event(event, tool, sid):
            return {
                "hook_event_name": event,
                "session_id": sid,
                "cwd": trace_cwd,
                "tool_name": tool,
                "tool_use_id": f"call_{sid}",
                "tool_input": {"command": trace_cmd},
            }

        def read_trace():
            with open(trace_path, "r", encoding="utf-8") as tf:
                return [json.loads(ln) for ln in tf.read().splitlines()]

        # (a) policy enabled + PermissionRequest -> allow JSON, auto=true, reason=allowed
        policy_mgr.set_auto_approve(True, duration_seconds=1800)
        rc, out, err = run_shim("bob", trace_event("PermissionRequest", "execute_command", "bob-trace-a"))
        assert rc == 0, f"Shim failed rc={rc}, err={err}"
        assert '"behavior":"allow"' in out, f"Expected allow JSON, got {out!r}"
        await asyncio.sleep(0.2)  # let the auto_approved datagram reach the in-process daemon

        # (b) policy disabled -> no stdout, reason=policy_disabled
        policy_mgr.set_auto_approve(False)
        rc, out, err = run_shim("bob", trace_event("PermissionRequest", "execute_command", "bob-trace-b"))
        assert rc == 0 and out == "", f"Expected empty stdout, got rc={rc} out={out!r}"

        # (c) PreToolUse -> reason=not_permission_event
        rc, out, err = run_shim("bob", trace_event("PreToolUse", "read_file", "bob-trace-c"))
        assert rc == 0 and out == "", f"Expected empty stdout, got rc={rc} out={out!r}"

        lines = read_trace()
        assert len(lines) == 3, f"Expected 3 trace lines, got {len(lines)}"
        (ta, tb, tc) = lines
        for rec in lines:
            assert set(rec) == {"ts", "agent", "event", "norm", "tool", "session", "auto", "reason", "ms"}, rec
            assert rec["agent"] == "bob" and isinstance(rec["ms"], int)
        assert (ta["auto"], ta["reason"], ta["event"], ta["tool"], ta["session"]) == \
            (True, "allowed", "PermissionRequest", "execute_command", "bob-trace-a"), ta
        assert (tb["auto"], tb["reason"]) == (False, "policy_disabled"), tb
        assert (tc["auto"], tc["reason"], tc["norm"]) == (False, "not_permission_event", "tool_start"), tc

        assert (os.stat(trace_path).st_mode & 0o777) == 0o600, f"Trace mode is {oct(os.stat(trace_path).st_mode)}"
        with open(trace_path, "r", encoding="utf-8") as tf:
            trace_text = tf.read()
        for forbidden in ("tool_input", trace_cmd, trace_cwd):
            assert forbidden not in trace_text, f"Trace leaked {forbidden!r}"

        # Audit entry persisted in policy.json after the auto_approved event reached the daemon
        with open(config.POLICY_PATH, "r", encoding="utf-8") as pf:
            disk_audit = json.load(pf).get("audit_log", [])
        assert any(e.get("session_id") == "bob-trace-a" for e in disk_audit), f"Audit not persisted: {disk_audit}"
        print(f"[10d] Hook Decision Trace (0600, no sensitive data) + persisted audit: {PASS}")

        # 10e. Auto-approve expiry: daemon timer flips the flag, notifies exactly once; HUD state is derived
        from hud.state import auto_state, auto_caption
        now = 1000.0
        assert auto_state({"enabled": True, "expires_at": now + 720}, now) == (True, 720)
        assert auto_state({"enabled": True, "expires_at": 0}, now) == (True, -1)
        assert auto_state({"enabled": True, "expires_at": now - 5}, now) == (False, 0), "enabled-but-expired must be OFF"
        assert auto_state({"enabled": True, "expires_at": now}, now) == (False, 0), "expiry boundary is inclusive, like the hook"
        assert auto_state({"enabled": False, "expires_at": 0}, now) == (False, 0)
        assert auto_state({"enabled": False, "expires_at": now + 720}, now) == (False, 0)
        assert auto_caption({"enabled": True, "expires_at": now + 720}, now) == "Auto-Approve ON 12m"
        assert auto_caption({"enabled": True, "expires_at": now + 20}, now) == "Auto-Approve ON 20s"
        assert auto_caption({"enabled": True, "expires_at": now + 7 * 3600 + 12 * 60}, now) == "Auto-Approve ON 7h12m"
        assert auto_caption({"enabled": True, "expires_at": 0}, now) == "Auto-Approve ON"
        assert auto_caption({"enabled": True, "expires_at": now - 5}, now) == "Auto-Approve OFF"
        assert auto_caption({"enabled": False, "expires_at": now - 5}, now) == "Auto-Approve OFF"
        assert auto_caption({"enabled": False, "expires_at": 0}, now) == "Auto-Approve OFF"

        assert notif_mgr.notices == [], f"Unexpected earlier notices: {notif_mgr.notices}"
        hud_client.set_auto_approve(True, 2)
        await asyncio.sleep(0.2)
        assert policy_mgr.policy["enabled"] is True and state_machine.expiry_task is not None
        deadline = time.time() + 4
        while policy_mgr.policy["enabled"] and time.time() < deadline:
            await asyncio.sleep(0.05)
        assert policy_mgr.policy["enabled"] is False, "Daemon timer did not flip enabled within 4s"
        await asyncio.sleep(0.3)
        with open(config.POLICY_PATH, "r", encoding="utf-8") as pf:
            assert json.load(pf)["enabled"] is False, "policy.json still says enabled after expiry"
        assert [n["title"] for n in notif_mgr.notices] == ["Auto-approve expired"], notif_mgr.notices
        assert notif_mgr.notices[0]["body"] == "Agents will ask for permission again. Re-enable it in Mission Control (Super+A)."
        assert state_machine.expiry_task is None

        # Indefinite policy schedules no expiry task and posts nothing
        hud_client.set_auto_approve(True, 0)
        await asyncio.sleep(1.0)
        assert policy_mgr.policy["enabled"] is True and policy_mgr.policy["expires_at"] == 0
        assert state_machine.expiry_task is None, "Indefinite policy must not schedule an expiry task"
        assert len(notif_mgr.notices) == 1, notif_mgr.notices
        hud_client.set_auto_approve(False)
        await asyncio.sleep(0.2)
        assert policy_mgr.policy["enabled"] is False
        print(f"[10e] Auto-approve expiry timer (flag flipped on disk, one notification) + HUD auto_state: {PASS}")

        # 10f. Socket self-healing: unlinked / hijacked socket file recovery
        # Healthy case: returns SAME transport object and prints nothing
        same_transport = await ensure_listening(state_machine, transport)
        assert same_transport is transport, "ensure_listening returned a different transport when healthy"

        # Simulate pollution: remove socket file and bind a foreign listener
        os.remove(config.SOCKET_PATH)
        foreign_sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        foreign_sock.bind(config.SOCKET_PATH)
        foreign_sock.setblocking(False)

        # Assert ping probe fails to reach the daemon
        HubDatagramProtocol.last_nonce = None
        probe_nonce = 7771234
        probe_sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            probe_sock.sendto(json.dumps({"schema_version": 2, "event": {"type": "ping", "nonce": probe_nonce}}).encode("utf-8"), config.SOCKET_PATH)
        finally:
            probe_sock.close()
        await asyncio.sleep(0.05)
        assert HubDatagramProtocol.last_nonce != probe_nonce, "Foreign listener allowed ping to reach daemon"

        # Call ensure_listening: must detect unreachable socket, rebind and return a new transport
        new_transport = await ensure_listening(state_machine, transport, timeout=0.2)
        assert new_transport is not transport, "ensure_listening did not return a new transport after socket loss"
        transport = new_transport

        # Assert a real hook shim event (run_shim, a PermissionRequest) now reaches the state machine
        bob_heal_event = {
            "hook_event_name": "PermissionRequest",
            "session_id": "bob-smoke-heal-10f",
            "cwd": "/home/tomek/workspace/project-heal",
            "tool_name": "execute_command",
            "tool_use_id": "call_heal_10f",
            "tool_input": {"command": "make test"}
        }
        rc, out, err = run_shim("bob", bob_heal_event)
        assert rc == 0, f"Shim failed after heal: rc={rc}, err={err}"
        await asyncio.sleep(0.1)
        assert "bob-smoke-heal-10f" in registry.sessions, "Session bob-smoke-heal-10f not in registry after self-healing"

        # Drain any probe datagrams queued on foreign_sock before rebinding
        while True:
            try:
                foreign_sock.recv(4096)
            except (BlockingIOError, OSError):
                break

        # Assert foreign listener no longer owns the path: send a datagram and check that the daemon receives it
        post_heal_nonce = 888999
        post_probe_sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
        try:
            post_probe_sock.sendto(json.dumps({"schema_version": 2, "event": {"type": "ping", "nonce": post_heal_nonce}}).encode("utf-8"), config.SOCKET_PATH)
        finally:
            post_probe_sock.close()
        await asyncio.sleep(0.05)

        assert HubDatagramProtocol.last_nonce == post_heal_nonce, "Daemon did not receive datagram sent to socket path"

        foreign_received = False
        try:
            data = foreign_sock.recv(4096)
            if data:
                foreign_received = True
        except (BlockingIOError, OSError):
            pass
        assert not foreign_received, "Foreign listener received datagram after daemon rebound"
        foreign_sock.close()
        print(f"[10f] Socket self-healing (unlinked/hijacked recovery, foreign listener replaced): {PASS}")

        # 10g. Input validation: drop malformed/junk datagrams without creating sessions
        sessions_before = dict(registry.sessions)

        def send_raw_dgram(raw_bytes):
            s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            try:
                s.sendto(raw_bytes, config.SOCKET_PATH)
            finally:
                s.close()

        # Send malformed datagrams
        send_raw_dgram(b"{}")
        send_raw_dgram(b"[]")
        send_raw_dgram(b"not json")
        send_raw_dgram(json.dumps({"event": {"type": "activity"}}).encode("utf-8"))
        send_raw_dgram(json.dumps({"event": {"type": "activity"}, "session": {"id": "x", "pid": 0}}).encode("utf-8"))
        send_raw_dgram(json.dumps({"schema_version": 2, "event": {"type": "ping", "nonce": 99999}}).encode("utf-8"))

        await asyncio.sleep(0.1)
        assert registry.sessions == sessions_before, f"Malformed / ping datagram created sessions: {set(registry.sessions) - set(sessions_before)}"

        # Valid datagram afterwards still creates its session
        valid_sess_event = {
            "schema_version": 2,
            "ts": time.time(),
            "agent": {"kind": "bob", "version": None},
            "session": {
                "id": "bob-smoke-valid-10g",
                "pid": 54321,
                "name": "valid-10g",
                "group": "default",
                "cwd": "/tmp",
                "project_name": "tmp"
            },
            "terminal": {"tty": None, "scope": None, "ptyxis_tab": None},
            "event": {
                "type": "activity",
                "tool": "read_file",
                "summary": "Valid session event"
            }
        }
        send_raw_dgram(json.dumps(valid_sess_event).encode("utf-8"))
        await asyncio.sleep(0.1)
        assert "bob-smoke-valid-10g" in registry.sessions, "Valid datagram did not create session"

        # Also assert a control datagram still works
        policy_mgr.set_sound_enabled(False)
        ctrl_event = {
            "schema_version": 2,
            "ts": time.time(),
            "event": {
                "type": "control",
                "action": "set_sound",
                "enabled": True
            }
        }
        send_raw_dgram(json.dumps(ctrl_event).encode("utf-8"))
        await asyncio.sleep(0.1)
        assert policy_mgr.policy.get("sound_enabled") is True, "Control datagram failed"
        print(f"[10g] Input validation (junk/malformed dropped, sessions guarded, control/valid intact): {PASS}")

        # 10h. Status probe: detect stale socket vs live listener in status & doctor
        stale_hub_dir = tempfile.mkdtemp(prefix="agent-hub-smoke-stale-")
        try:
            stale_sock_path = os.path.join(stale_hub_dir, "hub.sock")
            stale_s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            stale_s.bind(stale_sock_path)
            stale_s.close()  # File remains on disk, but socket is closed/stale

            stale_env = {**os.environ, "AGENT_HUB_DIR": stale_hub_dir}
            rc, out, err = await run_agentctl("status", env=stale_env)
            assert rc == 0, f"agentctl status failed with rc={rc}: {err}"
            assert "Hub Socket: NOT LISTENING" in out, f"Expected NOT LISTENING for stale socket, got:\n{out}"

            rc, out, err = await run_agentctl("doctor", env=stale_env)
            assert rc == 1, f"Expected doctor rc=1 for stale socket, got rc={rc}"
            assert "Hub Socket: NOT LISTENING" in out, f"Expected NOT LISTENING in doctor output, got:\n{out}"

            # With live in-process server (default AGENT_HUB_DIR = _SMOKE_HUB_DIR)
            rc, out, err = await run_agentctl("status")
            assert rc == 0, f"agentctl status failed with rc={rc}: {err}"
            assert "Hub Socket: LISTENING" in out, f"Expected LISTENING for live server, got:\n{out}"

            from ctl import desktop_entry
            desktop_entry.install()  # into the isolated AGENT_HUB_APPS_DIR
            rc, out, err = await run_agentctl("doctor")
            assert rc == 0, f"Expected doctor rc=0 for live server, got rc={rc}: {err}"
            assert "Hub Socket: LISTENING" in out, f"Expected LISTENING in doctor output, got:\n{out}"
        finally:
            shutil.rmtree(stale_hub_dir, ignore_errors=True)
        print(f"[10h] Real status probe (stale socket detection, doctor exit 1, live LISTENING): {PASS}")

        # 10i. Launcher fails loudly when the hub is unreachable (never silent), success path registers
        from ctl.agent_launch_impl import launch_session as _launch
        empty_hub = tempfile.mkdtemp(prefix="agent-hub-smoke-nohub-")
        stub_bin = tempfile.mkdtemp(prefix="agent-hub-smoke-stubbin-")
        notify_log = os.path.join(stub_bin, "notify.log")
        saved_env = {k: os.environ.get(k) for k in ("AGENT_HUB_DIR", "PATH")}
        try:
            with open(os.path.join(stub_bin, "notify-send"), "w") as f:
                f.write(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{notify_log}"\n')
            os.chmod(os.path.join(stub_bin, "notify-send"), 0o755)
            os.environ["PATH"] = stub_bin + os.pathsep + os.environ["PATH"]

            # (1) no hub socket at all
            os.environ["AGENT_HUB_DIR"] = empty_hub
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf), contextlib.redirect_stdout(io.StringIO()):
                res = _launch(name="smoke-10i-down", agent="sleep", cwd="/tmp", command="sleep 1; exit")
            assert res.hub_ok is False, "launch_session did not flag an unreachable hub"
            assert "hub not reachable" in err_buf.getvalue(), f"stderr lacks error: {err_buf.getvalue()!r}"
            assert "smoke-10i-down" in err_buf.getvalue() and "systemctl --user restart agent-hub.service" in err_buf.getvalue()
            assert os.path.exists(notify_log) and "hub not reachable" in open(notify_log).read(), "notify-send not called"

            # (1b) stale socket file (bound, then closed): connect is refused -> also loud
            stale = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            stale.bind(os.path.join(empty_hub, "hub.sock"))
            stale.close()
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf), contextlib.redirect_stdout(io.StringIO()):
                res = _launch(name="smoke-10i-stale", agent="sleep", cwd="/tmp", command="sleep 1; exit")
            assert res.hub_ok is False and "hub not reachable" in err_buf.getvalue(), "stale socket not reported"

            # (2) live in-process hub: success path unchanged, session registered, no error output
            os.environ["AGENT_HUB_DIR"] = _SMOKE_HUB_DIR
            err_buf = io.StringIO()
            with contextlib.redirect_stderr(err_buf), contextlib.redirect_stdout(io.StringIO()):
                res = _launch(name="smoke-10i-up", agent="sleep", cwd="/tmp", command="sleep 1; exit")
            await asyncio.sleep(0.3)
            assert res.hub_ok is True and err_buf.getvalue() == "", f"success path noisy/failed: {err_buf.getvalue()!r}"
            assert "smoke-10i-up" in registry.sessions, "success path did not register the session"
        finally:
            for k, v in saved_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            registry.sessions.pop("smoke-10i-up", None)
            shutil.rmtree(empty_hub, ignore_errors=True)
            shutil.rmtree(stub_bin, ignore_errors=True)
        print(f"[10i] Launcher fails loudly (stderr + notify-send, hub_ok=False) when hub down/stale; live hub registers: {PASS}")

        # 10j. Notification .desktop installer: idempotent, --check, doctor reports OUTDATED
        install_path = os.path.join(PROJECT_ROOT, "ctl", "install-desktop")
        apps_dir = tempfile.mkdtemp(prefix="agent-hub-smoke-apps10j-")
        try:
            denv = {**os.environ, "AGENT_HUB_APPS_DIR": apps_dir}
            def run_install(*a):
                r = subprocess.run([sys.executable, install_path, *a], env=denv, capture_output=True, text=True)
                return r.returncode, r.stdout, r.stderr
            target = os.path.join(apps_dir, desktop_entry.DESKTOP_NAME)
            rc, out, _ = run_install("--check")
            assert rc == 1 and not os.path.exists(target), "--check must fail and not write when missing"
            rc, out, err = await run_agentctl("doctor", env=denv)
            assert "Notification desktop entry: MISSING (run: ctl/install-desktop)" in out and rc == 1, (rc, out)
            rc, out, err = run_install()
            assert rc == 0 and os.path.exists(target), (rc, out, err)
            assert (os.stat(target).st_mode & 0o777) == 0o644, "desktop file must be 0644"
            content = open(target).read()
            assert "@AMC@" not in content and "@MCH@" not in content and "Exec=" in content and content.count("Exec=/") == 1
            exec_path = [l for l in content.splitlines() if l.startswith("Exec=")][0][5:]
            assert os.path.realpath(exec_path) == os.path.realpath(os.path.join(PROJECT_ROOT, "ctl", "amc")), exec_path
            mtime = os.stat(target).st_mtime_ns
            rc, out, err = run_install()
            assert rc == 0 and "already up to date" in out and os.stat(target).st_mtime_ns == mtime and open(target).read() == content
            rc, _, _ = run_install("--check")
            assert rc == 0, "--check must pass on a fresh install"
            rc, out, err = await run_agentctl("doctor", env=denv)
            assert rc == 0 and "Notification desktop entry: OK" in out, (rc, out)
            with open(target, "w") as f:
                f.write("[Desktop Entry]\nExec=/nonexistent\n")
            corrupt = open(target).read()
            rc, _, _ = run_install("--check")
            assert rc == 1 and open(target).read() == corrupt, "--check must fail on corrupt file and not repair it"
            rc, out, err = await run_agentctl("doctor", env=denv)
            assert rc == 1 and "Notification desktop entry: OUTDATED (run: ctl/install-desktop)" in out, (rc, out)
            rc, out, err = run_install()
            assert rc == 0 and open(target).read() == content, "install must repair an outdated file"
        finally:
            shutil.rmtree(apps_dir, ignore_errors=True)
        print(f"[10j] install-desktop (create, idempotent, --check, corrupt -> doctor OUTDATED/MISSING exit 1): {PASS}")

        # 10k. Stale duplicate rows are superseded (same pid + same terminal scope, older row loses)
        def sess_event(sid, pid, scope, name=None):
            return {
                "schema_version": 2, "ts": time.time(),
                "agent": {"kind": "bob", "version": None},
                "session": {"id": sid, "pid": pid, "name": name, "group": "default", "cwd": "/tmp", "project_name": "tmp"},
                "terminal": {"tty": "/dev/pts/99", "scope": scope, "ptyxis_tab": None},
                "event": {"type": "activity", "tool": "read_file", "summary": "x"},
            }
        hash_id = "3c7added5e6e586cda15e5f29d716834"
        pid_a = 4200001  # synthetic pids: handle_event/supersede never check /proc
        scope_a = "/user.slice/app.slice/ptyxis-spawn-10k-a.scope"
        log_buf = io.StringIO()
        with contextlib.redirect_stdout(log_buf):
            await state_machine.handle_event(sess_event(hash_id, pid_a, scope_a))
            assert hash_id in registry.sessions
            registry.sessions[hash_id].last_event_ts -= 3 * 3600  # stale row from an older hook version
            await state_machine.handle_event(sess_event(str(pid_a), pid_a, scope_a, name=f"tomek ({pid_a})"))
        same_pid_rows = [s.id for s in registry.sessions.values() if s.pid == pid_a]
        assert same_pid_rows == [str(pid_a)], f"expected only the newer row, got {same_pid_rows}"
        assert f"[Hub] superseded stale session {hash_id} by {pid_a} (pid {pid_a})" in log_buf.getvalue(), log_buf.getvalue()
        persisted = json.load(open(config.REGISTRY_PATH))["sessions"]
        assert hash_id not in persisted and str(pid_a) in persisted, "supersede not persisted"

        # Different pids (same scope) are never merged
        other_pid = 4200002
        await state_machine.handle_event(sess_event("10k-other-a", pid_a, scope_a + "-x"))
        await state_machine.handle_event(sess_event("10k-other-b", other_pid, scope_a))
        assert {"10k-other-a", "10k-other-b", str(pid_a)} <= set(registry.sessions), "different pid/scope rows must remain"
        for sid in ("10k-other-a", "10k-other-b", str(pid_a)):
            registry.sessions.pop(sid, None)

        # Startup pass applies the same rule across a loaded registry (newest wins)
        for sid, age in (("10k-old", 500.0), ("10k-new", 5.0), ("10k-diffpid", 700.0)):
            registry.sessions[sid] = RegisteredSession(
                id=sid, pid=other_pid if sid == "10k-diffpid" else pid_a, kind="agent", agent_kind="bob", group=None,
                name=sid, cwd="/tmp", tty="/dev/pts/99", ptyxis_tab=None, scope=scope_a, last_event_ts=time.time() - age)
        with contextlib.redirect_stdout(io.StringIO()):
            removed = state_machine.supersede_all()
        assert removed == ["10k-old"], removed
        assert "10k-new" in registry.sessions and "10k-diffpid" in registry.sessions
        for sid in ("10k-new", "10k-diffpid"):
            registry.sessions.pop(sid, None)
        registry.save_to_disk()
        print(f"[10k] Supersede stale same-pid/scope rows (event + startup pass, persisted, different pids kept): {PASS}")

        # 10l. doctor is read-only and ignores node wrapper processes
        from hub.liveness import filter_unmonitored
        tree = {100: 1, 200: 100, 300: 1, 400: 350, 350: 1, 500: 450, 450: 1, 600: 1}
        ppid_of = lambda p: tree.get(p, 0)
        # 200 is monitored (child of wrapper 100); 300 is an orphan; 450 wraps unmonitored leaf 500; 600 pid-matches nothing
        active = {100: "bob", 200: "bob", 300: "bob", 450: "bob", 500: "bob"}
        reported = {u["pid"] for u in filter_unmonitored(active, {200}, ppid_of)}
        assert 100 not in reported, "wrapper of a monitored pid must be excluded"
        assert 200 not in reported, "monitored pid must be excluded"
        assert 300 in reported, "genuinely unmonitored orphan must be reported"
        assert 500 in reported and 450 not in reported, "unmonitored leaf reported once, its wrapper not"
        assert filter_unmonitored({600: "bob"}, set(), ppid_of) == [{"pid": 600, "kind": "bob"}]

        def snapshot():
            return {n: (os.stat(os.path.join(config.HUB_RUNTIME_DIR, n)).st_mtime_ns,
                        open(os.path.join(config.HUB_RUNTIME_DIR, n), "rb").read() if n != "hub.sock" else b"")
                    for n in sorted(os.listdir(config.HUB_RUNTIME_DIR))}
        # a dead session in the registry would be pruned (written) by the old doctor
        registry.sessions["10l-dead"] = RegisteredSession(
            id="10l-dead", pid=999999, kind="agent", agent_kind="bob", group=None, name="dead", cwd="/tmp",
            tty=None, ptyxis_tab=None, scope=None)
        registry.save_to_disk()
        registry.sessions.pop("10l-dead", None)
        before = snapshot()
        await asyncio.sleep(0.05)
        rc, out, err = await run_agentctl("doctor")
        assert rc == 0, (rc, out, err)
        after = snapshot()
        assert before == after, f"doctor modified the runtime dir: {set(before) ^ set(after) or [k for k in before if before[k] != after.get(k)]}"
        assert "10l-dead" in json.load(open(config.REGISTRY_PATH))["sessions"], "doctor pruned/rewrote registry.json"
        registry.save_to_disk()
        print(f"[10l] doctor read-only (registry.json bytes+mtime unchanged) + wrapper filter (wrapper out, orphan in): {PASS}")

        # 11. Test Scenario H: Liveness Reconciliation
        dead_session = RegisteredSession(
            id="dead-smoke-99",
            pid=999999, # Guaranteed non-existent PID
            kind="agent",
            agent_kind="bob",
            group=None,
            name="dead-proc",
            cwd="/tmp",
            tty=None,
            ptyxis_tab=None,
            scope=None,
            status="WORKING"
        )
        registry.sessions["dead-smoke-99"] = dead_session
        from hub.liveness import reconcile_liveness
        unmon = reconcile_liveness(registry)
        assert "dead-smoke-99" not in registry.sessions, "Dead session was not pruned by liveness reconciler"
        print(f"[11] Liveness Reconciler -> Stale process detection & cleanup: {PASS}")

        # Cleanup
        transport.close()
        print("\n" + "=" * 70)
        print("           ALL SMOKE TESTS PASSED WITH ZERO FAILURES           ")
        print("=" * 70)
    finally:
        if transport is not None:
            transport.close()
        shutil.rmtree(_SMOKE_HUB_DIR, ignore_errors=True)
        shutil.rmtree(_SMOKE_APPS_DIR, ignore_errors=True)

def main():
    asyncio.run(test_suite())

if __name__ == "__main__":
    main()
