import json 
import os 
import time 
import uuid 
from datetime import datetime, timezone 
from pathlib import Path 
from urllib import error, request 

GATEWAY_URL = os.getenv("GATEWAY_URL", "http://127.0.0.1:5081")
DEVICE_ID = os.getenv("DEVICE_ID", "jetson-nano-b01")
RUN_ID = os.getenv("RUN_ID", "RUN-PG-01")
QUEUE_FILE = Path(os.getenv("QUEUE_FILE", "jetson/offline_queue.jsonl"))


def post_json(path: str, payload: dict, timeout: float = 4.0) -> bool:
    data = json.dumps(payload).encode("utf-8")
    req = request.Request(
        f"{GATEWAY_URL}{path}",
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=timeout) as resp:
            return 200 <= resp.status < 300
    except (error.URLError, TimeoutError):
        return False


def enqueue_event(event: dict) -> None:
    QUEUE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with QUEUE_FILE.open("a", encoding="utf-8") as f:
        f.write(json.dumps(event) + "\n")


def flush_queue() -> None:
    if not QUEUE_FILE.exists():
        return 
    lines = QUEUE_FILE.read_text(encoding="utf-8").splitlines()
    if not lines:
        return 

    events = [json.loads(line) for line in lines if line.strip()]
    batch = {"deviceId": DEVICE_ID, "events": events}
    if post_json("/api/edge/batch", batch):
        QUEUE_FILE.unlink(missing_ok=True)
        print(f"[FLUSH] Sent {len(events)} queue events.")


def main() -> None:
    flush_queue()
    for i in range (1, 4):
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
            "pendingQueueCount": 1 if QUEUE_FILE.exists() else 0,
            "timestampUtc": datetime.now(timezone.utc).isoformat(),
        }
        post_json("/api/edge/heartbeat", heartbeat)

        batch = {"deviceId": DEVICE_ID, "events": [event]}
        if post_json("/api/edge/batch", batch):
            print(f"[OK] Sent {event['eventId']} ({event['sampleCode']})")
        else:
            enqueue_event(event)
            print(f"[OFFLINE] Queued {event['eventId']} locally.")
        time.sleep(0.5)


if __name__ == "__main__":
    main()


