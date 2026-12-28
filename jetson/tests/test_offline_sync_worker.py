from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jetson.p11.offline_sync_worker import load_queue_events, sync_queue


class OfflineSyncWorkerTests(unittest.TestCase):
    def test_load_queue_reads_rotated_and_skips_corrupt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            q = Path(tmp) / "offline_queue.jsonl"
            q_rot = Path(f"{q}.1")
            q_rot.write_text(json.dumps({"eventId": "EVT-ROT-1"}) + "\n", encoding="utf-8")
            q.write_text(
                "not-json\n" + json.dumps({"eventId": "EVT-CUR-2"}) + "\n",
                encoding="utf-8",
            )

            events, corrupt = load_queue_events(q)
            self.assertEqual([e["eventId"] for e in events], ["EVT-ROT-1", "EVT-CUR-2"])
            self.assertEqual(corrupt, ["not-json"])

    def test_sync_queue_removes_file_when_all_synced(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            q = Path(tmp) / "offline_queue.jsonl"
            q.write_text(
                json.dumps({"eventId": "EVT-1"}) + "\n" + json.dumps({"eventId": "EVT-2"}) + "\n",
                encoding="utf-8",
            )

            with patch("jetson.p11.offline_sync_worker.post_batch_with_retry", return_value=True):
                summary = sync_queue("http://127.0.0.1:5081", "jetson-nano-b01", q, batch_size=1)

            self.assertEqual(summary["loaded"], 2)
            self.assertEqual(summary["synced"], 2)
            self.assertEqual(summary["failed"], 0)
            self.assertFalse(q.exists())

    def test_sync_queue_retains_failed_events(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            q = Path(tmp) / "offline_queue.jsonl"
            q.write_text(json.dumps({"eventId": "EVT-FAIL"}) + "\n", encoding="utf-8")

            with patch("jetson.p11.offline_sync_worker.post_batch_with_retry", return_value=False):
                summary = sync_queue("http://127.0.0.1:5081", "jetson-nano-b01", q, max_retries=1)

            self.assertEqual(summary["failed"], 1)
            self.assertTrue(q.exists())
            self.assertIn("EVT-FAIL", q.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
