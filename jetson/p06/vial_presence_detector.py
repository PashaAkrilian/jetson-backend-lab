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

def detect_vial_presence(
    image_path: Path,
    roi_box: tuple[int, int, int, int] = (220, 90, 200, 320),
    min_area_ratio: float = 0.08,
) -> dict:
    img = cv2.imread(str(image_path))
    if img is None:
        raise FileNotFoundError(f"Cannot read image: {image_path}")

    x, y, w, h = roi_box
    roi = img[y : y + h, x : x + w]
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)

    # Deteksi objek kontras terhadap latar terang/seragam
    _, thresh = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    roi_area = float(max(1, w * h))
    max_area = max((cv2.contourArea(c) for c in contours), default=0.0)
    area_ratio = max_area / roi_area

    passed = area_ratio >= min_area_ratio
    confidence = round(min(0.99, max(0.50, area_ratio * 2.5 if passed else 1.0 - area_ratio)), 4)
    defect_code = None if passed else "MISSING_VIAL"

    return {
        "frame": image_path.name,
        "areaRatio": round(area_ratio, 4),
        "passed": passed,
        "confidence": confidence,
        "defectCode": defect_code,
    }


def enqueue_offline(event: dict) -> None:
    QUEUE_FILE.parent.mkdir(parents=True, exist_ok=True)
    with QUEUE_FILE.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, separators=(",", ":")) + "\n")


def send_event(event: dict, device_id: str) -> bool:
    url = f"{GATEWAY_URL}/api/edge/batch"
    body = json.dumps({"deviceId": device_id, "events": [event]}).encode("utf-8")
    req = request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with request.urlopen(req, timeout=4.0) as resp:
            return 200 <= resp.status < 300
    except (error.URLError, TimeoutError, OSError):
        return False


def main() -> None:
    parser = argparse.ArgumentParser(description="P06 Object & Vial Presence Detector")
    parser.add_argument("--input-dir", default="jetson/samples/p06")
    parser.add_argument("--run-id", default=os.getenv("RUN_ID", "RUN-PG-01"))
    parser.add_argument("--device-id", default="jetson-nano-b01")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    files = sorted(
        p for p in Path(args.input_dir).iterdir()
        if p.suffix.lower() in {".png", ".jpg", ".jpeg"}
    )
    if not files:
        print(f"[WARN] No images found in {args.input_dir}")
        return

    now_iso = datetime.now(timezone.utc).isoformat()
    for idx, path in enumerate(files, start=1):
        det = detect_vial_presence(path)
        event = {
            "eventId": f"EVT-P06-{uuid.uuid4().hex[:8]}",
            "runId": args.run_id,
            "sampleCode": f"VIAL-P06-{idx:02d}",
            "passed": det["passed"],
            "confidence": det["confidence"],
            "defectCode": det["defectCode"],
            "capturedAtUtc": now_iso,
        }

        if args.dry_run:
            print(f"[DRY-RUN] {det} -> {event['sampleCode']}")
            continue

        if send_event(event, args.device_id):
            print(f"[SENT] {det} -> {event['eventId']}")
        else:
            enqueue_offline(event)
            print(f"[OFFLINE] Queued {event['eventId']} ({det['defectCode'] or 'PASS'})")


if __name__ == "__main__":
    main()
