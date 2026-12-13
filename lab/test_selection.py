#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for multi-card rectangle selection math, group drag clamping, and batch position persistence."""

import json
import os
import shutil
import tempfile
import unittest

from hud.canvas_store import (CanvasStore, CARD_WIDTH, CARD_HEIGHT,
                              rects_intersect, clamp_group_offset)


class TestMarqueeIntersection(unittest.TestCase):
    def hit(self, cx, cy, rect):
        return rects_intersect(cx, cy, CARD_WIDTH, CARD_HEIGHT, *rect)

    def test_marquee_fully_enclosing_card(self):
        self.assertTrue(self.hit(100, 100, (0, 1000, 0, 1000)))

    def test_marquee_partially_overlapping_card(self):
        # (min_x, max_x, min_y, max_y) clipping only the card's top-left corner
        self.assertTrue(self.hit(100, 100, (50, 120, 50, 120)))

    def test_marquee_inside_card(self):
        self.assertTrue(self.hit(100, 100, (150, 160, 150, 160)))

    def test_marquee_disjoint_in_each_direction(self):
        self.assertFalse(self.hit(100, 100, (0, 50, 0, 1000)))                  # left of card
        self.assertFalse(self.hit(100, 100, (100 + CARD_WIDTH + 1, 900, 0, 1000)))  # right of card
        self.assertFalse(self.hit(100, 100, (0, 1000, 0, 50)))                  # above card
        self.assertFalse(self.hit(100, 100, (0, 1000, 100 + CARD_HEIGHT + 1, 900)))  # below card

    def test_marquee_touching_edge_counts_as_hit(self):
        self.assertTrue(self.hit(100, 100, (100 + CARD_WIDTH, 900, 0, 1000)))


class TestGroupDragClamping(unittest.TestCase):
    ORIGINS = {"a": (20, 30), "b": (300, 10), "c": (600, 200)}

    def test_positive_offset_is_unchanged(self):
        self.assertEqual(clamp_group_offset(self.ORIGINS, 50.7, 40.2), (50, 40))

    def test_negative_offset_clamped_by_leftmost_card(self):
        dx, dy = clamp_group_offset(self.ORIGINS, -500, 0)
        self.assertEqual((dx, dy), (-20, 0))
        self.assertTrue(all(x + dx >= 0 for x, _ in self.ORIGINS.values()))

    def test_negative_offset_clamped_by_topmost_card(self):
        dx, dy = clamp_group_offset(self.ORIGINS, 0, -500)
        self.assertEqual((dx, dy), (0, -10))
        self.assertTrue(all(y + dy >= 0 for _, y in self.ORIGINS.values()))

    def test_axes_clamp_independently_and_preserve_relative_offsets(self):
        dx, dy = clamp_group_offset(self.ORIGINS, -1000, -1000)
        moved = {n: (x + dx, y + dy) for n, (x, y) in self.ORIGINS.items()}
        self.assertEqual(min(x for x, _ in moved.values()), 0)
        self.assertEqual(min(y for _, y in moved.values()), 0)
        self.assertEqual(moved["b"][0] - moved["a"][0], 300 - 20)
        self.assertEqual(moved["c"][1] - moved["a"][1], 200 - 30)

    def test_empty_group(self):
        self.assertEqual(clamp_group_offset({}, -5, -5), (0, 0))


class TestSavePositions(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.canvas_file = os.path.join(self.temp_dir, "canvas.json")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_batch_persists_all_positions_across_reload(self):
        store = CanvasStore(self.canvas_file)
        store.save_positions({"a": (10, 20), "b": (300, 40), "c": (5, 500)})

        reloaded = CanvasStore(self.canvas_file)
        self.assertEqual(reloaded.get_position("a"), (10, 20))
        self.assertEqual(reloaded.get_position("b"), (300, 40))
        self.assertEqual(reloaded.get_position("c"), (5, 500))

    def test_batch_clamps_negative_coordinates(self):
        store = CanvasStore(self.canvas_file)
        store.save_positions({"a": (-15, -3)})
        self.assertEqual(store.get_position("a"), (0, 0))

    def test_batch_writes_once_and_leaves_no_tmp_file(self):
        store = CanvasStore(self.canvas_file)
        saves = []
        original_save = store.save
        store.save = lambda: (saves.append(1), original_save())[1]
        store.save_positions({"a": (1, 1), "b": (2, 2)})
        self.assertEqual(len(saves), 1)
        self.assertFalse(os.path.exists(self.canvas_file + ".tmp"))
        with open(self.canvas_file, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["version"], 3)

    def test_batch_preserves_existing_session_metadata(self):
        store = CanvasStore(self.canvas_file)
        store.sessions["a"] = {
            "x": 0, "y": 0, "kind": "bob", "kind_source": "observed", "cwd": "/tmp",
            "cwd_verified": True, "resume_id": None, "last_seen": "2026-01-01T00:00:00Z",
            "closed_by_user": False,
        }
        store.save_positions({"a": (70, 80)})
        entry = store.sessions["a"]
        self.assertEqual((entry["x"], entry["y"]), (70, 80))
        self.assertEqual(entry["kind"], "bob")
        self.assertTrue(entry["cwd_verified"])

    def test_empty_batch_does_not_write(self):
        store = CanvasStore(self.canvas_file)
        store.save_positions({})
        self.assertFalse(os.path.exists(self.canvas_file))


if __name__ == "__main__":
    unittest.main()
