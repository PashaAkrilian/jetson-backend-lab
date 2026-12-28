from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from jetson.p12.thermal_heartbeat_agent import (
    classify_throttle_status,
    collect_heartbeat,
    count_pending_queue,
    main,
    read_free_ram_mb,
    read_thermal_zones,
)


class ThermalHeartbeatAgentTests(unittest.TestCase):
    def test_reads_thermal_meminfo_and_rotated_queue(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            z0 = root / "thermal_zone0"
            z1 = root / "thermal_zone1"
            z0.mkdir()
            z1.mkdir()
            (z0 / "type").write_text("CPU-therm\n", encoding="utf-8")
            (z0 / "temp").write_text("54500\n", encoding="utf-8")
            (z1 / "type").write_text("GPU-therm\n", encoding="utf-8")
            (z1 / "temp").write_text("72000\n", encoding="utf-8")

            mem = root / "meminfo"
            mem.write_text(
                "MemTotal:        4096000 kB\n"
                "MemFree:          512000 kB\n"
                "MemAvailable:    1536000 kB\n",
                encoding="utf-8",
            )

            q = root / "offline_queue.jsonl"
            Path(f"{q}.1").write_text('{"eventId":"E1"}\n', encoding="utf-8")
            q.write_text('{"eventId":"E2"}\n{"eventId":"E3"}\n', encoding="utf-8")

            zones = read_thermal_zones(root)
            self.assertEqual(zones["CPU-therm"], 54.5)
            self.assertEqual(zones["GPU-therm"], 72.0)

            free_mb, total_mb = read_free_ram_mb(mem)
            self.assertEqual(free_mb, 1500.0)
            self.assertEqual(total_mb, 4000.0)
            self.assertEqual(count_pending_queue(q), 3)

            hb = collect_heartbeat("jetson-nano-b01", root, mem, q)
            self.assertEqual(hb["cpuTempC"], 54.5)
            self.assertEqual(hb["gpuTempC"], 72.0)
            self.assertEqual(hb["freeRamMb"], 1500.0)
            self.assertEqual(hb["pendingQueueCount"], 3)
            self.assertEqual(hb["throttleStatus"], "WARM_THROTTLE")

    def test_classify_throttle_thresholds(self) -> None:
        self.assertEqual(classify_throttle_status(55.0, 1400.0), "NORMAL")
        self.assertEqual(classify_throttle_status(71.0, 1400.0), "WARM_THROTTLE")
        self.assertEqual(classify_throttle_status(55.0, 400.0), "WARM_THROTTLE")
        self.assertEqual(classify_throttle_status(83.0, 1400.0), "CRITICAL_THROTTLE")
        self.assertEqual(classify_throttle_status(55.0, 200.0), "CRITICAL_THROTTLE")

    def test_dry_run_handles_missing_sysfs_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            missing_root = Path(tmp) / "no_thermal"
            missing_mem = Path(tmp) / "no_meminfo"
            missing_q = Path(tmp) / "no_queue.jsonl"
            rc = main(
                [
                    "--thermal-root",
                    str(missing_root),
                    "--meminfo-path",
                    str(missing_mem),
                    "--queue-file",
                    str(missing_q),
                    "--dry-run",
                ]
            )
            self.assertEqual(rc, 0)
            self.assertFalse(missing_q.exists())


if __name__ == "__main__":
    unittest.main()
