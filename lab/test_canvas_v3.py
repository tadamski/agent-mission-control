#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for CanvasStore Schema v3 upgrade, kind sanitization, resume_id validation, and pruning."""

import unittest
import os
import json
import time
import tempfile
import shutil

from hud.canvas_store import CanvasStore, sanitize_kind, validate_resume_id


class TestCanvasStoreV3(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.canvas_file = os.path.join(self.temp_dir, "canvas.json")

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_sanitize_kind(self):
        self.assertEqual(sanitize_kind("bob"), "bob")
        self.assertEqual(sanitize_kind("claude"), "claude")
        self.assertEqual(sanitize_kind("manual"), "shell")
        self.assertEqual(sanitize_kind("shell-command"), "shell")
        self.assertEqual(sanitize_kind("agent", name="hub architect"), "bob")
        self.assertEqual(sanitize_kind("agent", name="hub oracle"), "claude")
        self.assertEqual(sanitize_kind("agent", name="wildfly tests"), "shell")
        self.assertEqual(sanitize_kind("agent", name="random-mystery"), "unknown")

    def test_validate_resume_id(self):
        # Bob: strictly 32-char hex
        valid_bob = "3c7added5e6e586cda15e5f29d716834"
        self.assertEqual(validate_resume_id("bob", valid_bob), valid_bob.lower())
        self.assertIsNone(validate_resume_id("bob", "215704"))  # numeric id rejected
        self.assertIsNone(validate_resume_id("bob", "short-hex"))

        # Claude: strictly canonical UUID
        valid_claude = "3b04fa5e-b86b-432a-b614-5b955c611580"
        self.assertEqual(validate_resume_id("claude", valid_claude), valid_claude.lower())
        self.assertIsNone(validate_resume_id("claude", "215704"))  # numeric id rejected
        self.assertIsNone(validate_resume_id("claude", valid_bob))  # 32-char hex rejected for Claude

        # Shell: always None
        self.assertIsNone(validate_resume_id("shell", valid_bob))
        self.assertIsNone(validate_resume_id("shell", None))

    def test_v1_and_v2_migration_and_pruning(self):
        now = time.time()
        now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
        old_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 20 * 86400))  # 20 days ago

        legacy_data = {
            "version": 2,
            "sessions": {
                "abc": {  # Junk entry -> should be dropped
                    "x": 10, "y": 10, "kind": "agent", "cwd": "/home/tomek", "last_seen": now_iso
                },
                "stale-session": {  # Older than 14 days -> should be pruned
                    "x": 20, "y": 20, "kind": "bob", "cwd": "/tmp", "last_seen": old_iso
                },
                "hub architect": {
                    "x": 100, "y": 50, "kind": "bob", "cwd": "/home/tomek/workspace/bob-notify-hub",
                    "resume_id": "3c7added5e6e586cda15e5f29d716834", "last_seen": now_iso
                },
                "wildfly tests": {
                    "x": 200, "y": 100, "kind": "manual", "cwd": "/home/tomek/wildfly", "last_seen": now_iso
                }
            }
        }

        with open(self.canvas_file, "w", encoding="utf-8") as f:
            json.dump(legacy_data, f)

        store = CanvasStore(self.canvas_file)
        self.assertEqual(store.version, 3)
        self.assertNotIn("abc", store.sessions)
        self.assertNotIn("stale-session", store.sessions)
        self.assertIn("hub architect", store.sessions)
        self.assertIn("wildfly tests", store.sessions)

        arch = store.sessions["hub architect"]
        self.assertEqual(arch["kind"], "bob")
        self.assertEqual(arch["cwd"], "/home/tomek/workspace/bob-notify-hub")
        self.assertEqual(arch["resume_id"], "3c7added5e6e586cda15e5f29d716834")

        wf = store.sessions["wildfly tests"]
        self.assertEqual(wf["kind"], "shell")
        self.assertEqual(wf["cwd"], "/home/tomek/wildfly")
        self.assertIsNone(wf["resume_id"])

    def test_sync_session_metadata(self):
        store = CanvasStore(self.canvas_file)
        sdata = {
            "name": "hub oracle",
            "name_locked": True,
            "agent_kind": "claude",
            "cwd": "/home/tomek/workspace/bob-notify-hub",
            "resume_id": "3b04fa5e-b86b-432a-b614-5b955c611580"
        }
        store.sync_session_metadata(sdata)
        self.assertIn("hub oracle", store.sessions)
        oracle = store.sessions["hub oracle"]
        self.assertEqual(oracle["kind"], "claude")
        self.assertEqual(oracle["cwd"], "/home/tomek/workspace/bob-notify-hub")
        self.assertEqual(oracle["resume_id"], "3b04fa5e-b86b-432a-b614-5b955c611580")
        self.assertFalse(oracle["closed_by_user"])

        # Test mark_closed_by_user
        store.mark_closed_by_user("hub oracle", True)
        self.assertTrue(store.sessions["hub oracle"]["closed_by_user"])
        # Should not be in restorable sessions when closed_by_user is True
        restorable = store.get_restorable_sessions()
        self.assertNotIn("hub oracle", [r["name"] for r in restorable])


if __name__ == "__main__":
    unittest.main()
