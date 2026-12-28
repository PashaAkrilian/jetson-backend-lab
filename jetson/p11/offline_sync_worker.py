from __future__ import annotations

import argparse
import json
import os
import time 
from pathlib import Path
from typing import Any
from urllib import error, request

GATEWAY_URL = os.getenv("INGESTION_GATEWAY_URL", "http://127.0.0.1:5081")
QUEUE_FILE = Path(os.getenv("QUEUE_FILE", "jetson/offline_queue.jsonl"))


def collect_queue_files(queue_file: Path) -> list[Path]:
    files: list[Path] = []
    rotated = Path(f"{queue_file}.1")
    if rotated.exists():
        files.append(rotated)
    if queue_file.exists():
        files.append(queue_file)
    return files 


def load_queue_events(queue_files: Path) -> tuple[list[dict[str, Any]], list[str]]:
    events: list[dict[str, Any]] = []
    corrupt_lines: list[str] = []

    for path in collect_queue_files(queue_files):
        for raw in path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line:
                continue 
            try: 
                parsed = json.loads(line)
                if isinstance(parsed, dict):
                    events.append(parsed)
                else:
                    corrupt_lines.append(line)
            except json.JSONDecodeError:
                corrupt_lines.append(line)

    return events, corrupt_lines


def rewrite_queue_file(
    queue_file: Path,
    remaining_events: list[dict[str, Any]],
    corrupt_lines: list[str], 
) -> None:
    rotated = Path(f"{queue_file}.1")
    if rotated.exists():
        rotated.unlink()

    if not remaining_events and not corrupt_lines:
        if queue_file.exists():
            queue_file.unlink()
        return 

    queue_file.parent.mkdir(parents=True, exist_ok=True)
    lines = [json.dumps(evt) for evt in remaining_events] + corrupt_lines
    queue_file.write_text("\n".join(lines) + "\n", encoding="utf-8")


def post_batch_with_retry(
    gateway_url: str,
    device_id: str,
    events: list[dict[str, Any]],
    max_retries: int = 3,
    base_delay: float = 0.25,
    timeout: float = 4.0,
) -> bool:
    url = f"{gateway_url.rstrip('/')}/api/edge/batch"
    body = json.dumps({"deviceId": device_id, "events": events}).encode("utf-8")
    for attempt in range(max_retries):
        req = request.Request(
            url, 
            data=body,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=timeout) as resp:
                if 200 <= resp.status < 300:
                    return True 
        except (error.URLError, TimeoutError, OSError):
            pass

        if attempt < max_retries - 1:
            time.sleep(base_delay * (2**attempt))

    return False


def sync_queue(
    gateway_url: str,
    device_id: str,
    queue_file: Path = QUEUE_FILE,
    batch_size: int = 20,
    max_retries: int = 3,
    dry_run: bool = False,
) -> dict[str, int]:
    events, corrupt_lines = load_queue_events(queue_file)
    total_loaded = len(events)
    if total_loaded == 0 and not corrupt_lines:
        return {"loaded": 0, "synced": 0, "failed": 0, "corrupt": 0}

    if dry_run:
        return {
            "loaded": total_loaded,
            "synced": 0,
            "failed": total_loaded,
            "corrupt": len(corrupt_lines),
        }

    synced = 0
    failed_events: list[dict[str, Any]] = []

    for i in range(0, len(events), max(1, batch_size)):
        chunk = events[i : i + max(1, batch_size)]
        if post_batch_with_retry(gateway_url, device_id, chunk, max_retries=max_retries):
            synced += len(chunk)
        else:
            failed_events.extend(chunk)

    rewrite_queue_file(queue_file, failed_events, corrupt_lines)

    return {
        "loaded": total_loaded,
        "synced": synced,
        "failed": len(failed_events),
        "corrupt": len(corrupt_lines),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P11 Offline Buffer & Sync Worker")
    parser.add_argument("--gateway-url", default=GATEWAY_URL)
    parser.add_argument("--device-id", default=os.getenv("DEVICE_ID", "jetson-nano-b01"))
    parser.add_argument("--queue-file", default=str(QUEUE_FILE))
    parser.add_argument("--batch-size", type=int, default=20)
    parser.add_argument("--max-retries", type=int, default=3)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    summary = sync_queue(
        gateway_url=args.gateway_url,
        device_id=args.device_id,
        queue_file=Path(args.queue_file),
        batch_size=args.batch_size,
        max_retries=args.max_retries,
        dry_run=args.dry_run,
    )
    print(
        f"SUMMARY loaded={summary['loaded']} synced={summary['synced']} "
        f"failed={summary['failed']} corrupt={summary['corrupt']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
