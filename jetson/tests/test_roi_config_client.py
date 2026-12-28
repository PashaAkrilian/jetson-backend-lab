from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from jetson.p14.roi_config_client import (
    main,
    normalize_and_validate_config,
    resolve_roi_config,
    save_cached_config,
)


class RoiConfigClientTests(unittest.TestCase):
    def test_remote_fetch_updates_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "roi.cache.json"
            remote_payload = {
                "configKey": "jetson-nano-b01",
                "runId": "RUN-PG-01",
                "minConfidence": 0.91,
                "maxDefectRatePct": 5.0,
                "roiProfile": "vial-dual-csi",
                "roi": {"x": 160, "y": 80, "w": 320, "h": 360},
                "version": 3,
            }

            with patch("jetson.p14.roi_config_client.fetch_remote_config", return_value=remote_payload):
                cfg, source = resolve_roi_config("http://127.0.0.1:5082", "jetson-nano-b01", cache_path)

            self.assertEqual(source, "remote")
            self.assertEqual(cfg["version"], 3)
            self.assertTrue(cache_path.exists())

    def test_falls_back_to_cache_when_remote_fails(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "roi.cache.json"
            cached_cfg = normalize_and_validate_config(
                {
                    "configKey": "jetson-nano-b01",
                    "runId": "RUN-PG-01",
                    "minConfidence": 0.85,
                    "maxDefectRatePct": 7.5,
                    "roiProfile": "liquid-meniscus",
                    "version": 2,
                }
            )
            save_cached_config(cache_path, cached_cfg)

            with patch("jetson.p14.roi_config_client.fetch_remote_config", side_effect=OSError("offline")):
                cfg, source = resolve_roi_config("http://127.0.0.1:5082", "jetson-nano-b01", cache_path)

            self.assertEqual(source, "cache")
            self.assertEqual(cfg["roiProfile"], "liquid-meniscus")
            self.assertEqual(cfg["roi"]["w"], 140)

    def test_falls_back_to_default_when_cache_corrupt(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "roi.cache.json"
            cache_path.write_text("{broken-json", encoding="utf-8")

            with patch("jetson.p14.roi_config_client.fetch_remote_config", side_effect=OSError("offline")):
                cfg, source = resolve_roi_config("http://127.0.0.1:5082", "jetson-nano-b01", cache_path)

            self.assertEqual(source, "default")
            self.assertEqual(cfg["roiProfile"], "default-vial")

    def test_invalid_config_raises_value_error(self) -> None:
        with self.assertRaises(ValueError):
            normalize_and_validate_config({"minConfidence": 1.5})
        with self.assertRaises(ValueError):
            normalize_and_validate_config({"roi": {"x": 0, "y": 0, "w": 0, "h": 100}})

    def test_dry_run_exits_zero_without_creating_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cache_path = Path(tmp) / "nested" / "roi.cache.json"
            rc = main(["--cache-file", str(cache_path), "--dry-run"])
            self.assertEqual(rc, 0)
            self.assertFalse(cache_path.exists())


if __name__ == "__main__":
    unittest.main()
