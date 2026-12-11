# -*- coding: utf-8 -*-
"""E2E Canvas Verification Test."""
import os
import sys
import json
import tempfile

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from hud.canvas_store import CanvasStore

def test_canvas_store_workflow():
    print("=== Testing 2D Canvas Coordinate Store Workflow ===")
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tf:
        tmp_path = tf.name

    try:
        store = CanvasStore(tmp_path)
        
        # 1. Place 3 real-world named sessions
        store.save_position("Upstream WildFly", 40, 50)
        store.save_position("EAP7-2063 Tests", 400, 50)
        store.save_position("Hub Implementer", 40, 260)

        # 2. Reload store from disk
        store2 = CanvasStore(tmp_path)
        assert store2.get_position("Upstream WildFly") == (40, 50)
        assert store2.get_position("EAP7-2063 Tests") == (400, 50)
        assert store2.get_position("Hub Implementer") == (40, 260)
        print("Persistence and reload: ✓ PASS")

        # 3. Test clamping on negative values
        store2.save_position("Corrupt Pos", -100, -200)
        store3 = CanvasStore(tmp_path)
        assert store3.get_position("Corrupt Pos") == (0, 0)
        print("Coordinate clamping (>=0): ✓ PASS")

        # 4. Test Inbox auto-placement for new unpositioned session
        placed = {k: (v["x"], v["y"]) for k, v in store3.coords.items()}
        new_slot = store3.allocate_slot_for_session("New Spawned Agent", placed)
        assert new_slot[0] >= 0 and new_slot[1] >= 0
        print(f"Auto-placement for new session: {new_slot} ✓ PASS")

        print("=== All Canvas Store Tests Passed Successfully ===")
    finally:
        if os.path.exists(tmp_path):
            os.remove(tmp_path)

if __name__ == "__main__":
    test_canvas_store_workflow()
