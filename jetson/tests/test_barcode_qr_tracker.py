import unittest
from unittest.mock import patch

import numpy as np

from jetson.p08.barcode_qr_tracker import track_sample_frame


class BarcodeQrTrackerTests(unittest.TestCase):
    def test_valid_manifest_code_passes_once_and_flags_duplicate(self) -> None:
        img = np.full((240, 240, 3), 255, dtype=np.uint8)
        expected = {"SMP-001", "SMP-002"}
        seen: set[str] = set()

        with patch("jetson.p08.barcode_qr_tracker.decode_qr_codes", return_value=["SMP-001"]):
            first = track_sample_frame(img, "f1.png", expected, seen)
            second = track_sample_frame(img, "f2.png", expected, seen)

        self.assertTrue(first["passed"])
        self.assertIsNone(first["defectCode"])
        self.assertFalse(second["passed"])
        self.assertEqual(second["defectCode"], "DUPLICATE_SAMPLE")

    def test_unknown_code_flagged(self) -> None:
        img = np.full((240, 240, 3), 255, dtype=np.uint8)
        seen: set[str] = set()

        with patch("jetson.p08.barcode_qr_tracker.decode_qr_codes", return_value=["SMP-999"]):
            res = track_sample_frame(img, "f3.png", {"SMP-001"}, seen)

        self.assertFalse(res["passed"])
        self.assertEqual(res["defectCode"], "UNKNOWN_SAMPLE")

    def test_unreadable_code_flagged(self) -> None:
        img = np.full((240, 240, 3), 255, dtype=np.uint8)
        seen: set[str] = set()

        with patch("jetson.p08.barcode_qr_tracker.decode_qr_codes", return_value=[]):
            res = track_sample_frame(img, "blur.png", {"SMP-001"}, seen)

        self.assertFalse(res["passed"])
        self.assertEqual(res["defectCode"], "UNREADABLE_CODE")


if __name__ == "__main__":
    unittest.main()
