import unittest
import cv2
import numpy as np

from jetson.p07.liquid_level_estimator import estimate_liquid_level_frame, parse_roi


class LiquidLevelEstimatorTests(unittest.TestCase):
    def test_normal_fill_passes(self) -> None:
        img = np.full((480, 640, 3), 235, dtype=np.uint8)
        cv2.rectangle(img, (250, 110), (390, 390), (210, 210, 210), 2)
        cv2.rectangle(img, (252, 230), (388, 388), (40, 140, 210), -1)
        res = estimate_liquid_level_frame(img, "ok.png", roi_box=(250, 110, 140, 280))
        self.assertTrue(res["passed"])
        self.assertIsNone(res["defectCode"])

    def test_low_fill_detected(self) -> None:
        img = np.full((480, 640, 3), 235, dtype=np.uint8)
        cv2.rectangle(img, (250, 110), (390, 390), (210, 210, 210), 2)
        cv2.rectangle(img, (252, 350), (388, 388), (40, 140, 210), -1)
        res = estimate_liquid_level_frame(img, "low.png", roi_box=(250, 110, 140, 280))
        self.assertFalse(res["passed"])
        self.assertEqual(res["defectCode"], "LOW_FILL")

    def test_invalid_roi_raise(self) -> None:
        with self.assertRaises(ValueError):
            parse_roi("0,0,-10,50")



if __name__ == "__main__":
    unittest.main()
