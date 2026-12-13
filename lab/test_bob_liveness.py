#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Unit tests for Bob DB task lease reconciliation in liveness.py."""

import unittest
import os
import sqlite3
import time
import tempfile
import shutil
from unittest.mock import patch

from hub.registry import SessionRegistry, RegisteredSession, WaitItem
from hub.liveness import reconcile_liveness, get_bob_active_pids


class TestBobLiveness(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.mkdtemp()
        self.bob_dir = os.path.join(self.temp_dir, ".bob", "db")
        os.makedirs(self.bob_dir, exist_ok=True)
        self.db_path = os.path.join(self.bob_dir, "bob.db")

        # Initialize mock bob.db schema
        conn = sqlite3.connect(self.db_path)
        cur = conn.cursor()
        cur.execute("""
            CREATE TABLE tasks (
                id TEXT PRIMARY KEY,
                status TEXT,
                locked_by TEXT,
                lock_lease_until INTEGER
            );
        """)
        conn.commit()
        conn.close()

    def tearDown(self):
        shutil.rmtree(self.temp_dir, ignore_errors=True)

    def test_bob_reconciliation_working_vs_idle(self):
        my_pid = os.getpid()

        registry = SessionRegistry()
        sess = RegisteredSession(
            id="test-bob-1",
            pid=my_pid,
            kind="agent",
            agent_kind="bob",
            group=None,
            name="bob-test",
            cwd="/tmp",
            tty=None,
            ptyxis_tab=None,
            scope=None,
            status="WORKING"
        )
        registry.sessions["test-bob-1"] = sess

        with patch("os.path.expanduser", return_value=self.db_path):
            # Case 1: No active lock in DB -> reconciles to IDLE
            reconcile_liveness(registry)
            self.assertEqual(sess.status, "IDLE")

            # Case 2: Active lock present for this PID -> reconciles to WORKING
            conn = sqlite3.connect(self.db_path)
            cur = conn.cursor()
            now_ms = int(time.time() * 1000)
            cur.execute(
                "INSERT INTO tasks (id, status, locked_by, lock_lease_until) VALUES (?, ?, ?, ?)",
                ("task-1", "running", f"cli:testhost:{my_pid}:uuid-123", now_ms + 60000)
            )
            conn.commit()
            conn.close()

            reconcile_liveness(registry)
            self.assertEqual(sess.status, "WORKING")

            # Case 3: Lease expired -> reconciles to IDLE
            conn = sqlite3.connect(self.db_path)
            cur = conn.cursor()
            cur.execute(
                "UPDATE tasks SET lock_lease_until = ? WHERE id = 'task-1'",
                (now_ms - 1000,)
            )
            conn.commit()
            conn.close()

            reconcile_liveness(registry)
            self.assertEqual(sess.status, "IDLE")

            # Case 4: Outstanding wait item present -> preserves WAITING regardless of DB
            sess.outstanding_waits["execute_command"] = [{
                "correlation_id": "call_1",
                "wait_type": "permission",
                "tool_name": "execute_command",
                "summary": "make test",
                "created_ts": time.time()
            }]
            sess.status = "WAITING"
            reconcile_liveness(registry)
            self.assertEqual(sess.status, "WAITING")


if __name__ == "__main__":
    unittest.main()
