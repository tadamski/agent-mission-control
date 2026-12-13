# -*- coding: utf-8 -*-
"""Agent Mission Control — Canvas Manifest & Coordinate Store.

Persists (x, y) spatial coordinates and session restore metadata in ~/.config/agent-hub/canvas.json.
Coordinates and restore manifests are strictly keyed on session NAME (stable across restarts).
Schema Version 3 enforces verified cwd, kind_source ('observed' vs 'unknown'), strict kind enum
('bob', 'claude', 'shell'), validated resume_id, closed_by_user tracking, and alive-at-shutdown gating.
"""
import os
import json
import time
import re
from typing import Dict, Tuple, Optional, List, Any

CONFIG_DIR = os.path.expanduser("~/.config/agent-hub")
CANVAS_FILE = os.path.join(CONFIG_DIR, "canvas.json")

CARD_WIDTH = 280
CARD_HEIGHT = 108
CARD_MARGIN_X = 20
CARD_MARGIN_Y = 20
INBOX_COLS = 6

PRUNE_AGE_SECONDS = 14 * 86400  # 14 days
SHUTDOWN_ALIVE_WINDOW_SECONDS = 90  # Session was active within 90s of last_saved

_BOB_TASK_ID_RE = re.compile(r"^[0-9a-f]{32}$", re.I)
_CLAUDE_SESSION_ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)

def sanitize_kind(raw_kind: Optional[str]) -> Tuple[str, str]:
    """Maps raw kind strictly from observed agent kind. Returns (canonical_kind, kind_source).

    No guessing from session names. Unknown kinds return ('unknown', 'unknown').
    """
    k = (raw_kind or "").strip().lower()
    if k in ("bob", "claude"):
        return (k, "observed")
    if k in ("manual", "shell", "shell-command"):
        return ("shell", "observed")
    return ("unknown", "unknown")

def validate_resume_id(kind: str, resume_id: Optional[str]) -> Optional[str]:
    """Validates resume_id format against kind. Returns normalized lowercase ID or None."""
    if not resume_id or not isinstance(resume_id, str):
        return None
    r = resume_id.strip()
    if kind == "bob":
        if _BOB_TASK_ID_RE.match(r):
            return r.lower()
        print(f"[CanvasStore] Warning: rejected malformed Bob task ID (len={len(r)}, shape={'hex' if r.isalnum() else 'mixed'})")
        return None
    elif kind == "claude":
        if _CLAUDE_SESSION_ID_RE.match(r):
            return r.lower()
        print(f"[CanvasStore] Warning: rejected malformed Claude session UUID (len={len(r)}, shape={'uuid-like' if '-' in r else 'no-dashes'})")
        return None
    return None

def rects_intersect(cx: int, cy: int, cw: int, ch: int,
                    min_rx: int, max_rx: int, min_ry: int, max_ry: int) -> bool:
    """True if the card rect (cx, cy, cw, ch) overlaps or touches the marquee rect."""
    return not (cx + cw < min_rx or cx > max_rx or cy + ch < min_ry or cy > max_ry)

def clamp_group_offset(origins: Dict[str, Tuple[int, int]], offset_x: float, offset_y: float) -> Tuple[int, int]:
    """Clamps a group drag offset so no card in the group moves to negative canvas coordinates."""
    if not origins:
        return (0, 0)
    min_start_x = min(x for x, _ in origins.values())
    min_start_y = min(y for _, y in origins.values())
    return (int(max(-min_start_x, offset_x)), int(max(-min_start_y, offset_y)))

def clean_proc_cwd(pid: int) -> Optional[str]:
    """Reads /proc/<pid>/cwd, strips ' (deleted)' suffix, and validates directory existence."""
    try:
        raw_path = os.readlink(f"/proc/{pid}/cwd")
        if raw_path.endswith(" (deleted)"):
            raw_path = raw_path[:-10]
        if os.path.isabs(raw_path) and os.path.isdir(raw_path):
            return os.path.realpath(raw_path)
    except Exception:
        pass
    return None

def parse_iso_ts(ts_str: Optional[str]) -> float:
    """Parses ISO 8601 UTC timestamp to epoch float."""
    if not ts_str:
        return 0.0
    try:
        return time.mktime(time.strptime(ts_str, "%Y-%m-%dT%H:%M:%SZ"))
    except Exception:
        return 0.0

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
                    self.last_saved = str(data.get("last_saved") or now_iso)

                    self.sessions = {}
                    migrated = False

                    for raw_k, v in raw_sessions.items():
                        if not isinstance(v, dict):
                            continue
                        name = str(raw_k).strip()
                        if not name:
                            continue

                        last_seen_str = str(v.get("last_seen") or now_iso)
                        last_seen_ts = parse_iso_ts(last_seen_str)

                        # 14-day garbage collection
                        if last_seen_ts > 0 and (now - last_seen_ts > PRUNE_AGE_SECONDS):
                            migrated = True
                            continue

                        # Strict kind & source parsing (never guess from name)
                        if raw_version < 3:
                            # Pre-existing legacy entries: mark unverified on both kind and cwd
                            raw_k_str = str(v.get("kind") or "")
                            if raw_k_str in ("bob", "claude"):
                                kind = raw_k_str
                                kind_source = "observed"
                            elif raw_k_str in ("manual", "shell", "shell-command"):
                                kind = "shell"
                                kind_source = "observed"
                            else:
                                kind = "unknown"
                                kind_source = "unknown"
                            cwd_verified = False
                            cwd = str(v.get("cwd")) if v.get("cwd") and os.path.isabs(str(v.get("cwd"))) else None
                            res_id = validate_resume_id(kind, v.get("resume_id"))
                            migrated = True
                        else:
                            kind, kind_source = sanitize_kind(v.get("kind"))
                            if v.get("kind_source") in ("observed", "unknown"):
                                kind_source = v.get("kind_source")
                            cwd_verified = bool(v.get("cwd_verified", False))
                            cwd = str(v.get("cwd")) if v.get("cwd") and os.path.isabs(str(v.get("cwd"))) else None
                            res_id = validate_resume_id(kind, v.get("resume_id"))

                        closed = bool(v.get("closed_by_user", False))

                        self.sessions[name] = {
                            "x": max(0, int(v.get("x", 0))),
                            "y": max(0, int(v.get("y", 0))),
                            "kind": kind,
                            "kind_source": kind_source,
                            "cwd": cwd,
                            "cwd_verified": cwd_verified,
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
        self.last_saved = now_iso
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
            "kind_source": "unknown",
            "cwd": None,
            "cwd_verified": False,
            "resume_id": None,
            "last_seen": now_iso,
            "closed_by_user": False
        })
        entry["x"] = clamped_x
        entry["y"] = clamped_y
        entry["last_seen"] = now_iso
        self.save()

    def save_positions(self, positions: Dict[str, Tuple[int, int]]):
        """Persists several card coordinates with a single atomic write of canvas.json."""
        now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        changed = False
        for name, (x, y) in positions.items():
            if not name or not name.strip():
                continue
            name = name.strip()
            entry = self.sessions.setdefault(name, {
                "x": 0,
                "y": 0,
                "kind": "unknown",
                "kind_source": "unknown",
                "cwd": None,
                "cwd_verified": False,
                "resume_id": None,
                "last_seen": now_iso,
                "closed_by_user": False
            })
            entry["x"] = max(0, int(x))
            entry["y"] = max(0, int(y))
            entry["last_seen"] = now_iso
            changed = True
        if changed:
            self.save()

    def sync_session_metadata(self, sdata: dict):
        """Records metadata (kind, cwd, resume_id, closed_by_user) strictly from observed live session data."""
        name = sdata.get("name") or sdata.get("id")
        name_locked = sdata.get("name_locked", False)
        if not name or not name_locked:
            return
        name = str(name).strip()
        now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

        raw_k = sdata.get("agent_kind") or sdata.get("kind")
        kind, kind_source = sanitize_kind(raw_k)

        # Resolve verified cwd (from sdata or /proc/<pid>/cwd)
        raw_cwd = sdata.get("cwd")
        pid = sdata.get("pid")
        verified_cwd = None
        if raw_cwd and os.path.isabs(raw_cwd) and os.path.isdir(raw_cwd):
            verified_cwd = os.path.realpath(raw_cwd)
        elif pid and isinstance(pid, int) and pid > 0:
            verified_cwd = clean_proc_cwd(pid)

        if name not in self.sessions:
            entry = {
                "x": None,
                "y": None,
                "kind": kind,
                "kind_source": kind_source,
                "cwd": verified_cwd,
                "cwd_verified": bool(verified_cwd is not None),
                "resume_id": None,
                "last_seen": now_iso,
                "closed_by_user": False
            }
            self.sessions[name] = entry
        else:
            entry = self.sessions[name]

        if kind != "unknown":
            entry["kind"] = kind
            entry["kind_source"] = "observed"

        if verified_cwd:
            entry["cwd"] = verified_cwd
            entry["cwd_verified"] = True

        res_id = validate_resume_id(entry["kind"], sdata.get("resume_id"))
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

    def delete_session(self, name: str):
        if not name:
            return
        name = name.strip()
        if name in self.sessions:
            del self.sessions[name]
            self.save()

    def get_position(self, name: str) -> Optional[Tuple[int, int]]:
        if not name:
            return None
        c = self.sessions.get(name.strip())
        if c and c.get("x") is not None and c.get("y") is not None:
            return (int(c["x"]), int(c["y"]))
        return None

    def get_restorable_sessions(self) -> List[Dict[str, Any]]:
        """Returns sessions eligible for crash recovery according to Chrome crash rule:

        Must be:
        1. closed_by_user is False (not cleanly closed by user)
        2. kind_source == 'observed'
        3. cwd_verified is True and cwd is not None
        4. kind in ('bob', 'claude', 'shell')
        """
        res = []
        for name, item in self.sessions.items():
            if item.get("closed_by_user", False):
                continue
            if item.get("kind_source") != "observed":
                continue
            if not item.get("cwd_verified", False) or not item.get("cwd"):
                continue
            if item.get("kind") not in ("bob", "claude", "shell"):
                continue

            res.append({"name": name, **item})
        return res

    def allocate_slot_for_session(self, name: str, existing_placed: Dict[str, Tuple[int, int]]) -> Tuple[int, int]:
        """Returns saved coordinate if already placed, or finds the first non-overlapping free slot on the canvas."""
        pos = self.get_position(name)
        if pos is not None:
            return pos

        def overlaps(x1: int, y1: int, x2: int, y2: int) -> bool:
            return not (x1 + CARD_WIDTH + CARD_MARGIN_X <= x2 or
                        x2 + CARD_WIDTH + CARD_MARGIN_X <= x1 or
                        y1 + CARD_HEIGHT + CARD_MARGIN_Y <= y2 or
                        y2 + CARD_HEIGHT + CARD_MARGIN_Y <= y1)

        slot_idx = 0
        while True:
            col = slot_idx % INBOX_COLS
            row = slot_idx // INBOX_COLS
            cand_x = CARD_MARGIN_X + col * (CARD_WIDTH + CARD_MARGIN_X)
            cand_y = CARD_MARGIN_Y + row * (CARD_HEIGHT + CARD_MARGIN_Y)

            # Check geometric collision with all currently placed cards
            if not any(overlaps(cand_x, cand_y, px, py) for px, py in existing_placed.values()):
                now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                entry = self.sessions.setdefault(name, {
                    "x": cand_x,
                    "y": cand_y,
                    "kind": "unknown",
                    "kind_source": "unknown",
                    "cwd": None,
                    "cwd_verified": False,
                    "resume_id": None,
                    "last_seen": now_iso,
                    "closed_by_user": False
                })
                entry["x"] = cand_x
                entry["y"] = cand_y
                self.save()
                return (cand_x, cand_y)
            slot_idx += 1
