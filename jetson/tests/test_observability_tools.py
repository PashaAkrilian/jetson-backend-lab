from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from tools.health_dashboard import main as health_main
from tools.health_dashboard import summarize_heartbeats
from tools.heatmap_report import build_heatmap, render_ascii_heatmap, resolve_cell
from tools.heatmap_report import main as heatmap_main


class ObservabilityToolsTests(unittest.TestCase):
    def test_health_dashboard_summarizes_fleet_and_throttle_status(self) -> None:
        records = [
            {
                "deviceId": "jetson-01",
                "cpuTempC": 50.0,
                "gpuTempC": 52.0,
                "freeRamMb": 1400.0,
                "pendingQueueCount": 2,
                "throttleStatus": "NORMAL",
            },
            {
                "deviceId": "jetson-02",
                "cpuTempC": 84.0,
                "gpuTempC": 85.0,
                "freeRamMb": 200.0,
                "pendingQueueCount": 18,
                "throttleStatus": "CRITICAL_THROTTLE",
            },
        ]
        summary = summarize_heartbeats(records)
        self.assertEqual(summary["deviceCount"], 2)
        self.assertEqual(summary["maxCpuTempC"], 84.0)
        self.assertEqual(summary["minFreeRamMb"], 200.0)
        self.assertEqual(summary["totalPendingQueue"], 20)
        self.assertEqual(summary["overallStatus"], "CRITICAL_THROTTLE")
        self.assertEqual(health_main(["--dry-run", "--format", "json"]), 0)

    def test_heatmap_filters_by_run_id_and_maps_coordinates(self) -> None:
        events = [
            {"runId": "RUN-A", "sampleCode": "WELL-B04", "passed": False, "defectCode": "LOW_FILL"},
            {"runId": "RUN-A", "sampleCode": "VIAL-01", "passed": False, "defectCode": "LOW_FILL", "gridRow": 1, "gridCol": 3},
            {"runId": "RUN-A", "sampleCode": "VIAL-02", "passed": True, "defectCode": None},
            {"runId": "RUN-B", "sampleCode": "WELL-A01", "passed": False, "defectCode": "OVER_EXPOSED"},
        ]
        self.assertEqual(resolve_cell({"sampleCode": "WELL-B04"}, 8, 12), (1, 3))
        report = build_heatmap(events, run_id="RUN-A", rows=8, cols=12)

        self.assertEqual(report["totalEvents"], 3)
        self.assertEqual(report["totalDefects"], 2)
        self.assertEqual(report["matrix"][1][3], 2)
        self.assertEqual(report["hotspots"][0]["cell"], "B04")
        ascii_out = render_ascii_heatmap(report)
        self.assertIn("HEATMAP RUN=RUN-A", ascii_out)
        self.assertIn("B04=2", ascii_out)

    def test_heatmap_cli_reads_jsonl_and_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "events.jsonl"
            p.write_text(
                json.dumps({"runId": "RUN-X", "sampleCode": "WELL-A01", "passed": False, "defectCode": "LOW_FILL"}) + "\n",
                encoding="utf-8",
            )
            self.assertEqual(heatmap_main(["--run-id", "RUN-X", "--input", str(p), "--format", "json"]), 0)
            self.assertEqual(heatmap_main(["--dry-run"]), 0)


if __name__ == "__main__":
    unittest.main()
