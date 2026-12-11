# -*- coding: utf-8 -*-
"""Agent Attention Hub — tab calibration: learn which real Ptyxis tab a session lives in.

DELIBERATE, NARROW EXCEPTION to the "no TTY writes" posture (DECISIONS D6; INV-4 guards the JUMP path and this
module is deliberately NOT part of it). Gated by config.TTY_CALIBRATION.

Mechanism (research/04-ptyxis-tab-identity.md P3): writing the VTE termprops `vte.shell.preexec` and, >=250 ms
later, `vte.shell.precmd` to a tab's pty makes Ptyxis believe a command ran in that tab. If its window is not
active Ptyxis posts "Command completed" with the tab's REAL uuid, which hub/tab_harvest.py sees. The bytes go to the
terminal's OUTPUT side (same as the program printing them); nothing is injected as keyboard input.

Safety: one attempt at a time; only /dev/pts/N owned by us whose owner process still has it as fd 0; non-blocking
open/write (never stalls); precmd is always sent after preexec; attribution only when exactly one uuid arrives
in the short window after our forged precmd (0 = window was focused, >1 = ambiguous: discard).
"""
import asyncio
import os
import re
import stat
import time
from typing import Callable, Dict, Optional, Set

from . import config
from .registry import SessionRegistry

PREEXEC = b"\x1b]666;vte.shell.preexec!\x1b\\"
PRECMD = b"\x1b]666;vte.shell.precmd!\x1b\\"
_TTY_RE = re.compile(r"^/dev/pts/[0-9]+$")


def check_tty(tty, pid) -> Optional[str]:
    """None if `tty` may be written for the process `pid`, else a short reason."""
    if not isinstance(tty, str) or not _TTY_RE.match(tty):
        return "no usable tty path"
    try:
        st = os.stat(tty)
    except OSError:
        return "tty gone"
    if not stat.S_ISCHR(st.st_mode) or st.st_uid != os.getuid():
        return "tty not ours"
    try:
        if os.readlink(f"/proc/{int(pid)}/fd/0") != tty:
            return "process no longer owns that tty"
    except (OSError, ValueError, TypeError):
        return "process gone"
    return None


async def fire(tty: str, pid: int, before_precmd: Callable[[], None]) -> Optional[str]:
    """Forge preexec, wait, forge precmd. Returns None on success or a short failure reason."""
    why = check_tty(tty, pid)
    if why:
        return why
    try:
        fd = os.open(tty, os.O_WRONLY | os.O_NOCTTY | os.O_NONBLOCK)
    except OSError as e:
        return f"open failed ({type(e).__name__})"
    try:
        try:
            os.write(fd, PREEXEC)
        except OSError as e:
            return f"write failed ({type(e).__name__})"
        err = None
        try:
            await asyncio.sleep(config.CALIB_PREEXEC_DELAY_SECONDS)
        except asyncio.CancelledError:
            err = "cancelled"
        before_precmd()
        try:
            os.write(fd, PRECMD)  # always close the forged "command", even after cancel
        except OSError as e:
            return f"precmd write failed ({type(e).__name__})"
        if err:
            raise asyncio.CancelledError()
        return None
    finally:
        os.close(fd)


class Calibrator:
    def __init__(self, registry: SessionRegistry):
        self.registry = registry
        self.lock = asyncio.Lock()
        self.collecting: Optional[Set[str]] = None   # uuids seen in the attribution window
        self.chains: Set[str] = set()                # sessions with a retry chain in flight

    def on_tab(self, uuid: str, ts: float):
        if self.collecting is not None:
            self.collecting.add(uuid)

    def request(self, session) -> None:
        """Called when a session waits / finishes a turn (user maybe away). Never blocks the caller.

        Ptyxis only announces a tab while its window is NOT active, so a single attempt made while the user is
        watching yields nothing. Retry every CALIB_RETRY_SECONDS (up to CALIB_MAX_ATTEMPTS) while the session
        stays non-WORKING; the first attempt after the user switches away succeeds.
        """
        if not config.TTY_CALIBRATION or session.ptyxis_tab or not session.tty or session.id in self.chains:
            return
        try:
            task = asyncio.get_running_loop().create_task(self._chain(session.id))
        except RuntimeError:
            return
        self.chains.add(session.id)
        task.add_done_callback(lambda _t, sid=session.id: self.chains.discard(sid))

    async def _chain(self, session_id: str):
        for n in range(config.CALIB_MAX_ATTEMPTS):
            s = self.registry.sessions.get(session_id)
            if not s or s.ptyxis_tab or not s.tty or s.status == "WORKING":
                return
            if await self._attempt(s) != "none":
                return
            await asyncio.sleep(config.CALIB_RETRY_SECONDS)
        print(f"[Calibrate] {session_id}: gave up after {config.CALIB_MAX_ATTEMPTS} attempts", flush=True)

    async def _attempt(self, s) -> str:
        """One serialised attempt. Returns 'done' (identified), 'none' (nothing announced: retry), or 'stop'."""
        session_id = s.id
        async with self.lock:                      # one session at a time
            seen: Set[str] = set()

            def open_window():
                self.collecting = seen

            try:
                why = await fire(s.tty, s.pid, open_window)
                if why:
                    print(f"[Calibrate] {s.name}: skipped ({why})", flush=True)
                    return "stop"
                await asyncio.sleep(config.CALIB_WINDOW_SECONDS)
            finally:
                self.collecting = None
            if len(seen) == 1:
                s = self.registry.sessions.get(session_id)
                if s:
                    s.ptyxis_tab = next(iter(seen))
                    self.registry.save_to_disk()
                    print(f"[Calibrate] {s.name}: tab identified ({s.ptyxis_tab[:8]})", flush=True)
                return "done"
            if len(seen) > 1:
                print(f"[Calibrate] {s.name}: {len(seen)} tabs announced at once; ambiguous, discarded", flush=True)
            return "none"
