import json
import os
import random
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib import error, request

GATEWAY_URL = os.getenv("GATEWAY_URL", "http://127.0.0.1:5081")
DEVICE_ID = os.getenv("DEVICE_ID", "jetson-nano-b01")
RUN_ID = os.getenv("RUN_ID", "RUN-PG-01")
QUEUE_FILE = Path(os.getenv("QUEUE_FILE", "jetson/offline_queue.jsonl"))
MAX_QUEUE_LINES = int(os.getenv("MAX_QUEUE_LINES", "500"))
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))
BASE_BACKOFF_SEC = float(os.getenv("BASE_BACKOFF_SEC", "0.5"))
MAX_BACKOFF_SEC = float(os.getenv("MAX_BACKOFF_SEC", "8.0"))


def rotated_queue_file(queue_file: Path | None = None) -> Path:
    qf = queue_file or QUEUE_FILE
    return Path(f"{qf}.1")


def _count_lines(path: Path) -> int:
    if not path.exists():
        return 0
    return sum(1 for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip())


def pending_queue_count(queue_file: Path | None = None) -> int:
    qf = queue_file or QUEUE_FILE
    return _count_lines(rotated_queue_file(qf)) + _count_lines(qf)


def post_json(
    path: str,
    payload: dict,
    timeout: float = 4.0,
    retries: int = MAX_RETRIES,
) -> bool:
    data = json.dumps(payload).encode("utf-8")
    for attempt in range(retries + 1):
        req = request.Request(
            f"{GATEWAY_URL}{path}",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=timeout) as resp:
                if 200 <= resp.status < 300:
                    raw = resp.read().decode("utf-8").strip()
                    if not raw:
                        return True
                    body = json.loads(raw)
                    if isinstance(body, dict) and int(body.get("failed", 0)) > 0:
                        raise ValueError(f"gateway reported failed={body.get('failed')}")
                    return True
        except (error.HTTPError, error.URLError, TimeoutError, OSError, ValueError):
            pass

        if attempt < retries:
            cap = min(MAX_BACKOFF_SEC, BASE_BACKOFF_SEC * (2**attempt))
            delay = (cap * 0.5) + random.uniform(0.0, cap * 0.5)
            print(f"[RETRY] {path} failed ({attempt + 1}/{retries + 1}), backoff {delay:.2f}s")
            time.sleep(delay)

    return False


def enqueue_event(
    event: dict,
    queue_file: Path | None = None,
    max_lines: int | None = None,
) -> None:
    qf = queue_file or QUEUE_FILE
    limit = max_lines if max_lines is not None else MAX_QUEUE_LINES
    qf.parent.mkdir(parents=True, exist_ok=True)

    if qf.exists() and _count_lines(qf) >= limit:
        # shortcut: 1-generation rotation (.1) overwrites older .1 if offline > 2x MAX_QUEUE_LINES, add ring index for longer outages
        qf.replace(rotated_queue_file(qf))

    with qf.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event) + "\n")


def _flush_file(path: Path) -> bool:
    if not path.exists():
        return True
    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    if not lines:
        path.unlink(missing_ok=True)
        return True

    events = [json.loads(line) for line in lines]
    batch = {"deviceId": DEVICE_ID, "events": events}
    if post_json("/api/edge/batch", batch):
        path.unlink(missing_ok=True)
        print(f"[FLUSH] Sent {len(events)} queue events from {path.name}.")
        return True
    return False


def flush_queue(queue_file: Path | None = None) -> bool:
    qf = queue_file or QUEUE_FILE
    if not _flush_file(rotated_queue_file(qf)):
        return False
    return _flush_file(qf)


def main() -> None:
    flush_queue()
    for i in range(1, 4):
        event = {
            "eventId": f"EVT-{uuid.uuid4().hex[:8]}",
            "runId": RUN_ID,
            "sampleCode": f"VIAL-{i:02d}",
            "passed": i % 3 != 0,
            "confidence": 0.94,
            "defectCode": None if i % 3 != 0 else "LOW_FILL",
            "capturedAtUtc": datetime.now(timezone.utc).isoformat(),
        }

        heartbeat = {
            "deviceId": DEVICE_ID,
            "cpuTempC": 48.2,
            "freeRamMb": 1380.0,
            "pendingQueueCount": pending_queue_count(),
            "timestampUtc": datetime.now(timezone.utc).isoformat(),
        }
        post_json("/api/edge/heartbeat", heartbeat, retries=0)

        batch = {"deviceId": DEVICE_ID, "events": [event]}
        if post_json("/api/edge/batch", batch):
            print(f"[OK] Sent {event['eventId']} ({event['sampleCode']})")
        else:
            enqueue_event(event)
            print(f"[OFFLINE] Queued {event['eventId']} locally.")
        time.sleep(0.5)


if __name__ == "__main__":
    main()
