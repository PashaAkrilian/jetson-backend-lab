import argparse
import json 
import os 
import uuid 
from datetime import datetime, timezone
from pathlib import Path 
from urllib import error, request 

import cv2
import numpy as np

GATEWAY_URL = os.getenv("INGESTION_GATEWAY_URL", "http://127.0.0.1:5081")
QUEUE_FILE = Path(os.getenv("QUEUE_FILE", "jetson/offline_queue.jsonl"))


def parse_roi(raw: str) -> tuple[int, int, int, int]:
    parts = [int(p.strip()) for p in raw.split(",")]
    if len(parts) != 4 or parts[2] <= 0 or parts[3] <= 0 or parts[0] < 0 or parts[1] < 0:
        raise ValueError(f"Invalid ROI '{raw}'. Expected 'x,y,w,h'.")
    return (parts[0], parts[1], parts[2], parts[3])


def estimate_liquid_level_frame(
    img: np.ndarray,
    frame_name: str,
    roi_box: tuple[int, int, int, int] = (250, 110, 140, 280),
    min_fill: float = 0.35,
    max_fill: float = 0.85,
) -> dict:
    if img is None or img.size == 0:
        raise ValueError(f"Invalid frame for '{frame_name}'.")

    h_img, w_img, = img.shape[:2]
    x, y, w, h = roi_box
    if x + w > w_img or y + h > h_img:
        raise ValueError(f"ROI {roi_box} exceeds frame bounds ({w_img}x{h_img}).")

    roi = img[y : y + h, x : x + w]
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)

    # Profil gradien vertikal untuk mencari batas meniskus cairan
    grad_y = np.abs(cv2.Sobel(blur, cv2.CV_32F, 0, 1, ksize=3))
    row_profile = grad_y.mean(axis=1)
    meniscus_row = int(np.argmax(row_profile))

    # Rasio tinggi terisi dari bawah ROI ke posisi meniskus 
    filled_px = max(0, h - meniscus_row)
    fill_ratio = filled_px / float(max(1, h))
    peak_strength = float(row_profile[meniscus_row] if row_profile.size else 0.0)

    if fill_ratio < min_fill:
        passed = False
        defect_code = "LOW_FILL"
    elif fill_ratio > max_fill:
        passed = False
        defect_code = "HIGH_FILL"
    else:
        passed = True
        defect_code = None

    confidence = round(min(0.99, max(0.55, peak_strength / 40.0)), 4)

    return {
        "frame": frame_name,
        "meniscusRow": meniscus_row,
        "fillRatio": round(fill_ratio, 4),
        "passed": passed,
        "confidence": confidence,
        "defectCode": defect_code,
    }


def enqueue_offline(event: dict, queue_file: Path = QUEUE_FILE) -> None:
    queue_file.parent.mkdir(parents=True, exist_ok=True)
    with queue_file.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, separators=(",", ":")) + "\n")


def send_event(event: dict, device_id: str, gateway_url: str = GATEWAY_URL) -> bool:
    url = f"{gateway_url.rstrip('/')}/api/edge/batch"
    body = json.dumps({"deviceId": device_id, "events": [event]}).encode("utf-8")
    req = request.Request(url, data=body, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with request.urlopen(req, timeout=4.0) as resp:
            return 200 <= resp.status < 300
    except (error.URLError, TimeoutError, OSError):
        return False

def main() -> int:
    parser = argparse.ArgumentParser(description="P07 Liquid Level & Meniscus Estimator")
    parser.add_argument("--input-dir", default="jetson/samples/p07")
    parser.add_argument("--roi", default="250,110,140,280")
    parser.add_argument("--min-fill", type=float, default=0.35)
    parser.add_argument("--max-fill", type=float, default=0.85)
    parser.add_argument("--run-id", default=os.getenv("RUN_ID", "RUN-PG-01"))
    parser.add_argument("--device-id", default="jetson-nano-b01")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    try:
        roi_box = parse_roi(args.roi)
    except ValueError as exc:
        print(f"[ERROR] {exc}")
        return 2

    input_dir = Path(args.input_dir)
    if not input_dir.exists():
        print(f"[ERROR] Input directory not found: {input_dir}")
        return 2

    files = sorted(p for p in input_dir.iterdir() if p.suffix.lower() in {".png", ".jpg", ".jpeg"})
    if not files:
        print("[WARN] No frames found.")
        return 1

    now_iso = datetime.now(timezone.utc).isoformat()
    total = passed_cnt = failed_cnt = low_cnt = high_cnt = 0

    for idx, path in enumerate(files, start=1):
        img = cv2.imread(str(path))
        if img is None:
            continue
        est = estimate_liquid_level_frame(img, path.name, roi_box, args.min_fill, args.max_fill)
        total += 1
        if est["passed"]:
            passed_cnt += 1
        else:
            failed_cnt += 1
            if est["defectCode"] == "LOW_FILL":
                low_cnt += 1
            elif est["defectCode"] == "HIGH_FILL":
                high_cnt += 1

        event = {
            "eventId": f"EVT-P07-{uuid.uuid4().hex[:8]}",
            "runId": args.run_id,
            "sampleCode": f"VIAL-P07-{idx:02d}",
            "passed": est["passed"],
            'confidence': est["confidence"],
            "defectCode": est["defectCode"],
            "capturedAtUtc": now_iso,
        }

        if args.dry_run:
            print(f"[DRY-RUN] {est} -> {event['sampleCode']}")
        elif send_event(event, args.device_id):
            print(f"[SENT] {est} -> {event['eventId']}")
        else:
            enqueue_offline(event)
            print(f"[OFFLINE] QUEUE {event['eventId']} ({est['defectCode'] or 'PASS'})")

    print(f"SUMMARY run={args.run_id} total={total} pass={passed_cnt} fail={failed_cnt} low_fill={low_cnt} high_fill={high_cnt}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
