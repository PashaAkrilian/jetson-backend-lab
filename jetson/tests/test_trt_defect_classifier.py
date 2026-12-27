from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np

from jetson.p10.trt_defect_classifier import (
    classify_defect_fp16,
    enqueue_offline,
    preprocess_frame_fp16,
    resolve_backend,
)


class TrtDefectClassifierTests(unittest.TestCase):
    def test_resolve_backend_default_and_invalid(self) -> None:
        self.assertEqual(resolve_backend(None), "opencv-heuristic-fp16-sim")
        with self.assertRaises(FileNotFoundError):
            resolve_backend("/tmp/nonexistent_model_p10.plan")

        with tempfile.TemporaryDirectory() as tmp:
            plan_path = Path(tmp) / "classifier_fp16.plan"
            plan_path.write_bytes(b"TRT")
            self.assertEqual(resolve_backend(str(plan_path)), "tensorrt-fp16")

    def test_preprocess_frame_fp16_shape_and_dtype(self) -> None:
        frame = np.full((64, 96, 3), 128, dtype=np.uint8)
        tensor = preprocess_frame_fp16(frame, size=(224, 224))
        self.assertEqual(tensor.shape, (3, 224, 224))
        self.assertEqual(tensor.dtype, np.float16)

    def test_classify_normal_and_over_exposed_frames(self) -> None:
        rng = np.random.default_rng(7)
        normal = np.clip(rng.normal(128, 25, size=(128, 128, 3)), 0, 255).astype(np.uint8)
        res_ok = classify_defect_fp16(normal, "VIAL-OK")
        self.assertTrue(res_ok["passed"])
        self.assertIsNone(res_ok["defectCode"])

        bright = np.full((128, 128, 3), 255, dtype=np.uint8)
        res_bright = classify_defect_fp16(bright, "VIAL-BRIGHT")
        self.assertFalse(res_bright["passed"])
        self.assertEqual(res_bright["defectCode"], "OVER_EXPOSED")

    def test_classify_empty_frame_and_offline_queue(self) -> None:
        res_empty = classify_defect_fp16(None, "VIAL-EMPTY")
        self.assertFalse(res_empty["passed"])
        self.assertEqual(res_empty["defectCode"], "FRAME_EMPTY")

        with tempfile.TemporaryDirectory() as tmp:
            q_path = Path(tmp) / "queue.jsonl"
            enqueue_offline({"eventId": "EVT-P10-1", "sampleCode": "VIAL-EMPTY"}, q_path)
            lines = q_path.read_text(encoding="utf-8").splitlines()
            self.assertEqual(len(lines), 1)
            self.assertIn("EVT-P10-1", lines[0])


if __name__ == "__main__":
    unittest.main()
