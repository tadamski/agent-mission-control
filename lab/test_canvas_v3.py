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

    def test_sanitize_kind_no_name_guessing(self):
        # Strict mapping only from observed agent kind; never guess from name substrings
        self.assertEqual(sanitize_kind("bob"), ("bob", "observed"))
        self.assertEqual(sanitize_kind("claude"), ("claude", "observed"))
        self.assertEqual(sanitize_kind("manual"), ("shell", "observed"))
        self.assertEqual(sanitize_kind("shell-command"), ("shell", "observed"))
        self.assertEqual(sanitize_kind("shell"), ("shell", "observed"))
        self.assertEqual(sanitize_kind("agent"), ("unknown", "unknown"))
        self.assertEqual(sanitize_kind(None), ("unknown", "unknown"))

    def test_validate_resume_id(self):
        # Bob: strictly 32-char hex
        valid_bob = "3c7added5e6e586cda15e5f29d716834"
        self.assertEqual(validate_resume_id("bob", valid_bob), valid_bob.lower())
        self.assertIsNone(validate_resume_id("bob", "215704"))  # numeric id rejected with warning
        self.assertIsNone(validate_resume_id("bob", "short-hex"))

        # Claude: strictly canonical UUID
        valid_claude = "3b04fa5e-b86b-432a-b614-5b955c611580"
        self.assertEqual(validate_resume_id("claude", valid_claude), valid_claude.lower())
        self.assertIsNone(validate_resume_id("claude", "215704"))  # numeric id rejected
        self.assertIsNone(validate_resume_id("claude", valid_bob))  # 32-char hex rejected for Claude

        # Shell: always None
        self.assertIsNone(validate_resume_id("shell", valid_bob))
        self.assertIsNone(validate_resume_id("shell", None))

    def test_v1_and_v2_migration_marks_unverified(self):
        now = time.time()
        now_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
        old_iso = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now - 20 * 86400))  # 20 days ago

        legacy_data = {
            "version": 2,
            "sessions": {
                "stale-session": {  # Older than 14 days -> should be pruned
                    "x": 20, "y": 20, "kind": "bob", "cwd": "/tmp", "last_seen": old_iso
                },
                "legacy-agent": {  # Legacy entry -> kind becomes unknown, cwd_verified becomes False
                    "x": 100, "y": 50, "kind": "agent", "cwd": "/home/tomek", "last_seen": now_iso
                },
                "legacy-shell": {
                    "x": 200, "y": 100, "kind": "manual", "cwd": "/home/tomek/wildfly", "last_seen": now_iso
                }
            }
        }

        with open(self.canvas_file, "w", encoding="utf-8") as f:
            json.dump(legacy_data, f)

        store = CanvasStore(self.canvas_file)
        self.assertEqual(store.version, 3)
        self.assertNotIn("stale-session", store.sessions)
        self.assertIn("legacy-agent", store.sessions)
        self.assertIn("legacy-shell", store.sessions)

        # Legacy agent has unknown kind and unverified cwd
        la = store.sessions["legacy-agent"]
        self.assertEqual(la["kind"], "unknown")
        self.assertEqual(la["kind_source"], "unknown")
        self.assertFalse(la["cwd_verified"])

        # Legacy shell has unverified cwd
        ls = store.sessions["legacy-shell"]
        self.assertEqual(ls["kind"], "shell")
        self.assertEqual(ls["kind_source"], "observed")
        self.assertFalse(ls["cwd_verified"])

        # Both must be EXCLUDED from restorable sessions because cwd is not verified
        self.assertEqual(len(store.get_restorable_sessions()), 0)

    def test_sync_session_metadata_and_restorable_gates(self):
        store = CanvasStore(self.canvas_file)
        # 1. Sync live Claude session with verified CWD and UUID
        store.sync_session_metadata({
            "name": "hub oracle",
            "name_locked": True,
            "agent_kind": "claude",
            "cwd": self.temp_dir,  # valid absolute directory
            "resume_id": "3b04fa5e-b86b-432a-b614-5b955c611580"
        })
        self.assertIn("hub oracle", store.sessions)
        oracle = store.sessions["hub oracle"]
        self.assertEqual(oracle["kind"], "claude")
        self.assertEqual(oracle["kind_source"], "observed")
        self.assertTrue(oracle["cwd_verified"])
        self.assertEqual(oracle["resume_id"], "3b04fa5e-b86b-432a-b614-5b955c611580")
        self.assertFalse(oracle["closed_by_user"])

        # Should be eligible for restore
        restorable = store.get_restorable_sessions()
        self.assertEqual(len(restorable), 1)
        self.assertEqual(restorable[0]["name"], "hub oracle")

        # 2. Mark closed_by_user -> immediately drops from restorable
        store.mark_closed_by_user("hub oracle", True)
        self.assertTrue(store.sessions["hub oracle"]["closed_by_user"])
        self.assertEqual(len(store.get_restorable_sessions()), 0)


if __name__ == "__main__":
    unittest.main()
