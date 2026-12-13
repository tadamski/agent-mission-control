# -*- coding: utf-8 -*-
"""Agent Mission Control — Canvas Manifest & Coordinate Store.

Persists (x, y) spatial coordinates and session restore metadata in ~/.config/agent-hub/canvas.json.
Coordinates and restore manifests are strictly keyed on session NAME (stable across restarts).
Schema Version 3 supports verified cwd, kind enum ('bob', 'claude', 'shell'), validated resume_id,
closed_by_user tracking, and 14-day pruning.
"""
import os
import json
import time
import re
from typing import Dict, Tuple, Optional, List, Any

CONFIG_DIR = os.path.expanduser("~/.config/agent-hub")
CANVAS_FILE = os.path.join(CONFIG_DIR, "canvas.json")

CARD_WIDTH = 240
CARD_HEIGHT = 100
CARD_MARGIN_X = 20
CARD_MARGIN_Y = 20
INBOX_COLS = 7

PRUNE_AGE_SECONDS = 14 * 86400  # 14 days

_BOB_TASK_ID_RE = re.compile(r"^[0-9a-f]{32}$", re.I)
_CLAUDE_SESSION_ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)

# Known legacy test / scratch junk to drop on migration
_LEGACY_JUNK_NAMES = {
    "abc", "abcc", "test-shell-diag", "shell-tomek-64985",
    "wildfy tests", "hub implements", "gnome-hud-window-toggle-review"
}

def sanitize_kind(raw_kind: Optional[str], name: Optional[str] = None) -> str:
    """Maps raw kind to canonical enum: 'bob', 'claude', 'shell', or 'unknown'."""
    k = (raw_kind or "").strip().lower()
    if k in ("bob", "claude"):
        return k
    if k in ("manual", "shell", "shell-command"):
        return "shell"
    n = (name or "").lower()
    if "claude" in n or "oracle" in n:
        return "claude"
    if "bob" in n or "architect" in n or "implement" in n:
        return "bob"
    if "test" in n or "shell" in n:
        return "shell"
    return "unknown"

def validate_resume_id(kind: str, resume_id: Optional[str]) -> Optional[str]:
    """Validates resume_id format against kind. Returns normalized lowercase ID or None."""
    if not resume_id or not isinstance(resume_id, str):
        return None
    r = resume_id.strip()
    if kind == "bob":
        return r.lower() if _BOB_TASK_ID_RE.match(r) else None
    elif kind == "claude":
        return r.lower() if _CLAUDE_SESSION_ID_RE.match(r) else None
    return None

class CanvasStore:
    def __init__(self, file_path: str = CANVAS_FILE):
        self.file_path = file_path
        os.makedirs(os.path.dirname(self.file_path), exist_ok=True)
        self.version = 3
        self.last_saved = ""
        self.sessions: Dict[str, Dict[str, Any]] = {}
        self.load()

    def load(self) -> Dict[str, Dict[str, Any]]:
        now = time.time()
        now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
        if os.path.exists(self.file_path) and os.path.getsize(self.file_path) > 0:
            try:
                with open(self.file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                if isinstance(data, dict):
                    raw_sessions = data.get("sessions") if isinstance(data.get("sessions"), dict) else data
                    raw_version = data.get("version", 1) if isinstance(data.get("sessions"), dict) else 1

                    self.sessions = {}
                    migrated = False

                    for raw_k, v in raw_sessions.items():
                        if not isinstance(v, dict):
                            continue
                        name = str(raw_k).strip()
                        if not name:
                            continue

                        # Clean legacy junk on migration from v1/v2
                        if raw_version < 3 and name in _LEGACY_JUNK_NAMES:
                            migrated = True
                            continue

                        last_seen_str = str(v.get("last_seen") or now_iso)
                        # Check pruning (14 days)
                        try:
                            ts = time.mktime(time.strptime(last_seen_str, "%Y-%m-%dT%H:%M:%SZ"))
                            if now - ts > PRUNE_AGE_SECONDS:
                                migrated = True
                                continue
                        except Exception:
                            pass

                        kind = sanitize_kind(v.get("kind"), name=name)
                        res_id = validate_resume_id(kind, v.get("resume_id"))
                        cwd = str(v.get("cwd") or os.path.expanduser("~"))
                        closed = bool(v.get("closed_by_user", False))

                        self.sessions[name] = {
                            "x": max(0, int(v.get("x", 0))),
                            "y": max(0, int(v.get("y", 0))),
                            "kind": kind,
                            "cwd": cwd,
                            "resume_id": res_id,
                            "last_seen": last_seen_str,
                            "closed_by_user": closed
                        }

                    if raw_version < 3 or migrated:
                        self.save()
                    return self.sessions
            except Exception as e:
                print(f"[CanvasStore] Error loading canvas.json: {e}")

        self.sessions = {}
        return self.sessions

    def save(self):
        tmp_file = f"{self.file_path}.tmp"
        now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        try:
            payload = {
                "version": 3,
                "last_saved": now_iso,
                "sessions": self.sessions
            }
            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump(payload, f, indent=2)
            os.replace(tmp_file, self.file_path)
        except Exception as e:
            print(f"[CanvasStore] Error saving canvas.json: {e}")
            if os.path.exists(tmp_file):
                try:
                    os.remove(tmp_file)
                except Exception:
                    pass

    def save_position(self, name: str, x: int, y: int):
        if not name or not name.strip():
            return
        name = name.strip()
        clamped_x = max(0, int(x))
        clamped_y = max(0, int(y))
        now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

        entry = self.sessions.setdefault(name, {
            "x": clamped_x,
            "y": clamped_y,
            "kind": "unknown",
            "cwd": os.path.expanduser("~"),
            "resume_id": None,
            "last_seen": now_iso,
            "closed_by_user": False
        })
        entry["x"] = clamped_x
        entry["y"] = clamped_y
        entry["last_seen"] = now_iso
        self.save()

    def sync_session_metadata(self, sdata: dict):
        """Records metadata (kind, cwd, resume_id, closed_by_user) for named sessions."""
        name = sdata.get("name") or sdata.get("id")
        name_locked = sdata.get("name_locked", False)
        if not name or not name_locked:
            return
        name = str(name).strip()
        now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

        raw_k = sdata.get("agent_kind") or sdata.get("kind", "shell")
        kind = sanitize_kind(raw_k, name=name)

        entry = self.sessions.setdefault(name, {
            "x": CARD_MARGIN_X,
            "y": CARD_MARGIN_Y,
            "kind": kind,
            "cwd": sdata.get("cwd") or os.path.expanduser("~"),
            "resume_id": None,
            "last_seen": now_iso,
            "closed_by_user": False
        })

        entry["kind"] = kind
        if sdata.get("cwd"):
            entry["cwd"] = sdata.get("cwd")

        res_id = validate_resume_id(kind, sdata.get("resume_id"))
        if res_id:
            entry["resume_id"] = res_id

        if "closed_by_user" in sdata:
            entry["closed_by_user"] = bool(sdata["closed_by_user"])

        entry["last_seen"] = now_iso
        self.save()

    def mark_closed_by_user(self, name: str, closed: bool = True):
        if not name:
            return
        name = name.strip()
        if name in self.sessions:
            self.sessions[name]["closed_by_user"] = closed
            self.sessions[name]["last_seen"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            self.save()

    def get_position(self, name: str) -> Optional[Tuple[int, int]]:
        if not name:
            return None
        c = self.sessions.get(name.strip())
        if c:
            return (c["x"], c["y"])
        return None

    def get_restorable_sessions(self) -> List[Dict[str, Any]]:
        """Returns sessions eligible for crash recovery (kind != 'unknown' and not closed_by_user)."""
        res = []
        for name, item in self.sessions.items():
            if item.get("kind") != "unknown" and not item.get("closed_by_user", False):
                res.append({"name": name, **item})
        return res

    def allocate_slot_for_session(self, name: str, existing_placed: Dict[str, Tuple[int, int]]) -> Tuple[int, int]:
        """Returns saved coordinate or computes an unoccupied grid slot in the inbox area."""
        pos = self.get_position(name)
        if pos is not None:
            return pos

        occupied_slots = set()
        for px, py in existing_placed.values():
            col = round((px - CARD_MARGIN_X) / (CARD_WIDTH + CARD_MARGIN_X))
            row = round((py - CARD_MARGIN_Y) / (CARD_HEIGHT + CARD_MARGIN_Y))
            if col >= 0 and row >= 0:
                occupied_slots.add((col, row))

        slot_idx = 0
        while True:
            col = slot_idx % INBOX_COLS
            row = slot_idx // INBOX_COLS
            if (col, row) not in occupied_slots:
                x = CARD_MARGIN_X + col * (CARD_WIDTH + CARD_MARGIN_X)
                y = CARD_MARGIN_Y + row * (CARD_HEIGHT + CARD_MARGIN_Y)
                return (x, y)
            slot_idx += 1
