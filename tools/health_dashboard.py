from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any
from urllib import error, request

from jetson.p12.thermal_heartbeat_agent import classify_throttle_status, collect_heartbeat

GATEWAY_URL = os.getenv("INGESTION_GATEWAY_URL", "http://127.0.0.1:5081")
STATUS_RANK = {"NORMAL": 0, "WARM_THROTTLE": 1, "CRITICAL_THROTTLE": 2}


def sample_dry_run_heartbeats() -> list[dict[str, Any]]:
    return [
        {
            "deviceId": "jetson-nano-b01",
            "cpuTempC": 52.4,
            "gpuTempC": 55.0,
            "freeRamMb": 1480.0,
            "pendingQueueCount": 0,
            "throttleStatus": "NORMAL",
        },
        {
            "deviceId": "jetson-nano-b02",
            "cpuTempC": 73.5,
            "gpuTempC": 75.2,
            "freeRamMb": 480.0,
            "pendingQueueCount": 14,
            "throttleStatus": "WARM_THROTTLE",
        },
    ]


def load_heartbeats_from_file(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FileNotFoundError(f"Heartbeat input file not found: {path}")
    raw_text = path.read_text(encoding="utf-8").strip()
    if not raw_text:
        return []
    if raw_text.startswith("["):
        data = json.loads(raw_text)
        return [d for d in data if isinstance(d, dict)]
    if raw_text.startswith("{") and "\n" not in raw_text:
        return [json.loads(raw_text)]

    records: list[dict[str, Any]] = []
    for line in raw_text.splitlines():
        cleaned = line.strip()
        if not cleaned:
            continue
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            records.append(parsed)
    return records


def fetch_live_heartbeats(gateway_url: str, timeout: float = 3.0) -> list[dict[str, Any]]:
    url = f"{gateway_url.rstrip('/')}/api/edge/heartbeats"
    with request.urlopen(url, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8"))
    if isinstance(data, list):
        return [d for d in data if isinstance(d, dict)]
    return [data] if isinstance(data, dict) else []


def summarize_heartbeats(records: list[dict[str, Any]]) -> dict[str, Any]:
    latest_by_device: dict[str, dict[str, Any]] = {}
    for idx, rec in enumerate(records):
        device_id = str(rec.get("deviceId") or f"device-{idx + 1}")
        cpu = float(rec.get("cpuTempC", 0.0))
        gpu = float(rec.get("gpuTempC", cpu))
        free_ram = float(rec.get("freeRamMb", 0.0))
        queue = int(rec.get("pendingQueueCount", 0))
        status = str(rec.get("throttleStatus") or classify_throttle_status(max(cpu, gpu), free_ram))
        latest_by_device[device_id] = {
            "deviceId": device_id,
            "cpuTempC": round(cpu, 2),
            "gpuTempC": round(gpu, 2),
            "freeRamMb": round(free_ram, 2),
            "pendingQueueCount": queue,
            "throttleStatus": status,
        }

    devices = [latest_by_device[k] for k in sorted(latest_by_device)]
    if not devices:
        return {
            "deviceCount": 0,
            "maxCpuTempC": 0.0,
            "avgCpuTempC": 0.0,
            "minFreeRamMb": 0.0,
            "totalPendingQueue": 0,
            "statusCounts": {"NORMAL": 0, "WARM_THROTTLE": 0, "CRITICAL_THROTTLE": 0},
            "overallStatus": "UNKNOWN",
            "devices": [],
        }

    status_counts = {"NORMAL": 0, "WARM_THROTTLE": 0, "CRITICAL_THROTTLE": 0}
    for dev in devices:
        st = dev["throttleStatus"]
        status_counts[st] = status_counts.get(st, 0) + 1

    overall = max(
        (d["throttleStatus"] for d in devices),
        key=lambda s: STATUS_RANK.get(s, -1),
    )

    return {
        "deviceCount": len(devices),
        "maxCpuTempC": round(max(d["cpuTempC"] for d in devices), 2),
        "avgCpuTempC": round(sum(d["cpuTempC"] for d in devices) / len(devices), 2),
        "minFreeRamMb": round(min(d["freeRamMb"] for d in devices), 2),
        "totalPendingQueue": sum(d["pendingQueueCount"] for d in devices),
        "statusCounts": status_counts,
        "overallStatus": overall,
        "devices": devices,
    }


def render_text_dashboard(summary: dict[str, Any]) -> str:
    lines = [
        f"HEALTH DASHBOARD | overall={summary['overallStatus']} devices={summary['deviceCount']} "
        f"max_cpu={summary['maxCpuTempC']}C avg_cpu={summary['avgCpuTempC']}C "
        f"min_ram={summary['minFreeRamMb']}MB total_queue={summary['totalPendingQueue']}",
        "DEVICE               CPU_C   GPU_C   FREE_RAM_MB   QUEUE   STATUS",
    ]
    for d in summary["devices"]:
        lines.append(
            f"{d['deviceId']:<20} {d['cpuTempC']:>5.1f}   {d['gpuTempC']:>5.1f}   "
            f"{d['freeRamMb']:>11.1f}   {d['pendingQueueCount']:>5d}   {d['throttleStatus']}"
        )
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P15 Edge Thermal & Resource Health Dashboard")
    parser.add_argument("--input", default="", help="Path to heartbeat JSON/JSONL file")
    parser.add_argument("--gateway-url", default=GATEWAY_URL)
    parser.add_argument("--live", action="store_true", help="Fetch latest heartbeats from P03 gateway")
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    records: list[dict[str, Any]]
    if args.input:
        try:
            records = load_heartbeats_from_file(Path(args.input))
        except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
            print(f"[ERROR] {exc}")
            return 2
    elif args.dry_run:
        records = sample_dry_run_heartbeats()
    elif args.live:
        try:
            records = fetch_live_heartbeats(args.gateway_url)
        except (error.URLError, TimeoutError, OSError, json.JSONDecodeError) as exc:
            print(f"[ERROR] Failed fetching live heartbeats from {args.gateway_url}: {exc}")
            return 1
    else:
        records = [collect_heartbeat(device_id=os.getenv("DEVICE_ID", "jetson-nano-b01"))]

    summary = summarize_heartbeats(records)
    if args.format == "json":
        print(json.dumps(summary, indent=2))
    else:
        print(render_text_dashboard(summary))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
