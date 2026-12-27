import unittest
import numpy as np

from jetson.p09.dual_csi_node import (
    analyze_csi_frame,
    build_gst_pipeline,
    pair_csi_frames,
)


class DualCsiNodeTests(unittest.TestCase):
    def test_build_gst_pipeline_valid_sensors(self) -> None:
        p0 = build_gst_pipeline(0, width=1280, height=720, fps=30)
        p1 = build_gst_pipeline(1, width=1280, height=720, fps=30)
        self.assertIn("sensor-id=0", p0)
        self.assertIn("sensor-id=1", p1)
        self.assertIn("appsink drop=true", p0)

    def test_build_gst_pipeline_invalid_sensor_raises(self) -> None:
        with self.assertRaises(ValueError):
            build_gst_pipeline(2)

    def test_pair_csi_frames_passed_when_both_valid(self) -> None:
        csi0 = np.full((240, 320, 3), 120, dtype=np.uint8)
        csi1 = np.full((240, 320, 3), 160, dtype=np.uint8)
        res = pair_csi_frames(csi0, csi1, "frames_01.png")
        self.assertTrue(res["passed"])
        self.assertIsNone(res["defectCode"])

    def test_pair_csi_frames_flags_empty_side_frame(self) -> None:
        csi0 = np.full((240, 320, 3), 120, dtype=np.uint8)
        res = pair_csi_frames(csi0, None, "frame_02.png")
        self.assertFalse(res["passed"])
        self.assertEqual(res["defectCode"], "FRAME_EMPTY")

    def test_analyze_csi_frame_flags_over_exposed(self) -> None:
        bright = np.full((100, 100, 3), 255, dtype=np.uint8)
        res = analyze_csi_frame(bright, "CSI-0", "bright.png")
        self.assertFalse(res["valid"])
        self.assertEqual(res["defectCode"], "OVER_EXPOSED")


if __name__ == "__main__":
    unittest.main()
