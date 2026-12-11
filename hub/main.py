# -*- coding: utf-8 -*-
"""Agent Attention Hub — Daemon Main Entry Point.

Initializes daemon subsystems, compiles TOML cache, and runs async event loop.
"""
import os
import sys

# Ensure project root is in sys.path
PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

import signal
import asyncio
from hub import config
from hub import toml_cache
from hub.registry import SessionRegistry
from hub.policy import PolicyManager
from hub.sinks import notifications, tray
from hub.state_machine import StateMachine
from hub.socket_server import start_socket_server, ensure_listening
from hub.liveness import reconcile_liveness
from hub.jump import jump_to_session
from hub.tab_harvest import TabHarvester
from hub.calibrate import Calibrator

try:
    import gi
    gi.require_version("GLib", "2.0")
    from gi.repository import GLib
except Exception:
    pass

class HubDaemon:
    def __init__(self):
        self.registry = SessionRegistry()
        self.policy_mgr = PolicyManager()
        self.notif_mgr = notifications.NotificationManager(on_jump=self.handle_jump)
        self.tray_mgr = tray.TrayManager(
            on_jump=lambda sid: self.handle_jump(sid, None),
            on_toggle_auto=self.handle_toggle_auto,
            on_toggle_sound=self.handle_toggle_sound
        )
        self.agents_cache = toml_cache.compile_agents_cache()
        self.state_machine = StateMachine(
            registry=self.registry,
            policy_mgr=self.policy_mgr,
            notif_mgr=self.notif_mgr,
            tray_mgr=self.tray_mgr,
            agents_cache=self.agents_cache
        )
        self.tab_harvester = TabHarvester()
        self.calibrator = Calibrator(self.registry)
        self.tab_harvester.on_tab = self.calibrator.on_tab
        self.state_machine.calibrator = self.calibrator
        self.transport = None
        self.running = True

    def handle_jump(self, session_id: str, activation_token: str = None):
        session = self.registry.sessions.get(session_id)
        if not session:
            print(f"[Hub] Jump: session {session_id} not found in registry")
            return
        jump_to_session(session, activation_token=activation_token)

    def handle_toggle_auto(self, enabled: bool):
        duration = config.AUTO_APPROVE_DEFAULT_SECONDS if enabled else 0
        self.policy_mgr.set_auto_approve(enabled, duration_seconds=duration)
        self.state_machine._refresh_ui()

    def handle_toggle_sound(self, enabled: bool):
        self.policy_mgr.set_sound_enabled(enabled)
        self.state_machine._refresh_ui()

    async def liveness_loop(self):
        while self.running:
            try:
                unmonitored = reconcile_liveness(self.registry)
                self.state_machine._refresh_ui()
                self.registry.save_to_disk()
            except Exception as e:
                print(f"[Hub] Error in liveness loop: {e}")
            await asyncio.sleep(config.PROCESS_SCAN_INTERVAL_SECONDS)

    async def socket_watchdog_loop(self):
        while self.running:
            await asyncio.sleep(config.SOCKET_CHECK_INTERVAL_SECONDS)
            if not self.running:
                break
            try:
                self.transport = await ensure_listening(self.state_machine, self.transport)
            except Exception as e:
                print(f"[Hub] Error in socket watchdog loop: {e}")

    async def glib_iteration_loop(self):
        """Pumps GLib main context inside asyncio loop to support AppIndicator / Gio."""
        ctx = GLib.MainContext.default()
        while self.running:
            try:
                while ctx.pending():
                    ctx.iteration(False)
            except Exception:
                pass
            await asyncio.sleep(0.05)

    async def run(self):
        print("[Hub] Starting Agent Attention Hub Daemon...")
        self.registry.load_from_disk()
        if self.state_machine.supersede_all():
            self.registry.save_to_disk()
        self.state_machine.reschedule_policy_expiry()  # already-expired policy fires (and notifies) immediately
        self.transport = await start_socket_server(self.state_machine)
        for s in list(self.registry.sessions.values()):  # sessions that are already idle never emit another event
            if s.status != "WORKING":
                self.calibrator.request(s)
        self.state_machine._refresh_ui()

        liveness_task = asyncio.create_task(self.liveness_loop())
        glib_task = asyncio.create_task(self.glib_iteration_loop())
        watchdog_task = asyncio.create_task(self.socket_watchdog_loop())
        tabs_task = asyncio.create_task(self.tab_harvester.run())

        stop_event = asyncio.Event()
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            try:
                loop.add_signal_handler(sig, stop_event.set)
            except NotImplementedError:
                pass

        await stop_event.wait()
        print("[Hub] Shutting down...")
        self.running = False
        liveness_task.cancel()
        glib_task.cancel()
        watchdog_task.cancel()
        await self.tab_harvester.stop()
        tabs_task.cancel()
        self.registry.save_to_disk()   # a restart must never lose what was learned since the last periodic save
        if self.transport is not None:
            self.transport.close()
        if os.path.exists(config.SOCKET_PATH):
            try: os.remove(config.SOCKET_PATH)
            except OSError: pass

def main():
    daemon = HubDaemon()
    try:
        asyncio.run(daemon.run())
    except (KeyboardInterrupt, SystemExit):
        pass

if __name__ == "__main__":
    main()
