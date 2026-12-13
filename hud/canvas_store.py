# -*- coding: utf-8 -*-
"""Agent Mission Control — Canvas Manifest & Coordinate Store.

Persists (x, y) spatial coordinates and session restore metadata in ~/.config/agent-hub/canvas.json.
Coordinates and restore manifests are strictly keyed on session NAME (stable across restarts).
Schema Version 2 supports session manifests with automatic in-place v1 upconversion.
"""
import os
import json
import time
from typing import Dict, Tuple, Optional, List, Any

CONFIG_DIR = os.path.expanduser("~/.config/agent-hub")
CANVAS_FILE = os.path.join(CONFIG_DIR, "canvas.json")

CARD_WIDTH = 240
CARD_HEIGHT = 100
CARD_MARGIN_X = 20
CARD_MARGIN_Y = 20
INBOX_COLS = 7

class CanvasStore:
    def __init__(self, file_path: str = CANVAS_FILE):
        self.file_path = file_path
        os.makedirs(os.path.dirname(self.file_path), exist_ok=True)
        self.version = 2
        self.sessions: Dict[str, Dict[str, Any]] = {}
        self.load()

    def load(self) -> Dict[str, Dict[str, Any]]:
        if os.path.exists(self.file_path) and os.path.getsize(self.file_path) > 0:
            try:
                with open(self.file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        # Detect v2 manifest format
                        if data.get("version") == 2 and "sessions" in data and isinstance(data["sessions"], dict):
                            self.sessions = {}
                            for k, v in data["sessions"].items():
                                if isinstance(v, dict):
                                    self.sessions[str(k).strip()] = {
                                        "x": max(0, int(v.get("x", 0))),
                                        "y": max(0, int(v.get("y", 0))),
                                        "kind": str(v.get("kind", "agent")),
                                        "cwd": str(v.get("cwd", os.path.expanduser("~"))),
                                        "command": v.get("command"),
                                        "last_seen": str(v.get("last_seen") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())),
                                        "restore": bool(v.get("restore", True))
                                    }
                            return self.sessions
                        else:
                            # In-place v1 upconversion (flat name -> {x,y} map)
                            now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
                            self.sessions = {}
                            for k, v in data.items():
                                if isinstance(v, dict) and "x" in v and "y" in v:
                                    self.sessions[str(k).strip()] = {
                                        "x": max(0, int(v.get("x", 0))),
                                        "y": max(0, int(v.get("y", 0))),
                                        "kind": str(v.get("kind", "agent")),
                                        "cwd": str(v.get("cwd", os.path.expanduser("~"))),
                                        "command": v.get("command"),
                                        "last_seen": str(v.get("last_seen") or now_iso),
                                        "restore": bool(v.get("restore", True))
                                    }
                            self.save()
                            return self.sessions
            except Exception as e:
                print(f"[CanvasStore] Error loading canvas.json: {e}")
        self.sessions = {}
        return self.sessions

    def save(self):
        tmp_file = f"{self.file_path}.tmp"
        try:
            payload = {
                "version": 2,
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
            "kind": "agent",
            "cwd": os.path.expanduser("~"),
            "command": None,
            "last_seen": now_iso,
            "restore": True
        })
        entry["x"] = clamped_x
        entry["y"] = clamped_y
        entry["last_seen"] = now_iso
        self.save()

    def sync_session_metadata(self, sdata: dict):
        """Records metadata (kind, cwd, command) for user-assigned named sessions."""
        name = sdata.get("name") or sdata.get("id")
        name_locked = sdata.get("name_locked", False)
        if not name or not name_locked:
            return
        name = str(name).strip()
        now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())

        entry = self.sessions.setdefault(name, {
            "x": CARD_MARGIN_X,
            "y": CARD_MARGIN_Y,
            "kind": sdata.get("agent_kind") or sdata.get("kind", "agent"),
            "cwd": sdata.get("cwd", os.path.expanduser("~")),
            "command": None,
            "last_seen": now_iso,
            "restore": True
        })
        if sdata.get("agent_kind") or sdata.get("kind"):
            entry["kind"] = sdata.get("agent_kind") or sdata.get("kind")
        if sdata.get("cwd"):
            entry["cwd"] = sdata.get("cwd")
        entry["last_seen"] = now_iso
        self.save()

    def get_position(self, name: str) -> Optional[Tuple[int, int]]:
        if not name:
            return None
        c = self.sessions.get(name.strip())
        if c:
            return (c["x"], c["y"])
        return None

    def get_restorable_sessions(self) -> List[Dict[str, Any]]:
        """Returns all named sessions marked for restore."""
        res = []
        for name, item in self.sessions.items():
            if item.get("restore", True):
                res.append({"name": name, **item})
        return res

    def allocate_slot_for_session(self, name: str, existing_placed: Dict[str, Tuple[int, int]]) -> Tuple[int, int]:
        """Returns saved coordinate or computes an unoccupied grid slot in the inbox area."""
        pos = self.get_position(name)
        if pos is not None:
            return pos

        # Compute next free grid slot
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
