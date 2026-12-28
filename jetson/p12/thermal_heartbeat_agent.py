from __future__ import annotations

import argparse
import json
import os
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib import error, request

GATEWAY_URL = os.getenv("INGESTION_GATEWAY_URL", "http://127.0.0.1:5081")
QUEUE_FILE = Path(os.getenv("QUEUE_FILE", "jetson/offline_queue.jsonl"))
DEFAULT_THERMAL_ROOT = Path("/sys/devices/virtual/thermal")
DEFAULT_MEMINFO_PATH = Path("/proc/meminfo")


def read_thermal_zones(thermal_root: Path = DEFAULT_THERMAL_ROOT) -> dict[str, float]:
    zones: dict[str, float] = {}
    if not thermal_root.exists():
        return zones

    for zone_dir in sorted(thermal_root.glob("thermal_zone*")):
        temp_file = zone_dir / "temp"
        if not temp_file.is_file():
            continue
        try:
            raw_temp = float(temp_file.read_text(encoding="utf-8").strip())
        except (OSError, ValueError):
            continue
        if raw_temp <= 0:
            continue
        temp_c = raw_temp / 1000.0 if raw_temp >= 1000.0 else raw_temp

        type_file = zone_dir / "type"
        zone_name = zone_dir.name
        if type_file.is_file():
            try:
                parsed_name = type_file.read_text(encoding="utf-8").strip()
                if parsed_name:
                    zone_name = parsed_name
            except OSError:
                pass
        zones[zone_name] = round(temp_c, 2)

    return zones


def resolve_cpu_gpu_temps(zones: dict[str, float], default_temp_c: float = 45.0) -> tuple[float, float]:
    if not zones:
        return (default_temp_c, default_temp_c)

    cpu_candidates = [v for k, v in zones.items() if any(t in k.lower() for t in ("cpu", "x86", "pkg", "tctl"))]
    gpu_candidates = [v for k, v in zones.items() if "gpu" in k.lower()]

    cpu_temp = max(cpu_candidates) if cpu_candidates else max(zones.values())
    gpu_temp = max(gpu_candidates) if gpu_candidates else cpu_temp
    return (round(cpu_temp, 2), round(gpu_temp, 2))


def read_free_ram_mb(
    meminfo_path: Path = DEFAULT_MEMINFO_PATH,
    default_free_mb: float = 1024.0,
    default_total_mb: float = 4096.0,
) -> tuple[float, float]:
    if not meminfo_path.is_file():
        return (default_free_mb, default_total_mb)

    values_kb: dict[str, float] = {}
    try:
        for line in meminfo_path.read_text(encoding="utf-8").splitlines():
            if ":" not in line:
                continue
            key, rest = line.split(":", 1)
            parts = rest.strip().split()
            if parts:
                try:
                    values_kb[key.strip()] = float(parts[0])
                except ValueError:
                    continue
    except OSError:
        return (default_free_mb, default_total_mb)

    total_kb = values_kb.get("MemTotal", default_total_mb * 1024.0)
    if "MemAvailable" in values_kb:
        free_kb = values_kb["MemAvailable"]
    elif "MemFree" in values_kb:
        free_kb = (
            values_kb.get("MemFree", 0.0)
            + values_kb.get("Buffers", 0.0)
            + values_kb.get("Cached", 0.0)
        )
    else:
        free_kb = default_free_mb * 1024.0

    return (round(free_kb / 1024.0, 2), round(total_kb / 1024.0, 2))


def count_pending_queue(queue_file: Path = QUEUE_FILE) -> int:
    total = 0
    for path in (Path(f"{queue_file}.1"), queue_file):
        if path.is_file():
            try:
                total += sum(1 for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip())
            except OSError:
                continue
    return total


def classify_throttle_status(
    peak_temp_c: float,
    free_ram_mb: float,
    warm_temp_c: float = 70.0,
    critical_temp_c: float = 82.0,
    critical_ram_mb: float = 256.0,
) -> str:
    if peak_temp_c >= critical_temp_c or free_ram_mb <= critical_ram_mb:
        return "CRITICAL_THROTTLE"
    if peak_temp_c >= warm_temp_c or free_ram_mb <= critical_ram_mb * 2.0:
        return "WARM_THROTTLE"
    return "NORMAL"


def collect_heartbeat(
    device_id: str = "jetson-nano-b01",
    thermal_root: Path = DEFAULT_THERMAL_ROOT,
    meminfo_path: Path = DEFAULT_MEMINFO_PATH,
    queue_file: Path = QUEUE_FILE,
    warm_temp_c: float = 70.0,
    critical_temp_c: float = 82.0,
    critical_ram_mb: float = 256.0,
) -> dict[str, Any]:
    zones = read_thermal_zones(thermal_root)
    cpu_temp_c, gpu_temp_c = resolve_cpu_gpu_temps(zones)
    free_ram_mb, total_ram_mb = read_free_ram_mb(meminfo_path)
    pending_queue = count_pending_queue(queue_file)
    status = classify_throttle_status(
        peak_temp_c=max(cpu_temp_c, gpu_temp_c),
        free_ram_mb=free_ram_mb,
        warm_temp_c=warm_temp_c,
        critical_temp_c=critical_temp_c,
        critical_ram_mb=critical_ram_mb,
    )

    return {
        "deviceId": device_id,
        "cpuTempC": cpu_temp_c,
        "gpuTempC": gpu_temp_c,
        "freeRamMb": free_ram_mb,
        "totalRamMb": total_ram_mb,
        "pendingQueueCount": pending_queue,
        "throttleStatus": status,
        "timestampUtc": datetime.now(timezone.utc).isoformat(),
    }


def send_heartbeat(gateway_url: str, payload: dict[str, Any], timeout: float = 4.0) -> bool:
    url = f"{gateway_url.rstrip('/')}/api/edge/heartbeat"
    body = json.dumps(payload).encode("utf-8")
    req = request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except (error.URLError, TimeoutError, OSError):
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P12 Thermal & Resource Heartbeat Agent")
    parser.add_argument("--gateway-url", default=GATEWAY_URL)
    parser.add_argument("--device-id", default=os.getenv("DEVICE_ID", "jetson-nano-b01"))
    parser.add_argument("--queue-file", default=str(QUEUE_FILE))
    parser.add_argument("--thermal-root", default=str(DEFAULT_THERMAL_ROOT))
    parser.add_argument("--meminfo-path", default=str(DEFAULT_MEMINFO_PATH))
    parser.add_argument("--warm-temp", type=float, default=70.0)
    parser.add_argument("--critical-temp", type=float, default=82.0)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    payload = collect_heartbeat(
        device_id=args.device_id,
        thermal_root=Path(args.thermal_root),
        meminfo_path=Path(args.meminfo_path),
        queue_file=Path(args.queue_file),
        warm_temp_c=args.warm_temp,
        critical_temp_c=args.critical_temp,
    )

    if args.dry_run:
        print(f"[DRY-RUN] Heartbeat={json.dumps(payload)}")
    elif send_heartbeat(args.gateway_url, payload):
        print(f"[SENT] Heartbeat delivered to {args.gateway_url}")
    else:
        print(f"[WARN] Gateway unreachable at {args.gateway_url}; heartbeat not delivered.")

    print(
        f"SUMMARY device={payload['deviceId']} status={payload['throttleStatus']} "
        f"cpu_c={payload['cpuTempC']} gpu_c={payload['gpuTempC']} "
        f"free_ram_mb={payload['freeRamMb']} queue={payload['pendingQueueCount']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
