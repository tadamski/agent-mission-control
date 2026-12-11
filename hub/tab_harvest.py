# -*- coding: utf-8 -*-
"""Agent Attention Hub — harvest real Ptyxis tab UUIDs (DECISIONS D2).

Ptyxis calls org.gtk.Notifications.AddNotification when a shell command completes in a tab whose window is
unfocused. The notification id and `default-action-target` are the REAL tab uuid. We watch those calls with a
fixed-argv `dbus-monitor` and keep only the uuid and a timestamp. Notification title/body (the user's command
text) are never stored, logged or returned.

Why dbus-monitor and not a Gio connection: eavesdropping from Gio needs a second private connection plus
org.freedesktop.DBus.Monitoring.BecomeMonitor and a GVariant walker, i.e. more code than this parser, for no gain.
"""
import asyncio
import json
import os
import re
import time
from typing import Callable, Dict, Optional

from . import config
from .registry import is_tab_uuid

MONITOR_ARGV = ["stdbuf", "-oL", "dbus-monitor", "--session",
                "type='method_call',interface='org.gtk.Notifications',member='AddNotification'"]
MAX_TABS = 200

_STR_RE = re.compile(r'^   string "(.*)"$')                       # top-level string argument
_TARGET_KEY = 'string "default-action-target"'
_VARIANT_STR_RE = re.compile(r'^\s+variant\s+string "([^"]*)"$')


class AddNotificationParser:
    """Feed dbus-monitor lines one at a time; returns a tab uuid when a Ptyxis notification completes, else None."""

    def __init__(self):
        self._active = False
        self._args = []
        self._want_target = False
        self._target = None

    def _finish(self) -> Optional[str]:
        args, target = self._args, self._target
        self._active, self._args, self._want_target, self._target = False, [], False, None
        # Positional app id + notification id, and the action target must agree: lines injected through a
        # notification body cannot forge a uuid that differs from the id Ptyxis itself put in the first args.
        if len(args) >= 2 and args[0] == "org.gnome.Ptyxis" and target == args[1] and is_tab_uuid(target):
            return target
        return None

    def feed(self, line: str) -> Optional[str]:
        done = None
        if line.startswith(("method call", "method return", "signal", "error")):
            if self._active:
                done = self._finish()
            self._active = "member=AddNotification" in line and "interface=org.gtk.Notifications" in line
            return done
        if not self._active:
            return None
        if len(self._args) < 2:
            m = _STR_RE.match(line)
            if m:
                self._args.append(m.group(1))
            return None
        if self._want_target:
            m = _VARIANT_STR_RE.match(line)
            self._want_target = False
            if m:
                self._target = m.group(1)
                return self._finish()  # complete as soon as the target is seen; do not wait for the next message
        elif line.strip() == _TARGET_KEY and self._target is None:
            self._want_target = True
        return None

    def flush(self) -> Optional[str]:
        return self._finish() if self._active else None


class TabHarvester:
    def __init__(self, on_tab: Optional[Callable[[str, float], None]] = None):
        self.tabs: Dict[str, float] = {}      # uuid -> last seen (wall clock)
        self.on_tab = on_tab
        self.proc: Optional[asyncio.subprocess.Process] = None
        self.running = True
        self.path = os.path.join(config.HUB_RUNTIME_DIR, "tabs.json")

    def record(self, uuid: str, ts: Optional[float] = None):
        ts = ts or time.time()
        self.tabs[uuid] = ts
        for old in sorted(self.tabs, key=self.tabs.get)[:max(0, len(self.tabs) - MAX_TABS)]:
            del self.tabs[old]
        self._save()
        if self.on_tab:
            self.on_tab(uuid, ts)

    def _save(self):
        try:
            tmp = self.path + ".tmp"
            fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with open(fd, "w", encoding="utf-8") as f:
                json.dump({"tabs": self.tabs}, f)
            os.replace(tmp, self.path)
        except Exception as e:
            print(f"[Tabs] Error saving tabs.json: {type(e).__name__}")

    async def run(self):
        self._save()  # in-memory map starts empty on every daemon start; make the snapshot agree
        backoff = 1.0
        while self.running:
            started = time.monotonic()
            try:
                self.proc = await asyncio.create_subprocess_exec(
                    *MONITOR_ARGV, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL,
                    limit=1 << 20)
                print("[Tabs] dbus-monitor started", flush=True)
                parser = AddNotificationParser()
                while True:
                    raw = await self.proc.stdout.readline()
                    if not raw:
                        break
                    uuid = parser.feed(raw.decode("utf-8", errors="replace").rstrip("\n"))
                    if uuid:
                        self.record(uuid)
                tail = parser.flush()
                if tail:
                    self.record(tail)
                await self.proc.wait()
            except asyncio.CancelledError:
                await self.stop()
                raise
            except Exception as e:
                print(f"[Tabs] monitor error: {type(e).__name__}", flush=True)
            if not self.running:
                return
            backoff = 1.0 if time.monotonic() - started > 60 else min(backoff * 2, 30.0)
            print(f"[Tabs] dbus-monitor exited; restarting in {backoff:.0f}s", flush=True)
            await asyncio.sleep(backoff)

    async def stop(self):
        self.running = False
        proc = self.proc
        if proc and proc.returncode is None:
            try:
                proc.terminate()
                await asyncio.wait_for(proc.wait(), 2)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass
