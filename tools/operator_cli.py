import json
import os
import time
from pathlib import Path
from urllib import error, request

API_URL = os.getenv("TELEMETRY_API_URL", "http://127.0.0.1:5080")
GATEWAY_URL = os.getenv("INGESTION_GATEWAY_URL", "http://127.0.0.1:5081")
RUN_ID = os.getenv("RUN_ID", "RUN-PG-01")
QUEUE_FILE = Path(os.getenv("QUEUE_FILE", "jetson/offline_queue.jsonl"))


def check_health(base_url: str) -> bool:
    url = f"{base_url}/health"
    try:
        with request.urlopen(url, timeout=2.0) as resp:
            return 200 <= resp.status < 300
    except (error.URLError, TimeoutError, OSError):
        return False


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
    total = 0
    for path in (Path(f"{QUEUE_FILE}.1"), QUEUE_FILE):
        if path.exists():
            total += sum(
                1
                for ln in path.read_text(encoding="utf-8").splitlines()
                if ln.strip()
            )
    return total


def main() -> None:
    interval = float(os.getenv("POLL_INTERVAL", "2.0"))
    print(f"Monitoring {RUN_ID} | P02={API_URL} | P03={GATEWAY_URL} (Ctrl+C to stop)")
    while True:
        data = fetch_yield(RUN_ID)
        p03_up = check_health(GATEWAY_URL)
        p03_status = "UP" if p03_up else "DOWN"
        q_cnt = queue_count()

        if data is None:
            print(f"[DOWN] p02=DOWN p03={p03_status} | offline_queue={q_cnt}")
        else:
            print(
                f"[OK] p02=UP p03={p03_status} run={data.get('runId')} "
                f"total={data.get('total')} pass={data.get('passed')} "
                f"fail={data.get('failed')} yield={data.get('yieldPercent')}% "
                f"| offline_queue={q_cnt}"
            )
        time.sleep(interval)


if __name__ == "__main__":
    main()
