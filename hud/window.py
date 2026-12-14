# -*- coding: utf-8 -*-
"""Agent Attention Hub — Mission Control HUD Window (GTK4 / Libadwaita).

Freeform 2D Spatial Canvas with draggable session cards, persistent coordinates,
live state styling, and 1-click native tab jumping.
"""
import os
import subprocess
import re
import json
import sys
import time
import math
import threading
from typing import Dict, Any, List, Optional, Set, Tuple

import gi
gi.require_version("Gtk", "4.0")
gi.require_version("Adw", "1")
gi.require_version("Gdk", "4.0")
from gi.repository import Gtk, Adw, Gdk, GLib, Pango

from hub import config as hub_config
from hub.backends import get_backend
from hub.registry import is_tab_uuid
from hub.registry import RegisteredSession
from .state import HudStateClient, auto_state, auto_caption
from .canvas_store import (CanvasStore, CARD_WIDTH, CARD_HEIGHT, CARD_MARGIN_X, CARD_MARGIN_Y,
                           rects_intersect, clamp_group_offset)
from .icons import create_agent_icon_widget
from .path_completion import find_matching_directories, recent_workspaces

DURATION_OPTIONS = [
    ("inf", 0, "Until disarmed"),
    ("15m", 15 * 60, "15 min"),
    ("30m", 30 * 60, "30 min"),
    ("1h", 60 * 60, "1 hour"),
    ("8h", 8 * 60 * 60, "8 hours"),
]
DEFAULT_DURATION_INDEX = next((i for i, d in enumerate(DURATION_OPTIONS) if d[1] == hub_config.AUTO_APPROVE_DEFAULT_SECONDS), 0)

JUMP_TOOLTIP = "🚀 Jump to Console Tab"
NO_JUMP_REASON = "Tab not identified yet: it is recognised after a command finishes in it while its window is in the background"


def _format_hook_event(ev: dict) -> str:
    """Formats raw hook-trace JSON datagram into clean human-readable activity text."""
    ts = ev.get("ts", 0)
    ts_str = time.strftime("%H:%M:%S", time.localtime(ts)) if ts else "--:--:--"
    event = ev.get("event") or ev.get("norm", "event")
    tool = ev.get("tool")
    auto = ev.get("auto", False)

    if event in ("PermissionRequest", "needs_permission"):
        res = f"[{ts_str}] ⚠️ Permission requested: {tool or 'action'}"
        if auto:
            res += " (Auto-approved ⚡)"
        return res
    elif event in ("PermissionResolved", "wait_resolved"):
        return f"[{ts_str}] ✅ Permission resolved: {tool or 'action'}"
    elif event in ("PreToolUse", "tool_start"):
        return f"[{ts_str}] ▶ Tool started: {tool or 'tool'}"
    elif event in ("PostToolUse", "tool_end"):
        return f"[{ts_str}] ✓ Tool completed: {tool or 'tool'}"
    elif event in ("UserPromptSubmit", "prompt_submit"):
        return f"[{ts_str}] 💬 Prompt submitted by user"
    elif event in ("Stop", "turn_done"):
        return f"[{ts_str}] 🏁 Turn completed (Waiting for user)"
    elif event in ("SessionStart", "session_start"):
        return f"[{ts_str}] 🚀 Session started"
    elif event in ("SessionEnd", "session_end"):
        return f"[{ts_str}] ⏹ Session ended"
    elif event in ("Notification", "agent_notification"):
        return f"[{ts_str}] 🔔 Notification: {tool or 'idle alert'}"
    else:
        return f"[{ts_str}] • {event}" + (f": {tool}" if tool else "")


_PID_TASK_PATH = os.path.join(os.path.dirname(hub_config.REGISTRY_PATH), "peek-tasks.json")


def _load_pid_tasks() -> Dict[str, str]:
    try:
        with open(_PID_TASK_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
        # drop pids that are no longer running
        return {p: t for p, t in data.items() if os.path.exists(f"/proc/{p}")}
    except Exception:
        return {}


def _save_pid_tasks(m: Dict[str, str]):
    try:
        tmp = _PID_TASK_PATH + ".tmp"
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with open(fd, "w", encoding="utf-8") as f:
            json.dump(m, f)
        os.replace(tmp, _PID_TASK_PATH)
    except Exception:
        pass


def _resolve_bob_task(cur, pid: int) -> Optional[str]:
    """Task for this Bob pid. A lock names the task only while a turn runs, so remember
    pid->task when seen and reuse it while the lock is released (idle)."""
    known = _load_pid_tasks()
    if pid:
        cur.execute("SELECT id FROM tasks WHERE locked_by LIKE ? ORDER BY updated_at DESC LIMIT 1", (f"%:{int(pid)}:%",))
        row = cur.fetchone()
        if row:
            if known.get(str(pid)) != row[0]:
                known[str(pid)] = row[0]
                _save_pid_tasks(known)
            return row[0]
        if str(pid) in known:
            return known[str(pid)]
    # Never seen: newest task that no other known/locked process owns
    claimed = {t for p, t in known.items() if p != str(pid)}
    cur.execute("SELECT id FROM tasks WHERE locked_by IS NULL OR locked_by = '' ORDER BY updated_at DESC LIMIT 20")
    for (tid,) in cur.fetchall():
        if tid not in claimed:
            return tid
    return None


def _fetch_live_conversation(agent_kind: str, cwd: str, name: str, pid: int = 0) -> List[str]:
    """Retrieves live user prompts, assistant thoughts, and active tools directly from agent storage."""
    kind_lower = (agent_kind or "").lower() + " " + (name or "").lower()
    sections = []

    # 1. IBM Bob (SQLite ~/.bob/db/bob.db)
    if "bob" in kind_lower:
        db_path = os.path.expanduser("~/.bob/db/bob.db")
        if os.path.exists(db_path):
            try:
                import sqlite3
                conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
                cur = conn.cursor()
                task_id = _resolve_bob_task(cur, pid)
                if task_id:
                    # Last User Prompt
                    cur.execute("SELECT data FROM messages WHERE task_id = ? AND role = 'user' ORDER BY created_at DESC LIMIT 1", (task_id,))
                    u_row = cur.fetchone()
                    if u_row:
                        try:
                            import json as _json
                            u_obj = _json.loads(u_row[0])
                            u_content = str(u_obj.get("content", "")).strip()
                            if u_content:
                                preview = u_content[:2500] + ("..." if len(u_content) > 2500 else "")
                                sections.append(f"💬 Latest User Prompt:\n  \"{preview}\"")
                        except Exception:
                            pass

                    # Last Assistant Turn / Tool Actions
                    cur.execute("SELECT data FROM messages WHERE task_id = ? AND role = 'assistant' ORDER BY created_at DESC LIMIT 1", (task_id,))
                    a_row = cur.fetchone()
                    if a_row:
                        try:
                            import json as _json
                            a_obj = _json.loads(a_row[0])
                            a_content = a_obj.get("content", "")
                            if isinstance(a_content, list):
                                a_content = "\n".join([p.get("text", "") for p in a_content if isinstance(p, dict) and p.get("type") == "text"]).strip()
                            elif isinstance(a_content, str):
                                a_content = a_content.strip()
                            
                            tcalls = [tc.get("function", {}).get("name") or tc.get("name", "tool") for tc in a_obj.get("toolCalls", [])]
                            if a_content:
                                a_prev = a_content[:2500] + ("..." if len(a_content) > 2500 else "")
                                sections.append(f"🤖 Latest Agent Reply:\n  \"{a_prev}\"")
                            if tcalls:
                                sections.append(f"⚙️ Active Tools: {', '.join(tcalls)}")
                        except Exception:
                            pass
            except Exception:
                pass

    # 2. Claude Code (JSONL ~/.claude/projects/)
    elif "claude" in kind_lower or "anthropic" in kind_lower:
        import glob
        projects_dir = os.path.expanduser("~/.claude/projects")
        # Claude names each project dir after its cwd with "/" and "." replaced by "-"
        proj_name = re.sub(r"[^A-Za-z0-9]", "-", cwd or "")
        if cwd and os.path.exists(projects_dir):
            jsonl_files = sorted(glob.glob(f"{projects_dir}/{proj_name}/*.jsonl"), key=os.path.getmtime, reverse=True)
            if jsonl_files:
                try:
                    import json as _json
                    last_user = ""
                    last_asst = ""
                    with open(jsonl_files[0], "r", encoding="utf-8", errors="replace") as f:
                        for line in f:
                            try:
                                obj = _json.loads(line)
                                t = obj.get("type")
                                msg = obj.get("message", {})
                                c = msg.get("content", "")
                                if isinstance(c, list):
                                    c = "\n".join([p.get("text", "") for p in c if isinstance(p, dict) and p.get("type") == "text"]).strip()
                                elif isinstance(c, str):
                                    c = c.strip()
                                if t == "user" and c:
                                    last_user = c
                                elif t == "assistant" and c:
                                    last_asst = c
                            except Exception:
                                pass
                    if last_user:
                        u_prev = last_user[:2500] + ("..." if len(last_user) > 2500 else "")
                        sections.append(f"💬 Latest User Prompt:\n  \"{u_prev}\"")
                    if last_asst:
                        a_prev = last_asst[:2500] + ("..." if len(last_asst) > 2500 else "")
                        sections.append(f"🤖 Latest Agent Reply:\n  \"{a_prev}\"")
                except Exception:
                    pass

    return sections


def _fetch_process_diagnostics(root_pid: int) -> dict:
    """Inspects active child processes, process tree, and dynamic cwd for a given PID."""
    if not root_pid or not os.path.exists(f"/proc/{root_pid}"):
        return {"alive": False, "cwd": None, "children": []}

    # 1. Dynamic CWD
    live_cwd = None
    try:
        live_cwd = os.readlink(f"/proc/{root_pid}/cwd")
    except Exception:
        pass

    # 2. Process Tree Inspection via ps
    try:
        out = subprocess.check_output(
            ["ps", "-eo", "pid,ppid,stat,%cpu,%mem,etime,args"],
            text=True,
            timeout=1.0,
            stderr=subprocess.DEVNULL
        )
    except Exception:
        return {"alive": True, "cwd": live_cwd, "children": []}

    lines = out.strip().splitlines()
    if not lines:
        return {"alive": True, "cwd": live_cwd, "children": []}

    pinfo = {}
    proc_map = {}
    for line in lines[1:]:
        parts = line.strip().split(None, 6)
        if len(parts) >= 7:
            p, pp, st, cpu, mem, et, args = parts
            try:
                pi, ppi = int(p), int(pp)
                cmdline = []
                try:
                    with open(f"/proc/{pi}/cmdline", "rb") as cf:
                        raw = cf.read()
                    cmdline = [a for a in raw.decode("utf-8", errors="replace").split("\0") if a]
                except Exception:
                    pass
                pinfo[pi] = {
                    "pid": pi,
                    "ppid": ppi,
                    "stat": st,
                    "cpu": cpu,
                    "mem": mem,
                    "etime": et,
                    "args": args,
                    "cmdline": cmdline or args.split()
                }
                proc_map.setdefault(ppi, []).append(pi)
            except ValueError:
                pass

    descendants = []

    def collect(p: int, depth: int = 0):
        for child_pid in proc_map.get(p, []):
            if child_pid in pinfo:
                item = dict(pinfo[child_pid])
                item["depth"] = depth
                descendants.append(item)
                collect(child_pid, depth + 1)

    collect(root_pid)
    return {"alive": True, "cwd": live_cwd, "children": descendants}


def _resolve_clean_command_display(raw_args: list[str]) -> tuple[str, str]:
    """Resolves clean short name and full command string from process arguments (handling wrappers like java/mvn, node/npm, python)."""
    if not raw_args:
        return ("Command", "Command")

    bin_name = os.path.basename(raw_args[0])

    # 1. Java launcher / wrapper detection (e.g. Maven, Gradle, Spring Boot)
    if bin_name.startswith("java"):
        i = 1
        main_class = ""
        app_args = []
        while i < len(raw_args):
            arg = raw_args[i]
            if arg in ("-cp", "-classpath", "--class-path", "-p", "--module-path"):
                i += 2
                continue
            if arg.startswith("-") and not arg.startswith("-jar"):
                i += 1
                continue
            if arg == "-jar" and i + 1 < len(raw_args):
                jar_name = os.path.basename(raw_args[i + 1])
                main_class = f"java -jar {jar_name}"
                app_args = raw_args[i + 2:]
                break
            main_class = arg
            app_args = raw_args[i + 1:]
            break

        if "plexus" in main_class or "Launcher" in main_class or "maven" in main_class.lower():
            goals = " ".join(app_args)
            full_cmd = f"mvn {goals}".strip()
            short_cmd = f"mvn {app_args[0]}" if app_args else "mvn"
            return (short_cmd, full_cmd)
        elif "gradle" in main_class.lower():
            tasks = " ".join(app_args)
            full_cmd = f"gradle {tasks}".strip()
            short_cmd = f"gradle {app_args[0]}" if app_args else "gradle"
            return (short_cmd, full_cmd)
        elif main_class:
            simple_class = main_class.split(".")[-1]
            rest = " ".join(app_args[:3])
            full_cmd = f"java {main_class} {' '.join(app_args)}".strip()
            short_cmd = f"java {simple_class} {rest}".strip()
            return (short_cmd, full_cmd)
        else:
            return ("java", " ".join(raw_args))

    # 2. Node / NPM / Yarn wrappers
    if bin_name in ("node", "nodejs"):
        if len(raw_args) > 1:
            script = raw_args[1]
            script_base = os.path.basename(script)
            if "npm-cli" in script_base or "npm" in script_base:
                full_cmd = "npm " + " ".join(raw_args[2:])
                short_cmd = "npm " + (raw_args[2] if len(raw_args) > 2 else "")
                return (short_cmd.strip(), full_cmd.strip())
            elif "yarn" in script_base:
                full_cmd = "yarn " + " ".join(raw_args[2:])
                short_cmd = "yarn " + (raw_args[2] if len(raw_args) > 2 else "")
                return (short_cmd.strip(), full_cmd.strip())
            else:
                full_cmd = f"node {script_base} {' '.join(raw_args[2:])}".strip()
                short_cmd = f"node {script_base}"
                return (short_cmd, full_cmd)

    # 3. Python wrappers
    if bin_name.startswith("python"):
        if len(raw_args) > 2 and raw_args[1] == "-m":
            full_cmd = f"{raw_args[2]} {' '.join(raw_args[3:])}".strip()
            short_cmd = raw_args[2]
            return (short_cmd, full_cmd)
        elif len(raw_args) > 1 and not raw_args[1].startswith("-"):
            script_base = os.path.basename(raw_args[1])
            full_cmd = f"{bin_name} {script_base} {' '.join(raw_args[2:])}".strip()
            short_cmd = f"{bin_name} {script_base}"
            return (short_cmd, full_cmd)

    # 4. Shell wrappers (e.g. bash /usr/bin/mvn clean install or sh ./build.sh)
    if bin_name in ("sh", "bash", "zsh", "dash"):
        if len(raw_args) > 1 and not raw_args[1].startswith("-"):
            script_base = os.path.basename(raw_args[1])
            full_cmd = f"{script_base} {' '.join(raw_args[2:])}".strip()
            short_cmd = f"{script_base} {raw_args[2]}" if len(raw_args) > 2 else script_base
            return (short_cmd, full_cmd)

    # 5. Standard command (cargo, git, make, docker, etc.)
    full_cmd = " ".join(raw_args)
    if len(raw_args) > 1 and not raw_args[1].startswith("-"):
        short_cmd = f"{bin_name} {raw_args[1]}"
    else:
        short_cmd = bin_name
    return (short_cmd, full_cmd)


def _fetch_terminal_screen_text(session_name: str, pid: int = 0) -> str:
    """Extracts live terminal screen content from Ptyxis/VTE via AT-SPI for the matching active tab."""
    try:
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi

        desktop = Atspi.get_desktop(0)
        s_lower = session_name.lower().strip()
        if not s_lower:
            return ""

        for i in range(desktop.get_child_count()):
            app = desktop.get_child_at_index(i)
            if not app or app.get_name().lower() != "ptyxis":
                continue

            for w in range(app.get_child_count()):
                win = app.get_child_at_index(w)
                if not win or win.get_role_name() != "frame":
                    continue
                win_title = (win.get_name() or "").lower().strip()

                # Strictly verify this window frame title matches session_name
                if not (s_lower == win_title or s_lower in win_title or win_title in s_lower):
                    continue

                def walk(obj):
                    if obj.get_role_name() == "terminal":
                        txt = obj.get_text_iface()
                        if txt:
                            cnt = txt.get_character_count()
                            if cnt > 0:
                                return Atspi.Text.get_text(txt, 0, cnt).strip()
                    for c in range(obj.get_child_count()):
                        ch = obj.get_child_at_index(c)
                        if ch:
                            res = walk(ch)
                            if res:
                                return res
                    return ""

                res = walk(win)
                if res:
                    return res
            break
    except Exception:
        pass
    return ""


def _close_ptyxis_tab_native(tab_name: str) -> bool:
    """Closes a tab in Ptyxis by triggering its native Close Tab button via AT-SPI."""
    try:
        import gi
        gi.require_version("Atspi", "2.0")
        from gi.repository import Atspi

        desktop = Atspi.get_desktop(0)
        t_lower = tab_name.lower().strip()

        for i in range(desktop.get_child_count()):
            app = desktop.get_child_at_index(i)
            if not app or app.get_name().lower() != "ptyxis":
                continue

            def walk(obj):
                role = obj.get_role_name()
                name = obj.get_name() or ""
                if role in ("page tab", "tab") or "tab" in role:
                    if t_lower in name.lower() or name.lower() in t_lower:
                        for c in range(obj.get_child_count()):
                            ch = obj.get_child_at_index(c)
                            if ch and "close" in (ch.get_name() or "").lower():
                                act = ch.get_action_iface()
                                if act and act.get_n_actions() > 0:
                                    Atspi.Action.do_action(act, 0)
                                    return True
                for c in range(obj.get_child_count()):
                    ch = obj.get_child_at_index(c)
                    if ch:
                        if walk(ch):
                            return True
                return False

            if walk(app):
                return True
            break
    except Exception:
        pass
    return False


def build_live_peek_content(sdata: dict) -> Tuple[str, str]:
    """Builds rich live terminal activity & process diagnostics for the HUD peek popover."""
    name = sdata.get("name") or sdata.get("id", "agent")
    raw_kind = sdata.get("agent_kind") or sdata.get("kind", "agent")
    agent_kind = raw_kind.upper()
    registered_cwd = sdata.get("cwd", "unknown")
    pid = sdata.get("pid", 0)
    status = sdata.get("status", "WORKING")
    tty = sdata.get("tty") or "pts"

    # Live process inspection
    diag = _fetch_process_diagnostics(pid)
    live_cwd = diag.get("cwd") or registered_cwd
    children = diag.get("children", [])

    is_shell = "manual" in raw_kind.lower() or "shell" in raw_kind.lower()

    # Dynamic header
    header = f"[{agent_kind}] {name}  ·  PID {pid}  ·  {tty}\n📁 {live_cwd}"

    body_lines = []

    # 1. Pending Permissions / Questions (Highest Priority)
    waits = sdata.get("outstanding_waits", {})
    if waits:
        body_lines.append("⚠️ PENDING USER APPROVAL:")
        for w_type, items in waits.items():
            for item in items:
                tool = item.get("tool_name") or w_type
                summary = item.get("summary", "")
                body_lines.append(f"  ▶ Tool: {tool}")
                if summary:
                    body_lines.append(f"    Args: {summary}")
        body_lines.append("")

    # 2. Live Content
    if is_shell:
        screen_text = _fetch_terminal_screen_text(name, pid)
        if screen_text:
            body_lines.append(screen_text)
        elif children:
            fg_cmd = children[0]
            raw_args = fg_cmd.get("cmdline") or fg_cmd.get("args", "").split()
            _, full_cmd = _resolve_clean_command_display(raw_args)

            body_lines.append(f"⚙️ Command: {full_cmd} (PID {fg_cmd['pid']})")
            body_lines.append(f"● Status: Running (CPU: {fg_cmd['cpu']}%, Elapsed: {fg_cmd['etime']})")
            body_lines.append(f"📁 Working Directory: {live_cwd}")
        else:
            body_lines.append("● Shell: Ready at prompt")
            body_lines.append(f"📁 Working Directory: {live_cwd}")
    else:
        conv_sections = _fetch_live_conversation(agent_kind, live_cwd, name, pid)
        if conv_sections:
            for sec in conv_sections:
                body_lines.append(sec)
        else:
            screen_text = _fetch_terminal_screen_text(name, pid)
            if screen_text:
                body_lines.append(screen_text)
            else:
                body_lines.append(f"● Agent Status: {status}")

    return header, "\n".join(body_lines).strip()


class SpatialCardWidget(Gtk.Box):
    def __init__(self, session_name: str, sdata: dict, on_jump_cb, on_rename_cb, on_close_cb):
        super().__init__(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        self.session_name = session_name
        self.sdata = sdata
        self.on_jump_cb = on_jump_cb
        self.on_rename_cb = on_rename_cb
        self.on_close_cb = on_close_cb

        self.set_size_request(CARD_WIDTH, CARD_HEIGHT)
        self.add_css_class("spatial-card")

        self._current_x = 0
        self._current_y = 0
        self._is_selected = False

        self._build_ui()
        self.update_data(sdata)

    def set_selected(self, selected: bool):
        self._is_selected = selected
        if selected:
            self.add_css_class("card-selected")
        else:
            self.remove_css_class("card-selected")

    def _build_ui(self):
        # 1. Top Header Row: State indicator on left, Brand Icon and Close Button on right
        header_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.append(header_box)

        # State Indicator
        self.indicator_bin = Gtk.Box()
        self.indicator_bin.set_can_target(False)
        header_box.append(self.indicator_bin)

        top_spacer = Gtk.Box()
        top_spacer.set_hexpand(True)
        header_box.append(top_spacer)

        # Agent Brand Icon Badge (Bob / Claude / Shell)
        self.kind_icon_bin = Gtk.Box()
        self.kind_icon_bin.set_can_target(False)
        header_box.append(self.kind_icon_bin)

        # Close Button on Top Right (near agent icon)
        self.close_btn = Gtk.Button(label="✕")
        self.close_btn.add_css_class("flat")
        self.close_btn.add_css_class("card-close-btn")
        self.close_btn.set_tooltip_text("✕ Close Session & Tab")
        self.close_btn.connect("clicked", lambda b: self.on_close_cb(b, self.sdata))
        header_box.append(self.close_btn)

        # 2. Middle Row: Full-width Session Name Label
        self.title_label = Gtk.Label()
        self.title_label.set_halign(Gtk.Align.START)
        self.title_label.set_hexpand(True)
        self.title_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.title_label.add_css_class("heading")
        self.title_label.set_xalign(0)
        self.title_label.set_can_target(True)
        self.title_label.set_margin_top(1)
        self.title_label.set_margin_bottom(1)
        self.append(self.title_label)

        # 3. Bottom Row: Summary/Subtitle on Left, Action Buttons on Right
        bottom_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=4)
        bottom_box.set_valign(Gtk.Align.END)
        self.append(bottom_box)

        # Summary / Permission Subtitle (single line, full text in tooltip)
        self.summary_label = Gtk.Label()
        self.summary_label.set_halign(Gtk.Align.START)
        self.summary_label.set_valign(Gtk.Align.CENTER)
        self.summary_label.set_hexpand(True)
        self.summary_label.set_xalign(0)
        self.summary_label.set_ellipsize(Pango.EllipsizeMode.END)
        self.summary_label.add_css_class("dim-caption")
        bottom_box.append(self.summary_label)

        # Action Buttons Box
        actions_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=2)
        actions_box.set_halign(Gtk.Align.END)
        actions_box.set_valign(Gtk.Align.CENTER)
        bottom_box.append(actions_box)

        def action_btn(label: str, tooltip: str) -> Gtk.Button:
            btn = Gtk.Button(label=label)
            btn.add_css_class("flat")
            btn.add_css_class("card-btn")
            btn.set_tooltip_text(tooltip)
            return btn

        # Rename
        self.rename_btn = action_btn("✏️", "✏️ Rename Session")
        self.rename_btn.connect("clicked", lambda b: self.on_rename_cb(b, self.sdata))
        actions_box.append(self.rename_btn)

        # Folder (tooltip = full cwd; click copies it)
        self.folder_btn = action_btn("📁", "📁 Copy Working Directory Path")
        self.folder_btn.connect("clicked", self._on_folder_clicked)
        actions_box.append(self.folder_btn)

        # Peek (activity & conversation popover; click toggles)
        self.peek_btn = action_btn("👁️", "👁️ Activity & Process Peek")
        self._build_peek_popover()
        actions_box.append(self.peek_btn)

        # Jump
        self.jump_btn = action_btn("🚀", JUMP_TOOLTIP)
        self.jump_btn.connect("clicked", lambda b: self.on_jump_cb(b, self.sdata))
        actions_box.append(self.jump_btn)

    def _build_peek_popover(self):
        self.peek_popover = Gtk.Popover()
        self.peek_popover.set_parent(self.peek_btn)
        self.peek_popover.set_position(Gtk.PositionType.BOTTOM)
        self.peek_popover.set_autohide(True)
        self.peek_popover.set_can_target(True)

        self.peek_view = Gtk.TextView()
        self.peek_view.set_editable(False)
        self.peek_view.set_cursor_visible(False)
        self.peek_view.set_monospace(True)
        self.peek_view.add_css_class("terminal-peek-text")
        self.peek_view.set_wrap_mode(Gtk.WrapMode.WORD_CHAR)

        self.peek_header = Gtk.Label()
        self.peek_header.set_xalign(0)
        self.peek_header.set_selectable(False)
        self.peek_header.add_css_class("terminal-peek-header")

        self.peek_scroller = Gtk.ScrolledWindow()
        self.peek_scroller.set_size_request(840, 480)
        self.peek_scroller.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.peek_scroller.set_child(self.peek_view)

        header_row = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        self.peek_header.set_hexpand(True)
        header_row.append(self.peek_header)

        close_btn = Gtk.Button(label="✕")
        close_btn.add_css_class("flat")
        close_btn.add_css_class("card-btn")
        close_btn.set_tooltip_text("Close Peek")
        close_btn.connect("clicked", lambda _: self.peek_popover.popdown())
        header_row.append(close_btn)

        peek_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        peek_box.add_css_class("terminal-peek-window")
        peek_box.append(header_row)
        peek_box.append(self.peek_scroller)
        self.peek_popover.set_child(peek_box)

        def on_peek_clicked(_b):
            if self.peek_popover.is_visible():
                self.peek_popover.popdown()
            else:
                self._show_peek()

        self.peek_btn.connect("clicked", on_peek_clicked)
        self.peek_btn.connect("destroy", lambda b: self.peek_popover.unparent())

    def _scroll_peek_to_bottom(self):
        try:
            buf = self.peek_view.get_buffer()
            end_iter = buf.get_end_iter()
            mark = buf.get_mark("end_mark")
            if mark is None:
                mark = buf.create_mark("end_mark", end_iter, False)
            else:
                buf.move_mark(mark, end_iter)
            self.peek_view.scroll_to_mark(mark, 0.0, True, 0.0, 1.0)
            adj = self.peek_scroller.get_vadjustment()
            if adj:
                adj.set_value(adj.get_upper() - adj.get_page_size())
        except Exception:
            pass
        return False

    def _show_peek(self):
        self._fill_peek(self.sdata)
        self.peek_popover.popup()
        GLib.idle_add(self._scroll_peek_to_bottom)

    def _fill_peek(self, sdata: dict):
        name = sdata.get("name") or sdata.get("id", "agent")
        raw_kind = (sdata.get("agent_kind") or sdata.get("kind", "agent")).upper()
        pid = sdata.get("pid", 0)
        cwd = sdata.get("cwd", "unknown")
        tty = sdata.get("tty") or "pts"
        initial_header = f"[{raw_kind}] {name}  ·  PID {pid}  ·  {tty}\n📁 {cwd}"

        if not self.peek_header.get_text():
            self.peek_header.set_text(initial_header)
            self.peek_view.get_buffer().set_text("⏳ Loading peek...")

        def worker():
            try:
                header, body = build_live_peek_content(sdata)
                def apply_ui():
                    if self.peek_popover.is_visible():
                        self.peek_header.set_text(header)
                        self.peek_view.get_buffer().set_text(body)
                        self._scroll_peek_to_bottom()
                    return False
                GLib.idle_add(apply_ui)
            except Exception:
                pass

        threading.Thread(target=worker, daemon=True).start()

    def _on_folder_clicked(self, btn):
        cwd = self.sdata.get("cwd", "")
        if cwd:
            btn.get_clipboard().set(cwd)

    def update_data(self, sdata: dict):
        self.sdata = sdata
        name = sdata.get("name") or sdata.get("id", "agent")
        self.session_name = name
        agent_kind = sdata.get("agent_kind") or sdata.get("kind", "agent")
        cwd = sdata.get("cwd", "")
        summary_text = sdata.get("summary") or ""

        self.title_label.set_text(name)
        self.title_label.set_tooltip_text(name)
        self.set_tooltip_text(name)
        while child := self.kind_icon_bin.get_first_child():
            self.kind_icon_bin.remove(child)
        icon_w = create_agent_icon_widget(agent_kind, name=name, pixel_size=24)
        icon_w.set_can_target(False)
        self.kind_icon_bin.append(icon_w)

        self.folder_btn.set_tooltip_text(f"📁 Full Path: {cwd} (Click to copy)" if cwd else "No working directory")
        self.folder_btn.set_sensitive(bool(cwd))
        if self.peek_popover.is_visible():
            self._fill_peek(sdata)

        # Categorize state
        waits_count = sum(len(v) for v in sdata.get("outstanding_waits", {}).values())
        status = sdata.get("status", "WORKING")
        pid = int(sdata.get("pid", 0))

        # Check if shell has active running child command
        is_shell = "manual" in str(agent_kind).lower() or "shell" in str(agent_kind).lower()
        shell_running_cmd = False
        active_cmd_full = ""
        if is_shell and pid > 0:
            diag = _fetch_process_diagnostics(pid)
            children = diag.get("children", [])
            if children:
                shell_running_cmd = True
                fg_cmd = children[0]
                raw_args = fg_cmd.get("cmdline") or fg_cmd.get("args", "").split()
                _, active_cmd_full = _resolve_clean_command_display(raw_args)

        if status == "WAITING" or waits_count > 0:
            category = "waiting"
        elif shell_running_cmd:
            category = "working"
        elif status in ("TURN_DONE", "IDLE"):
            category = "done"
        else:
            category = "working"

        # Update CSS classes
        for cls in ("card-waiting", "card-working", "card-done"):
            self.remove_css_class(cls)
        self.add_css_class(f"card-{category}")

        # Update Indicator Icon (Running Wheel / Warning / Checkmark)
        while child := self.indicator_bin.get_first_child():
            self.indicator_bin.remove(child)

        if category == "working":
            spinner = Gtk.Spinner()
            spinner.start()
            self.indicator_bin.append(spinner)
        else:
            icon_name = ("dialog-warning-symbolic" if category == "waiting"
                         else "dialog-error-symbolic" if summary_text.startswith("failed")
                         else "checkmark-symbolic")
            img = Gtk.Image.new_from_icon_name(icon_name)
            self.indicator_bin.append(img)

        # Extract Subtitle
        summary = ""
        summary_tooltip = ""
        waits = sdata.get("outstanding_waits", {})
        for k, items in waits.items():
            for item in items:
                wtype = item.get("wait_type", "action")
                wsum = item.get("summary", "")
                summary = f"⚠️ [{wtype.upper()}] {wsum}"
                summary_tooltip = summary
                break
            if summary:
                break

        if not summary:
            if shell_running_cmd:
                summary = "⚙️"
                summary_tooltip = f"⚙️ Running: {active_cmd_full}" if active_cmd_full else "⚙️ Running command"
            elif summary_text and sdata.get("kind", "agent") != "agent":
                clean_lower = summary_text.lower().strip()
                if clean_lower not in ("interactive shell", "live terminal", "shell", "idle", "manual", "manual_mark"):
                    summary = summary_text
                    summary_tooltip = summary_text

        if summary:
            self.summary_label.set_text(summary)
            self.summary_label.set_tooltip_text(summary_tooltip or summary)
        else:
            # No redundant "Working..." or "Turn completed / Idle" text: spinner & emblem communicate state cleanly.
            self.summary_label.set_text("")
            self.summary_label.set_tooltip_text(None)

        # Jump Button configuration
        if category == "waiting":
            self.jump_btn.add_css_class("jump-btn-urgent")
            self.jump_btn.remove_css_class("flat")
        else:
            self.jump_btn.add_css_class("flat")
            self.jump_btn.remove_css_class("jump-btn-urgent")

        has_jump_target = bool(sdata.get("x11_win_id") or is_tab_uuid(sdata.get("ptyxis_tab")))
        if has_jump_target:
            self.jump_btn.set_sensitive(True)
            self.jump_btn.set_tooltip_text(JUMP_TOOLTIP)
        else:
            self.jump_btn.set_sensitive(False)
            self.jump_btn.set_tooltip_text(NO_JUMP_REASON)


class HudWindow(Adw.ApplicationWindow):
    def __init__(self, app, state_client: HudStateClient):
        super().__init__(application=app, title="Agent Mission Control")
        self.state_client = state_client
        self.backend = get_backend()
        self.canvas_store = CanvasStore()
        self.card_widgets: Dict[str, SpatialCardWidget] = {}
        self._dragging_names: Set[str] = set()
        self.selected_session_names: Set[str] = set()
        self._drag_mode: Optional[str] = None  # "card_group" or "rubberband"
        self._group_drag_origins: Dict[str, Tuple[int, int]] = {}
        self._marquee_start: Tuple[int, int] = (0, 0)
        self.marquee_widget: Optional[Gtk.Box] = None

        self.set_default_size(1280, 800)
        self.maximize()

        # F11 toggles fullscreen
        shortcut_f11 = Gtk.ShortcutController()
        trigger_f11 = Gtk.ShortcutTrigger.parse_string("F11")

        def toggle_fullscreen(w, a):
            if self.is_fullscreen():
                self.unfullscreen()
            else:
                self.fullscreen()
            return True

        shortcut_f11.add_shortcut(Gtk.Shortcut.new(trigger_f11, Gtk.CallbackAction.new(toggle_fullscreen)))
        self.add_controller(shortcut_f11)

        # Setup Toast Overlay
        self.toast_overlay = Adw.ToastOverlay()
        self.set_content(self.toast_overlay)

        # Main Layout Box
        main_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=0)
        self.toast_overlay.set_child(main_box)

        # Header Bar
        self.header_bar = Adw.HeaderBar()
        main_box.append(self.header_bar)

        self._build_header_controls()

        # Restore Banner (Adw.Banner - Chrome-style Crash Recovery)
        self.restore_banner = Adw.Banner()
        self.restore_banner.set_button_label("Restore")
        self.restore_banner.set_use_markup(False)
        self.restore_banner.set_revealed(False)
        self.restore_banner.connect("button-clicked", self._on_restore_clicked)
        main_box.append(self.restore_banner)

        self._restore_candidates: List[Dict[str, Any]] = []
        self._banner_dismissed: bool = False

        # Scrolled Canvas Area
        self.scrolled = Gtk.ScrolledWindow()
        self.scrolled.set_vexpand(True)
        self.scrolled.set_hexpand(True)
        self.scrolled.set_kinetic_scrolling(False)  # Let canvas handle freeform pointer drag
        main_box.append(self.scrolled)

        # Gtk.Fixed 2D Canvas
        self.canvas = Gtk.Fixed()
        self.scrolled.set_child(self.canvas)

        # Attach Unified Canvas Drag Controller (stationary parent space = zero jitter)
        self._setup_canvas_drag()

        # Setup Ctrl+N Shortcut (New Session)
        shortcut_ctrl = Gtk.ShortcutController()
        trigger = Gtk.ShortcutTrigger.parse_string("<Control>n")
        action = Gtk.CallbackAction.new(lambda w, a: (self._on_new_session_clicked(None), True)[1])
        shortcut_ctrl.add_shortcut(Gtk.Shortcut.new(trigger, action))

        # Setup Ctrl+Shift+R Shortcut (Restore Session)
        trigger_restore = Gtk.ShortcutTrigger.parse_string("<Control><Shift>r")
        action_restore = Gtk.CallbackAction.new(lambda w, a: (self._on_restore_clicked(None), True)[1])
        shortcut_ctrl.add_shortcut(Gtk.Shortcut.new(trigger_restore, action_restore))
        self.add_controller(shortcut_ctrl)

        # Subscribe to state changes
        self.state_client.on_change = self.refresh_ui
        self.refresh_ui()
        self._auto_tick_id = GLib.timeout_add_seconds(5, self._on_auto_tick)
        self.connect("destroy", lambda w: GLib.source_remove(self._auto_tick_id))

    def _build_header_controls(self):
        # [+ New Session] Button
        self.new_btn = Gtk.Button()
        new_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        new_icon = Gtk.Image.new_from_icon_name("list-add-symbolic")
        new_label = Gtk.Label(label="New Session")
        new_box.append(new_icon)
        new_box.append(new_label)
        self.new_btn.set_child(new_box)
        self.new_btn.set_tooltip_text("Open a new named session tab (Ctrl+N)")
        self.new_btn.add_css_class("suggested-action")
        self.new_btn.connect("clicked", self._on_new_session_clicked)
        self.header_bar.pack_start(self.new_btn)

        # [↺ Restore] Button (Visible only when restorable sessions exist)
        self.restore_btn = Gtk.Button()
        restore_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        restore_icon = Gtk.Image.new_from_icon_name("view-refresh-symbolic")
        restore_label = Gtk.Label(label="Restore")
        restore_box.append(restore_icon)
        restore_box.append(restore_label)
        self.restore_btn.set_child(restore_box)
        self.restore_btn.set_tooltip_text("Restore previous unclosed session tabs (Ctrl+Shift+R)")
        self.restore_btn.add_css_class("flat")
        self.restore_btn.set_visible(False)
        self.restore_btn.connect("clicked", self._on_restore_clicked)
        self.header_bar.pack_start(self.restore_btn)

        # Sound Toggle Button
        self.sound_btn = Gtk.Button()
        self.sound_btn.set_tooltip_text("Toggle Audio Notifications")
        self.sound_btn.connect("clicked", self._on_sound_toggled)
        self.header_bar.pack_start(self.sound_btn)

        # Auto-Approve Box
        auto_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        auto_box.set_valign(Gtk.Align.CENTER)
        auto_box.set_tooltip_text("⚡ Auto-Approve Notifications: Automatically approve permission requests without prompting")

        self.auto_switch = Gtk.Switch()
        self._syncing_auto = False
        self.auto_switch.set_tooltip_text("Toggle Auto-Approve for background notifications and permission requests")
        self.auto_switch.connect("state-set", self._on_auto_switch_changed)
        auto_box.append(self.auto_switch)

        self.auto_caption = Gtk.Label(label="Auto-Approve OFF")
        self.auto_caption.add_css_class("heading")
        self.auto_caption.set_tooltip_text("Auto-Approve status for agent notifications and permissions")
        auto_box.append(self.auto_caption)

        # Duration Dropdown
        dropdown_strings = [d[2] for d in DURATION_OPTIONS]
        string_list = Gtk.StringList.new(dropdown_strings)
        self.duration_dropdown = Gtk.DropDown.new(string_list, None)
        self.duration_dropdown.set_selected(DEFAULT_DURATION_INDEX)  # default 8h
        self.duration_dropdown.connect("notify::selected", self._on_duration_changed)
        auto_box.append(self.duration_dropdown)

        self.header_bar.pack_end(auto_box)

    def _refresh_selection_styles(self, selected: Optional[Set[str]] = None):
        """Syncs the .card-selected CSS class on every card with the given (or committed) selection."""
        names = self.selected_session_names if selected is None else selected
        for name, card in self.card_widgets.items():
            card.set_selected(name in names)

    def _marquee_selection(self, rect: Tuple[int, int, int, int]) -> Set[str]:
        """Committed selection extended with every card intersecting the marquee rect."""
        min_x, max_x, min_y, max_y = rect
        hit = {
            name for name, card in self.card_widgets.items()
            if rects_intersect(card._current_x, card._current_y, CARD_WIDTH, CARD_HEIGHT,
                               min_x, max_x, min_y, max_y)
        }
        return self._marquee_base | hit

    def _setup_canvas_drag(self):
        self._drag_claimed: bool = False
        self._drag_hit_card: Optional[SpatialCardWidget] = None
        self._drag_additive: bool = False
        self._marquee_base: Set[str] = set()

        drag = Gtk.GestureDrag()
        drag.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

        def marquee_rect(offset_x, offset_y) -> Tuple[int, int, int, int]:
            sx, sy = self._marquee_start
            ex = max(0, int(sx + offset_x))
            ey = max(0, int(sy + offset_y))
            return (min(sx, ex), max(sx, ex), min(sy, ey), max(sy, ey))

        def on_drag_begin(gesture, start_x, start_y):
            self._drag_mode = None
            self._drag_claimed = False
            self._drag_hit_card = None
            self._group_drag_origins = {}
            state = gesture.get_current_event_state()
            self._drag_additive = bool(state & (Gdk.ModifierType.SHIFT_MASK | Gdk.ModifierType.CONTROL_MASK))

            # Hit-test cards in reverse order (topmost first)
            hit_card = None
            for card in reversed(list(self.card_widgets.values())):
                cx = card._current_x
                cy = card._current_y
                if cx <= start_x <= cx + CARD_WIDTH and cy <= start_y <= cy + CARD_HEIGHT:
                    hit_card = card
                    break

            if hit_card is not None:
                name = hit_card.session_name
                if self._drag_additive:
                    if name in self.selected_session_names:
                        self.selected_session_names.discard(name)
                    else:
                        self.selected_session_names.add(name)
                elif name not in self.selected_session_names:
                    self.selected_session_names = {name}
                self._refresh_selection_styles()
                if name not in self.selected_session_names:
                    return  # Toggled out of the selection: nothing to drag
                self._drag_hit_card = hit_card
                self._drag_mode = "card_group"
                self._group_drag_origins = {
                    n: (self.card_widgets[n]._current_x, self.card_widgets[n]._current_y)
                    for n in self.selected_session_names if n in self.card_widgets
                }
            else:
                if not self._drag_additive:
                    self.selected_session_names = set()
                self._drag_mode = "rubberband"
                self._marquee_start = (int(start_x), int(start_y))
                self._marquee_base = set(self.selected_session_names)
                self._refresh_selection_styles()

        def on_drag_update(gesture, offset_x, offset_y):
            if self._drag_mode is None:
                return

            if not self._drag_claimed:
                if math.hypot(offset_x, offset_y) < 4.0:
                    return
                gesture.set_state(Gtk.EventSequenceState.CLAIMED)
                self._drag_claimed = True
                if self._drag_mode == "card_group":
                    self._dragging_names = set(self._group_drag_origins)
                    for name in self._dragging_names:
                        self.card_widgets[name].add_css_class("card-group-dragging")
                else:
                    self.marquee_widget = Gtk.Box()
                    self.marquee_widget.add_css_class("selection-marquee")
                    self.marquee_widget.set_can_target(False)
                    self.canvas.put(self.marquee_widget, *self._marquee_start)

            if self._drag_mode == "card_group":
                dx, dy = clamp_group_offset(self._group_drag_origins, offset_x, offset_y)
                for name, (orig_x, orig_y) in self._group_drag_origins.items():
                    card = self.card_widgets.get(name)
                    if card is None:
                        continue
                    nx = orig_x + dx
                    ny = orig_y + dy
                    if nx != card._current_x or ny != card._current_y:
                        self.canvas.move(card, nx, ny)
                        card._current_x = nx
                        card._current_y = ny
            else:
                rect = marquee_rect(offset_x, offset_y)
                min_x, max_x, min_y, max_y = rect
                self.marquee_widget.set_size_request(max(1, max_x - min_x), max(1, max_y - min_y))
                self.canvas.move(self.marquee_widget, min_x, min_y)
                self._refresh_selection_styles(self._marquee_selection(rect))

        def on_drag_end(gesture, offset_x, offset_y):
            if self._drag_mode == "card_group":
                for name in self._dragging_names:
                    card = self.card_widgets.get(name)
                    if card is not None:
                        card.remove_css_class("card-group-dragging")
                if self._drag_claimed:
                    self.canvas_store.save_positions({
                        name: (self.card_widgets[name]._current_x, self.card_widgets[name]._current_y)
                        for name in self._group_drag_origins if name in self.card_widgets
                    })
                    self._recompute_canvas_size()
                elif not self._drag_additive and len(self.selected_session_names) > 1:
                    # Plain click inside a multi-selection narrows it to the clicked card
                    self.selected_session_names = {self._drag_hit_card.session_name}
                    self._refresh_selection_styles()
            elif self._drag_mode == "rubberband" and self._drag_claimed:
                self.canvas.remove(self.marquee_widget)
                self.marquee_widget = None
                self.selected_session_names = self._marquee_selection(marquee_rect(offset_x, offset_y))
                self._refresh_selection_styles()

            self._drag_mode = None
            self._group_drag_origins.clear()
            self._dragging_names = set()
            self._drag_claimed = False
            self._drag_hit_card = None

        drag.connect("drag-begin", on_drag_begin)
        drag.connect("drag-update", on_drag_update)
        drag.connect("drag-end", on_drag_end)
        self.canvas.add_controller(drag)

        # Escape clears the selection. Bubble phase + EVENT_PROPAGATE so popovers, dialogs and
        # text entries that handle Escape themselves keep priority.
        esc_ctrl = Gtk.EventControllerKey()

        def on_escape(controller, keyval, keycode, state):
            if keyval == Gdk.KEY_Escape and self.selected_session_names:
                self.selected_session_names = set()
                self._refresh_selection_styles()
            return Gdk.EVENT_PROPAGATE

        esc_ctrl.connect("key-pressed", on_escape)
        self.add_controller(esc_ctrl)

    def _on_new_session_clicked(self, btn):
        from ctl.agent_launch_impl import (new_tab, known_agents, validate_name, name_in_use, NewTabError)
        agents = known_agents()
        types = [f"Agent: {k}" for k in agents] + ["Command", "Shell"]

        dlg = Adw.AlertDialog(heading="New Session", body="Opens a named tab in your Ptyxis window.")
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("start", "Open Tab")
        dlg.set_response_appearance("start", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("start")
        dlg.set_close_response("cancel")

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        name_entry = Gtk.Entry(placeholder_text="Name (required), e.g. Outside cluster spike")
        name_entry.set_activates_default(True)
        type_dd = Gtk.DropDown.new(Gtk.StringList.new(types), None)
        cmd_entry = Gtk.Entry(placeholder_text="Command, e.g. sleep 30; false")
        cmd_entry.set_visible(False)
        cmd_entry.set_activates_default(True)

        # Working Directory selector row
        cwd_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
        cwd_entry = Gtk.Entry(placeholder_text="Working directory (default: your home)")
        cwd_entry.set_hexpand(True)
        cwd_entry.set_activates_default(True)

        # Fuzzy quick-pick popover anchored to the entry. It never takes keyboard
        # focus (non-autohide, non-focusable) so typing keeps flowing to the entry.
        popover = Gtk.Popover()
        popover.set_parent(cwd_entry)
        popover.set_position(Gtk.PositionType.BOTTOM)
        popover.set_has_arrow(False)
        popover.set_autohide(False)
        popover.set_focusable(False)

        pop_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=4)
        pop_box.set_size_request(440, -1)

        list_box = Gtk.ListBox()
        list_box.set_selection_mode(Gtk.SelectionMode.SINGLE)
        list_box.add_css_class("rich-list")
        list_box.set_focusable(False)

        scrolled = Gtk.ScrolledWindow()
        scrolled.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        scrolled.set_min_content_height(240)
        scrolled.set_max_content_height(320)
        scrolled.set_propagate_natural_height(True)
        scrolled.set_focusable(False)
        scrolled.set_child(list_box)
        pop_box.append(scrolled)

        footer_label = Gtk.Label()
        footer_label.add_css_class("dim-caption")
        footer_label.set_margin_top(4)
        footer_label.set_margin_bottom(2)
        pop_box.append(footer_label)
        popover.set_child(pop_box)

        focus_ctrl = Gtk.EventControllerFocus()
        cwd_entry.add_controller(focus_ctrl)
        programmatic = [False]  # True while we set cwd_entry text ourselves

        def commit_path(path):
            programmatic[0] = True
            try:
                cwd_entry.set_text(path)
                cwd_entry.set_position(-1)
            finally:
                programmatic[0] = False
            popover.popdown()

        def populate_and_show():
            """Fill the list for the current text and show it. Returns False if nothing to show."""
            while (child := list_box.get_first_child()) is not None:
                list_box.remove(child)

            text = cwd_entry.get_text()
            if text.strip():
                matches = find_matching_directories(text, max_results=10_000)
                results = matches[:12]
                footer = f"{len(results)} of {len(matches)} matches  •  [↓/↑] navigate  •  [Enter/Tab] select"
            else:
                results = recent_workspaces(self.state_client.sessions, 4)
                if results:
                    footer = "Recent workspaces  •  [↓/↑] navigate  •  [Enter/Tab] select"
                else:
                    matches = find_matching_directories(text, max_results=10_000)
                    results = matches[:12]
                    footer = f"{len(results)} of {len(matches)} matches  •  [↓/↑] navigate  •  [Enter/Tab] select"

            if not results:
                popover.popdown()
                return False

            for path in results:
                row = Gtk.ListBoxRow()
                row.set_focusable(False)
                r_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=8)
                r_box.set_margin_top(6)
                r_box.set_margin_bottom(6)
                r_box.set_margin_start(8)
                r_box.set_margin_end(8)
                lbl = Gtk.Label(label=path, xalign=0)
                lbl.set_hexpand(True)
                lbl.set_ellipsize(Pango.EllipsizeMode.START)
                r_box.append(Gtk.Image.new_from_icon_name("folder-symbolic"))
                r_box.append(lbl)
                row.set_child(r_box)
                row.path_value = path
                list_box.append(row)

            footer_label.set_text(footer)
            list_box.select_row(list_box.get_row_at_index(0))
            scrolled.get_vadjustment().set_value(0)
            popover.popup()
            return True

        def select_index(idx):
            target = list_box.get_row_at_index(idx)
            if target is None:
                return
            list_box.select_row(target)
            ok, bounds = target.compute_bounds(list_box)
            if ok:
                adj = scrolled.get_vadjustment()
                top, bottom = bounds.get_y(), bounds.get_y() + bounds.get_height()
                if top < adj.get_value():
                    adj.set_value(top)
                elif bottom > adj.get_value() + adj.get_page_size():
                    adj.set_value(bottom - adj.get_page_size())

        def on_row_activated(_box, row):
            if row is not None and hasattr(row, "path_value"):
                commit_path(row.path_value)

        list_box.connect("row-activated", on_row_activated)

        key_ctrl = Gtk.EventControllerKey()
        key_ctrl.set_propagation_phase(Gtk.PropagationPhase.CAPTURE)

        def on_cwd_key_pressed(controller, keyval, keycode, state):
            is_shift_tab = keyval == Gdk.KEY_ISO_Left_Tab or (
                keyval == Gdk.KEY_Tab and bool(state & Gdk.ModifierType.SHIFT_MASK)
            )
            if not popover.is_visible():
                # Open the picker; if there is nothing to show, let Tab move focus on.
                if keyval == Gdk.KEY_Down or (keyval == Gdk.KEY_Tab and not is_shift_tab):
                    if populate_and_show():
                        return Gdk.EVENT_STOP
                return Gdk.EVENT_PROCEED

            selected = list_box.get_selected_row()
            index = selected.get_index() if selected else -1
            if keyval == Gdk.KEY_Down:
                select_index(index + 1)
                return Gdk.EVENT_STOP
            if keyval == Gdk.KEY_Up or is_shift_tab:
                select_index(max(index - 1, 0))
                return Gdk.EVENT_STOP
            if keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter, Gdk.KEY_Tab):
                if selected is not None and hasattr(selected, "path_value"):
                    commit_path(selected.path_value)
                    return Gdk.EVENT_STOP
            if keyval == Gdk.KEY_Escape:
                popover.popdown()
                return Gdk.EVENT_STOP
            return Gdk.EVENT_PROCEED

        key_ctrl.connect("key-pressed", on_cwd_key_pressed)
        cwd_entry.add_controller(key_ctrl)

        def on_cwd_changed(_entry):
            if not programmatic[0] and focus_ctrl.contains_focus():
                populate_and_show()

        cwd_entry.connect("changed", on_cwd_changed)

        def on_focus_enter(_c):
            if not cwd_entry.get_text().strip():
                populate_and_show()

        focus_ctrl.connect("enter", on_focus_enter)
        focus_ctrl.connect("leave", lambda _c: popover.popdown())

        cwd_box.append(cwd_entry)

        browse_btn = Gtk.Button.new_from_icon_name("folder-open-symbolic")
        browse_btn.set_tooltip_text("Browse folder...")
        cwd_box.append(browse_btn)

        def on_browse_clicked(_):
            file_dlg = Gtk.FileDialog(title="Select Working Directory")
            file_dlg.select_folder(self, None, on_folder_selected)

        def on_folder_selected(dialog, result):
            try:
                folder = dialog.select_folder_finish(result)
                if folder:
                    path = folder.get_path()
                    if path:
                        cwd_entry.set_text(path)
            except Exception:
                pass

        browse_btn.connect("clicked", on_browse_clicked)

        box.append(name_entry)
        box.append(type_dd)
        box.append(cwd_box)
        dlg.set_extra_child(box)

        def on_response(dialog, response_id):
            popover.popdown()
            popover.unparent()
            if response_id != "start":
                return
            raw_name = name_entry.get_text()
            try:
                name = validate_name(raw_name)
            except NewTabError as e:
                self.show_toast(f"Not created: {e}")
                return
            if name_in_use(name):
                self.show_toast(f"Not created: a session named '{name}' is already active")
                return

            chosen = types[type_dd.get_selected()]
            if chosen == "Shell":
                agent = None
            else:
                agent = chosen.split("Agent: ", 1)[1]

            raw_cwd = cwd_entry.get_text().strip()
            cwd = os.path.expanduser(raw_cwd) if raw_cwd else None

            try:
                new_tab(name=name, cwd=cwd, agent=agent)
                self.show_toast(f"Opened tab '{name}'")
            except NewTabError as e:
                self.show_toast(f"Could not open tab: {e}")

        dlg.connect("response", on_response)
        dlg.present(self)

    def _on_rename_clicked(self, btn, sdata: dict):
        from ctl.agent_launch_impl import validate_name, NewTabError
        sid = sdata.get("id") or sdata.get("name")
        dlg = Adw.AlertDialog(heading="Rename Session", body="The name is kept; automatic names will not replace it.")
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("rename", "Rename")
        dlg.set_response_appearance("rename", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("rename")
        dlg.set_close_response("cancel")
        entry = Gtk.Entry()
        entry.set_text(sdata.get("name") or sid)
        entry.set_activates_default(True)
        dlg.set_extra_child(entry)

        def on_response(dialog, response_id):
            if response_id != "rename":
                return
            try:
                new = validate_name(entry.get_text())
            except NewTabError as e:
                self.show_toast(f"Not renamed: {e}")
                return
            if any(o.get("name") == new for k, o in self.state_client.sessions.items() if k != sid):
                self.show_toast(f"Not renamed: '{new}' is already used")
                return
            self.state_client.send_control("rename", session_id=sid, name=new)
            self.show_toast(f"Renamed to '{new}'")

        dlg.connect("response", on_response)
        dlg.present(self)

    def _on_sound_toggled(self, btn):
        curr_sound = self.state_client.policy.get("sound_enabled", True)
        new_sound = not curr_sound
        self.state_client.set_sound_enabled(new_sound)
        self.show_toast(f"Sound alerts: {'Enabled 🔔' if new_sound else 'Muted 🔇'}")

    def _on_auto_switch_changed(self, switch, state):
        if self._syncing_auto:
            return False
        duration_idx = self.duration_dropdown.get_selected()
        duration_secs = DURATION_OPTIONS[duration_idx][1] if state else 0
        self.state_client.set_auto_approve(state, duration_seconds=duration_secs)
        status_txt = f"Auto-approve enabled ({DURATION_OPTIONS[duration_idx][2]})" if state else "Auto-approve disabled"
        self.show_toast(status_txt)
        return False

    def _on_duration_changed(self, dropdown, param):
        if self.auto_switch.get_active():
            duration_idx = dropdown.get_selected()
            duration_secs = DURATION_OPTIONS[duration_idx][1]
            self.state_client.set_auto_approve(True, duration_seconds=duration_secs)
            self.show_toast(f"Auto-approve duration: {DURATION_OPTIONS[duration_idx][2]}")

    def show_toast(self, message: str):
        toast = Adw.Toast.new(message)
        toast.set_timeout(3)
        self.toast_overlay.add_toast(toast)

    def _update_auto_ui(self):
        pol = self.state_client.policy
        now = time.time()
        auto_on, _ = auto_state(pol, now)
        if self.auto_switch.get_active() != auto_on:
            self._syncing_auto = True
            try:
                self.auto_switch.set_active(auto_on)
            finally:
                self._syncing_auto = False
        self.auto_caption.set_text(auto_caption(pol, now))

    def _on_auto_tick(self):
        self._update_auto_ui()
        return GLib.SOURCE_CONTINUE

    def _recompute_canvas_size(self):
        max_x = 0
        max_y = 0
        for card in self.card_widgets.values():
            max_x = max(max_x, card._current_x + CARD_WIDTH)
            max_y = max(max_y, card._current_y + CARD_HEIGHT)
        req_w = max(1920, max_x + 120)
        req_h = max(1080, max_y + 120)
        self.canvas.set_size_request(req_w, req_h)

    def refresh_ui(self):
        # Update Header controls state from policy
        pol = self.state_client.policy
        sound_on = pol.get("sound_enabled", True)
        self.sound_btn.set_icon_name("audio-volume-high-symbolic" if sound_on else "audio-volume-muted-symbolic")

        self._update_auto_ui()

        sessions_dict = self.state_client.sessions
        live_names = set()
        existing_placed = {c.session_name: (c._current_x, c._current_y) for c in self.card_widgets.values()}

        for sid, s in sessions_dict.items():
            self.canvas_store.sync_session_metadata(s)
            name = s.get("name") or s.get("id", "agent")
            live_names.add(name)

            if name in self.card_widgets:
                card = self.card_widgets[name]
                if name not in self._dragging_names:
                    card.update_data(s)
            else:
                # Create and place new card
                card = SpatialCardWidget(
                    session_name=name,
                    sdata=s,
                    on_jump_cb=self._on_jump_clicked,
                    on_rename_cb=self._on_rename_clicked,
                    on_close_cb=self._on_close_clicked
                )
                pos = self.canvas_store.allocate_slot_for_session(name, existing_placed)
                card._current_x = pos[0]
                card._current_y = pos[1]
                existing_placed[name] = pos

                self.canvas.put(card, pos[0], pos[1])
                self.card_widgets[name] = card

        # Remove cards for dead sessions (unless currently dragging)
        for dead_name in list(self.card_widgets.keys()):
            if dead_name not in live_names and dead_name not in self._dragging_names:
                card = self.card_widgets.pop(dead_name)
                self.canvas.remove(card)
                self.selected_session_names.discard(dead_name)

        self._recompute_canvas_size()
        self._check_restore_state(live_names)

    def _check_restore_state(self, live_names: set):
        """Discovers restorable sessions dynamically. Shows banner if sessions crashed unexpectedly."""
        restorable = self.canvas_store.get_restorable_sessions()
        candidates = [s for s in restorable if s.get("name") and s["name"] not in live_names]
        self._restore_candidates = candidates

        if hasattr(self, "restore_btn"):
            self.restore_btn.set_visible(len(candidates) > 0)

        if candidates and not self._banner_dismissed:
            names_list = [c["name"] for c in candidates]
            if len(names_list) <= 3:
                names_str = ", ".join(names_list)
            else:
                names_str = ", ".join(names_list[:3]) + f" and {len(names_list) - 3} more"
            self.restore_banner.set_title(
                f"Restore previous session? {len(candidates)} tab(s) available: {names_str}"
            )
            self.restore_banner.set_revealed(True)
        else:
            self.restore_banner.set_revealed(False)

    def _on_restore_clicked(self, _source=None):
        live_names = set(self.state_client.sessions.keys()) | {
            s.get("name") for s in self.state_client.sessions.values() if s.get("name")
        }
        restorable = self.canvas_store.get_restorable_sessions()
        candidates = [s for s in restorable if s.get("name") and s["name"] not in live_names]

        if not candidates:
            self.restore_banner.set_revealed(False)
            self.show_toast("No saved sessions available to restore.")
            return

        self._restore_candidates = candidates

        dlg = Adw.AlertDialog(
            heading="Restore Previous Session",
            body="Select tabs to restore to their working directories and conversations:"
        )
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("dismiss", "Dismiss")
        dlg.add_response("restore", "Confirm Restore")
        dlg.set_response_appearance("restore", Adw.ResponseAppearance.SUGGESTED)
        dlg.set_default_response("restore")
        dlg.set_close_response("cancel")

        box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
        scrolled = Gtk.ScrolledWindow()
        scrolled.set_min_content_height(160)
        scrolled.set_max_content_height(340)
        scrolled.set_propagate_natural_height(True)

        list_box = Gtk.ListBox()
        list_box.add_css_class("boxed-list")
        list_box.set_selection_mode(Gtk.SelectionMode.NONE)

        checks = []
        for c in self._restore_candidates:
            row = Gtk.ListBoxRow()
            r_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=12)
            r_box.set_margin_top(8)
            r_box.set_margin_bottom(8)
            r_box.set_margin_start(10)
            r_box.set_margin_end(10)

            chk = Gtk.CheckButton()
            chk.set_active(True)
            r_box.append(chk)
            checks.append((chk, c))

            kind = c.get("kind", "shell")
            icon = create_agent_icon_widget(kind, name=c.get("name", ""), pixel_size=24)
            r_box.append(icon)

            v_box = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=2)
            v_box.set_hexpand(True)

            title_box = Gtk.Box(orientation=Gtk.Orientation.HORIZONTAL, spacing=6)
            name_lbl = Gtk.Label(label=c.get("name", "session"), xalign=0)
            name_lbl.add_css_class("heading")
            title_box.append(name_lbl)

            kind_badge = Gtk.Label(label=kind.upper())
            kind_badge.add_css_class("dim-caption")
            title_box.append(kind_badge)
            v_box.append(title_box)

            cwd = c.get("cwd", "")
            if cwd:
                cwd_lbl = Gtk.Label(label=cwd, xalign=0)
                cwd_lbl.add_css_class("dim-caption")
                cwd_lbl.set_ellipsize(Pango.EllipsizeMode.START)
                v_box.append(cwd_lbl)

            res_id = c.get("resume_id")
            if res_id:
                res_lbl = Gtk.Label(label=f"Resume: {res_id[:16]}…", xalign=0)
                res_lbl.add_css_class("dim-caption")
                v_box.append(res_lbl)

            r_box.append(v_box)

            # Forget / Delete button
            forget_btn = Gtk.Button.new_from_icon_name("user-trash-symbolic")
            forget_btn.add_css_class("flat")
            forget_btn.set_tooltip_text("Forget this saved session")
            forget_btn.set_valign(Gtk.Align.CENTER)

            def make_forget_cb(target_row, target_cand):
                def on_forget(_btn):
                    self.canvas_store.delete_session(target_cand["name"])
                    list_box.remove(target_row)
                    checks[:] = [pair for pair in checks if pair[1]["name"] != target_cand["name"]]
                    self.show_toast(f"Removed '{target_cand['name']}' from saved sessions")
                    if not checks:
                        dlg.close()
                        self.restore_banner.set_revealed(False)
                        if hasattr(self, "restore_btn"):
                            self.restore_btn.set_visible(False)
                return on_forget

            forget_btn.connect("clicked", make_forget_cb(row, c))
            r_box.append(forget_btn)

            row.set_child(r_box)
            list_box.append(row)

        scrolled.set_child(list_box)
        box.append(scrolled)
        dlg.set_extra_child(box)

        def on_response(dialog, response_id):
            if response_id == "dismiss":
                self.restore_banner.set_revealed(False)
                self._banner_dismissed = True
                return
            if response_id != "restore":
                return

            selected = [cand for chk, cand in checks if chk.get_active()]
            unselected = [cand for chk, cand in checks if not chk.get_active()]
            self.restore_banner.set_revealed(False)
            self._banner_dismissed = True

            # Mark any unchecked candidates as closed so they never linger as zombie restore prompts
            for u in unselected:
                self.canvas_store.mark_closed_by_user(u["name"], True)

            if hasattr(self, "restore_btn"):
                self.restore_btn.set_visible(False)

            if not selected:
                self.show_toast("No tabs selected for restore")
                return

            from ctl.agent_launch_impl import new_tab, name_in_use

            def restore_worker():
                success_count = 0
                fail_count = 0
                for s in selected:
                    name = s.get("name")
                    if not name:
                        continue
                    if name_in_use(name):
                        continue
                    kind = s.get("kind", "shell")
                    cwd = s.get("cwd")
                    resume_id = s.get("resume_id")
                    agent = kind if kind in ("bob", "claude") else None

                    try:
                        new_tab(name=name, cwd=cwd, agent=agent, resume_id=resume_id)
                        success_count += 1
                    except Exception as e:
                        print(f"[Restore] Failed to restore '{name}': {e}", file=sys.stderr)
                        fail_count += 1

                    time.sleep(0.5)

                def on_done():
                    if fail_count == 0:
                        self.show_toast(f"Restored {success_count} session tab(s)")
                    else:
                        self.show_toast(f"Restored {success_count} tab(s), {fail_count} failed")

                GLib.idle_add(on_done)

            threading.Thread(target=restore_worker, daemon=True).start()

        dlg.connect("response", on_response)
        dlg.present(self)

    def _on_jump_clicked(self, widget, sdata: dict):
        display = Gdk.Display.get_default()
        ctx = display.get_app_launch_context() if display else None

        sid = sdata.get("id") or sdata.get("name")
        sess = RegisteredSession(
            id=sid,
            pid=int(sdata.get("pid", 0)),
            kind=sdata.get("kind", "agent"),
            agent_kind=sdata.get("agent_kind"),
            group=sdata.get("group"),
            name=sdata.get("name", sid),
            cwd=sdata.get("cwd", ""),
            tty=sdata.get("tty"),
            ptyxis_tab=sdata.get("ptyxis_tab"),
            scope=sdata.get("scope"),
            kitty_window_id=sdata.get("kitty_window_id"),
            x11_win_id=sdata.get("x11_win_id")
        )

        from hub.jump import jump_to_session
        ok = jump_to_session(sess, ctx=ctx)
        if ok:
            self.show_toast(f"Switched to '{sess.name}'")
        else:
            self.show_toast(f"Could not focus '{sess.name}'")

    def _on_close_clicked(self, widget, sdata: dict):
        name = sdata.get("name") or sdata.get("id", "session")
        sid = sdata.get("id") or name
        pid = int(sdata.get("pid", 0))
        tty = sdata.get("tty")
        scope = sdata.get("scope")

        dlg = Adw.MessageDialog(
            transient_for=self,
            heading=f"Close '{name}'?",
            body=f"Terminate '{name}' and close its terminal tab in Ptyxis?"
        )
        dlg.add_response("cancel", "Cancel")
        dlg.add_response("close", "Close Tab")
        dlg.set_response_appearance("close", Adw.ResponseAppearance.DESTRUCTIVE)
        dlg.set_default_response("close")
        dlg.set_close_response("cancel")

        def on_response(dialog, response_id):
            if response_id == "close":
                # 1. Trigger native Ptyxis Close Tab button via AT-SPI (closes tab cleanly in UI)
                _close_ptyxis_tab_native(name)

                # 2. Cleanly signal all processes on this tab's TTY (SIGHUP + SIGTERM first, then SIGKILL)
                if tty and tty.startswith("/dev/pts/"):
                    try:
                        subprocess.run(["fuser", "-k", "-1", tty], timeout=0.3, stderr=subprocess.DEVNULL)
                    except Exception:
                        pass
                    try:
                        subprocess.run(["fuser", "-k", "-15", tty], timeout=0.3, stderr=subprocess.DEVNULL)
                    except Exception:
                        pass
                    try:
                        subprocess.run(["fuser", "-k", "-9", tty], timeout=0.5, stderr=subprocess.DEVNULL)
                    except Exception:
                        pass
                    pts_name = tty.replace("/dev/", "")
                    try:
                        subprocess.run(["pkill", "-9", "-t", pts_name], timeout=0.5, stderr=subprocess.DEVNULL)
                    except Exception:
                        pass

                # 3. Stop systemd cgroup scope for this tab
                if scope:
                    scope_unit = os.path.basename(scope)
                    if scope_unit.endswith(".scope"):
                        try:
                            subprocess.run(["systemctl", "--user", "stop", scope_unit], timeout=1.0, stderr=subprocess.DEVNULL)
                        except Exception:
                            pass

                # 4. Direct PID & Process Group termination fallback
                if pid > 0 and os.path.exists(f"/proc/{pid}"):
                    try:
                        import signal
                        try:
                            os.killpg(os.getpgid(pid), signal.SIGKILL)
                        except Exception:
                            os.kill(pid, signal.SIGKILL)
                    except Exception:
                        pass

                # 5. Mark closed by user in persistent canvas manifest
                self.canvas_store.mark_closed_by_user(name, True)

                # 6. Send session_end datagram to hub socket for immediate removal
                sock_path = hub_config.SOCKET_PATH
                if os.path.exists(sock_path):
                    try:
                        import socket
                        payload = {
                            "schema_version": 2,
                            "ts": time.time(),
                            "session": {"id": sid, "pid": pid, "name": name, "closed_by_user": True},
                            "event": {"type": "session_end", "summary": "closed from HUD"}
                        }
                        s = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
                        s.sendto(json.dumps(payload).encode("utf-8"), sock_path)
                        s.close()
                    except Exception:
                        pass

                self.show_toast(f"Closed '{name}'")

        dlg.connect("response", on_response)
        dlg.present()
