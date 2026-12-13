#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for HUD Directory Path Tab Completion."""
import os
import sys
import tempfile
import unittest

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from hud.path_completion import (complete_directory_path, get_directory_completion_state,
                                 find_matching_directories, recent_workspaces)


class TestPathCompletion(unittest.TestCase):
    def test_empty_and_whitespace(self):
        res = complete_directory_path("")
        self.assertTrue(res in ("~/workspace/", "~/"))

        res_space = complete_directory_path("   ")
        self.assertTrue(res_space in ("~/workspace/", "~/"))

    def test_tilde_expansion(self):
        res = complete_directory_path("~")
        self.assertEqual(res, "~/")

    def test_directory_completion_scenarios(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.makedirs(os.path.join(tmpdir, "EAP7-1051"))
            os.makedirs(os.path.join(tmpdir, "EAP7-1770"))
            os.makedirs(os.path.join(tmpdir, "EAP7-1824"))
            os.makedirs(os.path.join(tmpdir, "EAP8-2000"))
            os.makedirs(os.path.join(tmpdir, ".hidden-config"))
            with open(os.path.join(tmpdir, "EAP7-file.txt"), "w") as f:
                f.write("test file")

            # 1. Ambiguous match expands to longest common prefix
            res = complete_directory_path(os.path.join(tmpdir, "EAP7"))
            self.assertEqual(res, os.path.join(tmpdir, "EAP7-1"))

            # 2. Match already at common prefix returns None (no change)
            res = complete_directory_path(os.path.join(tmpdir, "EAP7-1"))
            self.assertIsNone(res)

            # 3. Unique directory match appends trailing slash
            res = complete_directory_path(os.path.join(tmpdir, "EAP8"))
            self.assertEqual(res, os.path.join(tmpdir, "EAP8-2000/"))

            # 4. Hidden directory ignored when prefix doesn't start with '.'
            res = complete_directory_path(tmpdir + "/")
            self.assertEqual(res, os.path.join(tmpdir, "EAP"))

            # 5. Hidden directory matched when prefix starts with '.'
            res = complete_directory_path(os.path.join(tmpdir, ".h"))
            self.assertEqual(res, os.path.join(tmpdir, ".hidden-config/"))

            # 6. Non-directory files are ignored
            res = complete_directory_path(os.path.join(tmpdir, "EAP7-f"))
            self.assertIsNone(res)

            # 7. Non-existent parent directory returns None
            res = complete_directory_path(os.path.join(tmpdir, "nonexistent", "foo"))
            self.assertIsNone(res)

    def test_symlink_directories(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            target_dir = os.path.join(tmpdir, "real_folder")
            target_file = os.path.join(tmpdir, "real_file.txt")
            os.makedirs(target_dir)
            with open(target_file, "w") as f:
                f.write("data")

            symlink_dir = os.path.join(tmpdir, "sym_dir")
            symlink_file = os.path.join(tmpdir, "sym_file")
            broken_symlink = os.path.join(tmpdir, "broken_sym")

            os.symlink(target_dir, symlink_dir)
            os.symlink(target_file, symlink_file)
            os.symlink(os.path.join(tmpdir, "does_not_exist"), broken_symlink)

            # Valid dir symlink should be completed
            res = complete_directory_path(os.path.join(tmpdir, "sym_d"))
            self.assertEqual(res, os.path.join(tmpdir, "sym_dir/"))

            # File symlink should be ignored
            res = complete_directory_path(os.path.join(tmpdir, "sym_f"))
            self.assertIsNone(res)

            # Broken symlink should be ignored
            res = complete_directory_path(os.path.join(tmpdir, "broken"))
            self.assertIsNone(res)


class TestCompletionState(unittest.TestCase):
    def test_ambiguous_candidates_without_common_prefix(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            for name in ("bob-notification-spike", "bob-notify-hub", "boms", "other"):
                os.makedirs(os.path.join(tmpdir, name))
            res = get_directory_completion_state(os.path.join(tmpdir, "bo"))
            self.assertEqual(res.candidates, ["bob-notification-spike/", "bob-notify-hub/", "boms/"])
            self.assertEqual(res.parent_dir_display, tmpdir + "/")
            self.assertIsNone(res.completed_text)  # common prefix "bo" adds nothing

    def test_ambiguous_with_extended_prefix(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            for name in ("EAP7-1051", "EAP7-1770"):
                os.makedirs(os.path.join(tmpdir, name))
            res = get_directory_completion_state(os.path.join(tmpdir, "EA"))
            self.assertEqual(res.completed_text, os.path.join(tmpdir, "EAP7-1"))
            self.assertEqual(len(res.candidates), 2)

    def test_unique_match(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            os.makedirs(os.path.join(tmpdir, "bob-notify-hub"))
            os.makedirs(os.path.join(tmpdir, "boms"))
            res = get_directory_completion_state(os.path.join(tmpdir, "bob-n"))
            self.assertEqual(res.candidates, ["bob-notify-hub/"])
            self.assertEqual(res.completed_text, os.path.join(tmpdir, "bob-notify-hub/"))

    def test_no_match(self):
        res = get_directory_completion_state("~/zzz-no-such-dir")
        self.assertEqual(res.candidates, [])
        self.assertIsNone(res.completed_text)

    def test_tilde_parent_preserved(self):
        res = get_directory_completion_state("~/w")
        if len(res.candidates) > 1:
            self.assertEqual(res.parent_dir_display, "~/")


class TestFuzzyQuickPick(unittest.TestCase):
    def test_substring_and_fuzzy_ranking(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            for name in ("bob-notify-hub", "bob-notification-spike", "notes", "other", ".hidden"):
                os.makedirs(os.path.join(tmpdir, name))
            with open(os.path.join(tmpdir, "notif-file"), "w") as f:
                f.write("x")
            res = find_matching_directories(os.path.join(tmpdir, "notif"))
            self.assertEqual(res, [os.path.join(tmpdir, "bob-notification-spike/"),
                                   os.path.join(tmpdir, "bob-notify-hub/")])
            # starts-with ranks before substring, fuzzy ranks last
            res = find_matching_directories(os.path.join(tmpdir, "no"))
            self.assertEqual([os.path.basename(r.rstrip("/")) for r in res],
                             ["notes", "bob-notification-spike", "bob-notify-hub"])
            res = find_matching_directories(os.path.join(tmpdir, "bnh"))
            self.assertEqual(res, [os.path.join(tmpdir, "bob-notify-hub/")])

    def test_trailing_slash_lists_children_without_hidden(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            for name in ("b", "a", ".hidden"):
                os.makedirs(os.path.join(tmpdir, name))
            res = find_matching_directories(tmpdir + "/")
            self.assertEqual(res, [os.path.join(tmpdir, "a/"), os.path.join(tmpdir, "b/")])
            self.assertEqual(len(find_matching_directories(tmpdir + "/", max_results=1)), 1)

    def test_missing_parent_and_tilde(self):
        self.assertEqual(find_matching_directories("/no/such/parent/x"), [])
        for r in find_matching_directories("~"):
            self.assertTrue(r.startswith("~/"))

    def test_recent_workspaces(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            old, new = os.path.join(tmpdir, "old"), os.path.join(tmpdir, "new")
            os.makedirs(old)
            os.makedirs(new)
            sessions = {
                "a": {"cwd": old, "last_event_ts": 1},
                "b": {"cwd": new, "last_event_ts": 5},
                "c": {"cwd": new, "last_event_ts": 3},
                "d": {"cwd": os.path.join(tmpdir, "gone"), "last_event_ts": 9},
                "e": {"cwd": "", "last_event_ts": 10},
            }
            self.assertEqual(recent_workspaces(sessions), [new + "/", old + "/"])
            self.assertEqual(recent_workspaces(sessions, limit=1), [new + "/"])


if __name__ == "__main__":
    unittest.main()
