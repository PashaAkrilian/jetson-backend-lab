from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import cv2
import numpy as np

from jetson.p13.replay_harness import (
    build_default_manifest,
    load_replay_manifest,
    main,
    run_replay,
)


class ReplayHarnessTests(unittest.TestCase):
    def test_load_manifest_valid_and_invalid(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            m_path = Path(tmp) / "manifest.json"
            m_path.write_text(
                json.dumps(
                    {
                        "runId": "RUN-R13",
                        "frames": [{"sampleCode": "WELL-A01", "syntheticMode": "normal"}],
                    }
                ),
                encoding="utf-8",
            )
            entries = load_replay_manifest(m_path)
            self.assertEqual(len(entries), 1)
            self.assertEqual(entries[0]["runId"], "RUN-R13")

            bad_path = Path(tmp) / "bad.json"
            bad_path.write_text(json.dumps({"frames": [{"syntheticMode": "normal"}]}), encoding="utf-8")
            with self.assertRaises(ValueError):
                load_replay_manifest(bad_path)

    def test_replay_with_real_image_and_offline_fallback(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            bright_path = tmp_dir / "bright.png"
            cv2.imwrite(str(bright_path), np.full((64, 64, 3), 252, dtype=np.uint8))

            entries = [
                {
                    "sampleCode": "WELL-A01",
                    "framePath": "bright.png",
                    "expectedDefect": "OVER_EXPOSED",
                    "gridRow": 0,
                    "gridCol": 0,
                }
            ]
            q_file = tmp_dir / "queue.jsonl"

            with patch("jetson.p13.replay_harness.send_batch", return_value=False):
                summary = run_replay(
                    entries,
                    run_id="RUN-R13",
                    device_id="jetson-nano-b01",
                    queue_file=q_file,
                    base_dir=tmp_dir,
                    dry_run=False,
                )

            self.assertEqual(summary["total"], 1)
            self.assertEqual(summary["failed"], 1)
            self.assertEqual(summary["matchedExpected"], 1)
            self.assertTrue(q_file.exists())
            queued = json.loads(q_file.read_text(encoding="utf-8").strip())
            self.assertEqual(queued["defectCode"], "OVER_EXPOSED")

    def test_default_manifest_dry_run_matches_all_expectations(self) -> None:
        entries = build_default_manifest("RUN-PG-01")
        summary = run_replay(entries, run_id="RUN-PG-01", device_id="jetson-nano-b01", dry_run=True)
        self.assertEqual(summary["total"], 4)
        self.assertEqual(summary["passed"], 1)
        self.assertEqual(summary["failed"], 3)
        self.assertEqual(summary["matchedExpected"], 4)
        self.assertEqual(main(["--dry-run"]), 0)


if __name__ == "__main__":
    unittest.main()
