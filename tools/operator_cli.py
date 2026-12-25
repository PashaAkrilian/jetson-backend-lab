import json
import os
import time
from pathlib import Path
from urllib import error, request

API_URL = os.getenv("TELEMETRY_API_URL", "http://127.0.0.1:5080")
RUN_ID = os.getenv("RUN_ID", "RUN-PG-01")
QUEUE_FILE = Path(os.getenv("QUEUE_FILE", "jetson/offline_queue.jsonl"))


def fetch_yield(run_id: str) -> dict | None:
    url = f"{API_URL}/api/analytics/yield/{run_id}"
    try:
        with request.urlopen(url, timeout=3.0) as resp:
            if 200 <= resp.status < 300:
                return json.loads(resp.read().decode("utf-8"))
    except (error.URLError, TimeoutError, OSError, json.JSONDecodeError):
        return None
    return None


def queue_count() -> int:
    if not QUEUE_FILE.exists():
        return 0
    return sum(
        1
        for ln in QUEUE_FILE.read_text(encoding="utf-8").splitlines()
        if ln.strip()
    )


def main() -> None:
    interval = float(os.getenv("POLL_INTERVAL", "2.0"))
    print(f"Monitoring {RUN_ID} via {API_URL} (Ctrl+C to stop)")
    while True:
        data = fetch_yield(RUN_ID)
        q_cnt = queue_count()
        if data is None:
            print(f"[DOWN] P02 unreachable | offline_queue={q_cnt}")
        else:
            print(
                f"[OK] run={data.get('runId')} total={data.get('total')} "
                f"pass={data.get('passed')} fail={data.get('failed')} "
                f"yield={data.get('yieldPercent')}% | offline_queue={q_cnt}"
            )
        time.sleep(interval)


if __name__ == "__main__":
    main()
