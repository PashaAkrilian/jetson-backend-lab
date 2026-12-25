import json
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from jetson.p06.vial_presence_detector import (
    detect_vial_presence_frame,
    enqueue_offline,
    parse_roi,
)


class VialPresenceDetectorTests(unittest.TestCase):
    def test_missing_vial_detected(self) -> None:
        img = np.full((480, 640, 3), 235, dtype=np.uint8)
        res = detect_vial_presence_frame(img, "empty.png", roi_box=(220, 90, 200, 320))
        self.assertFalse(res["passed"])
        self.assertEqual(res["defectCode"], "MISSING_VIAL")

    def test_present_vial_detected(self) -> None:
        img = np.full((480, 640, 3), 235, dtype=np.uint8)
        cv2.rectangle(img, (250, 110), (390, 390), (40, 120, 200), -1)
        res = detect_vial_presence_frame(img, "present.png", roi_box=(220, 90, 200, 320))
        self.assertTrue(res["passed"])
        self.assertIsNone(res["defectCode"])

    def test_roi_out_of_bounds_raises(self) -> None:
        img = np.full((240, 320, 3), 235, dtype=np.uint8)
        with self.assertRaises(ValueError):
            detect_vial_presence_frame(img, "oob.png", roi_box=(200, 100, 200, 200))

    def test_parse_roi_invalid(self) -> None:
        with self.assertRaises(ValueError):
            parse_roi("10,20,0,50")

    def test_enqueue_offline_writes_jsonl(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            qfile = Path(tmp) / "offline_queue.jsonl"
            enqueue_offline({"eventId": "EVT-TEST-1", "passed": False}, queue_file=qfile)
            lines = qfile.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            self.assertEqual(json.loads(lines[0])["eventId"], "EVT-TEST-1")


if __name__ == "__main__":
    unittest.main()
