# -*- coding: utf-8 -*-
"""Agent Attention Hub — Canvas Coordinate Store.

Persists (x, y) spatial coordinates for named sessions in ~/.config/agent-hub/canvas.json.
Coordinates are strictly keyed on session NAME (stable across PID/ID restarts).
"""
import os
import json
from typing import Dict, Tuple, Optional, List

CONFIG_DIR = os.path.expanduser("~/.config/agent-hub")
CANVAS_FILE = os.path.join(CONFIG_DIR, "canvas.json")

CARD_WIDTH = 300
CARD_HEIGHT = 160
CARD_MARGIN_X = 24
CARD_MARGIN_Y = 24
INBOX_COLS = 5

class CanvasStore:
    def __init__(self, file_path: str = CANVAS_FILE):
        self.file_path = file_path
        os.makedirs(os.path.dirname(self.file_path), exist_ok=True)
        self.coords: Dict[str, Dict[str, int]] = {}
        self.load()

    def load(self) -> Dict[str, Dict[str, int]]:
        if os.path.exists(self.file_path) and os.path.getsize(self.file_path) > 0:
            try:
                with open(self.file_path, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    if isinstance(data, dict):
                        # Clamping coordinates to >= 0
                        self.coords = {
                            str(k): {
                                "x": max(0, int(v.get("x", 0))),
                                "y": max(0, int(v.get("y", 0)))
                            }
                            for k, v in data.items()
                            if isinstance(v, dict) and "x" in v and "y" in v
                        }
                        return self.coords
            except Exception as e:
                print(f"[CanvasStore] Error loading canvas.json: {e}")
        self.coords = {}
        return self.coords

    def save(self):
        tmp_file = f"{self.file_path}.tmp"
        try:
            with open(tmp_file, "w", encoding="utf-8") as f:
                json.dump(self.coords, f, indent=2)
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
        self.coords[name] = {"x": clamped_x, "y": clamped_y}
        self.save()

    def get_position(self, name: str) -> Optional[Tuple[int, int]]:
        if not name:
            return None
        c = self.coords.get(name.strip())
        if c:
            return (c["x"], c["y"])
        return None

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
