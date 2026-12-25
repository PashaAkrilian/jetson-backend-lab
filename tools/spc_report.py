import json
import os
import statistics
from urllib import request

API_URL = os.getenv("TELEMETRY_API_URL", "http://127.0.0.1:5080")
RUN_ID = os.getenv("RUN_ID", "RUN-PG-01")


def main() -> None:
    url = f"{API_URL}/api/analytics/yield/{RUN_ID}"
    with request.urlopen(url, timeout=4.0) as resp:
        data = json.loads(resp.read().decode("utf-8"))

    total = int(data.get("total", 0))
    passed = int(data.get("passed", 0))
    failed = int(data.get("failed", 0))
    yield_pct = float(data.get("yieldPercent", 0.0))

    p_hat = (failed / total) if total > 0 else 0.0
    # p-chart 3-sigma control limits (approximation using current batch size n=total)
    sigma_p = ((p_hat * (1.0 - p_hat)) / total) ** 0.5 if total > 0 else 0.0
    ucl = min(1.0, p_hat + 3.0 * sigma_p)
    lcl = max(0.0, p_hat - 3.0 * sigma_p)

    # Optional historical series via env: YIELD_HISTORY="62.5,68.75,75.0"
    hist_raw = os.getenv("YIELD_HISTORY", "").strip()
    hist_summary = ""
    if hist_raw:
        vals = [float(x) for x in hist_raw.split(",") if x.strip()]
        if len(vals) >= 2:
            mean_y = statistics.mean(vals)
            stdev_y = statistics.stdev(vals)
            hist_summary = f"history_mean={mean_y:.2f}% stdev={stdev_y:.2f}%"

    print(f"RUN={RUN_ID} total={total} pass={passed} fail={failed} yield={yield_pct:.2f}%")
    print(f"p-chart (n={total}): p_bar={p_hat:.4f} LCL={lcl:.4f} UCL={ucl:.4f}")
    if hist_summary:
        print(f"series: {hist_summary}")


if __name__ == "__main__":
    main()
