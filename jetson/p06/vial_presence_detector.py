import argparse
import json
import os
import shutil
import tempfile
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
        raise ValueError(f"Invalid ROI '{raw}'. Expected 'x,y,w,h' with non-negative x,y and positive w,h.")
    return (parts[0], parts[1], parts[2], parts[3])


def detect_vial_presence_frame(
    img: np.ndarray,
    frame_name: str,
    roi_box: tuple[int, int, int, int] = (220, 90, 200, 320),
    min_area_ratio: float = 0.08,
    threshold_value: int = 0,
) -> dict:
    if img is None or img.size == 0:
        raise ValueError(f"Invalid frame for '{frame_name}'.")

    h_img, w_img = img.shape[:2]
    x, y, w, h = roi_box
    if x + w > w_img or y + h > h_img:
        raise ValueError(f"ROI {roi_box} exceeds frame bounds ({w_img}x{h_img}).")

    roi = img[y : y + h, x : x + w]
    gray = cv2.cvtColor(roi, cv2.COLOR_BGR2GRAY)
    blur = cv2.GaussianBlur(gray, (5, 5), 0)

    if threshold_value > 0:
        _, thresh = cv2.threshold(blur, threshold_value, 255, cv2.THRESH_BINARY_INV)
    else:
        _, thresh = cv2.threshold(blur, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)

    contours, _ = cv2.findContours(thresh, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)

    roi_area = float(max(1, w * h))
    max_area = max((cv2.contourArea(c) for c in contours), default=0.0)
    area_ratio = max_area / roi_area

    passed = area_ratio >= min_area_ratio
    confidence = round(min(0.99, max(0.50, area_ratio * 2.5 if passed else 1.0 - area_ratio)), 4)
    defect_code = None if passed else "MISSING_VIAL"

    return {
        "frame": frame_name,
        "areaRatio": round(area_ratio, 4),
        "passed": passed,
        "confidence": confidence,
        "defectCode": defect_code,
    }


def detect_vial_presence(
    image_path: Path,
    roi_box: tuple[int, int, int, int] = (220, 90, 200, 320),
    min_area_ratio: float = 0.08,
    threshold_value: int = 0,
) -> dict:
    img = cv2.imread(str(image_path))
    if img is None:
        raise FileNotFoundError(f"Cannot read image: {image_path}")
    return detect_vial_presence_frame(img, image_path.name, roi_box, min_area_ratio, threshold_value)


def enqueue_offline(event: dict, queue_file: Path = QUEUE_FILE) -> None:
    queue_file.parent.mkdir(parents=True, exist_ok=True)
    with queue_file.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, separators=(",", ":")) + "\n")


def send_event(event: dict, device_id: str, gateway_url: str = GATEWAY_URL) -> bool:
    url = f"{gateway_url.rstrip('/')}/api/edge/batch"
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


def iter_frames_from_video_or_camera(source: str | int, sample_every: int, tmp_dir: Path):
    cap = cv2.VideoCapture(source)
    if not cap.isOpened():
        raise RuntimeError(f"Cannot open video/camera source: {source}")
    try:
        idx = 0
        emitted = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            idx += 1
            if idx % max(1, sample_every) != 0:
                continue
            emitted += 1
            tmp_path = tmp_dir / f"frame_{emitted:04d}.jpg"
            cv2.imwrite(str(tmp_path), frame)
            yield tmp_path, frame
            tmp_path.unlink(missing_ok=True)
    finally:
        cap.release()


def main() -> int:
    parser = argparse.ArgumentParser(description="P06 Object & Vial Presence Detector")
    parser.add_argument("--input-dir", default="jetson/samples/p06")
    parser.add_argument("--video", default="", help="Optional video file path for replay")
    parser.add_argument("--camera", type=int, default=-1, help="Optional camera index (e.g. 0)")
    parser.add_argument("--sample-every", type=int, default=5)
    parser.add_argument("--roi", default="220,90,200,320", help="x,y,w,h")
    parser.add_argument("--min-area-ratio", type=float, default=0.08)
    parser.add_argument("--threshold", type=int, default=0, help="0=Otsu, >0=fixed inverse threshold")
    parser.add_argument("--run-id", default=os.getenv("RUN_ID", "RUN-PG-01"))
    parser.add_argument("--device-id", default="jetson-nano-b01")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    try:
        roi_box = parse_roi(args.roi)
    except ValueError as exc:
        print(f"[ERROR] {exc}")
        return 2

    tmp_dir = Path(tempfile.mkdtemp(prefix="p06_jetson_"))
    now_iso = datetime.now(timezone.utc).isoformat()
    total = passed_cnt = failed_cnt = missing_cnt = 0

    try:
        items: list[tuple[str, np.ndarray]] = []
        if args.camera >= 0:
            items = list(iter_frames_from_video_or_camera(args.camera, args.sample_every, tmp_dir))
        elif args.video:
            items = list(iter_frames_from_video_or_camera(args.video, args.sample_every, tmp_dir))
        else:
            input_dir = Path(args.input_dir)
            if not input_dir.exists():
                print(f"[ERROR] Input directory not found: {input_dir}")
                return 2
            files = sorted(
                p for p in input_dir.iterdir()
                if p.suffix.lower() in {".png", ".jpg", ".jpeg"}
            )
            for p in files:
                img = cv2.imread(str(p))
                if img is not None:
                    items.append((p.name, img))

        if not items:
            print("[WARN] No frames to process.")
            return 1

        for idx, (frame_name, img) in enumerate(items, start=1):
            det = detect_vial_presence_frame(
                img,
                frame_name=frame_name,
                roi_box=roi_box,
                min_area_ratio=args.min_area_ratio,
                threshold_value=args.threshold,
            )
            total += 1
            if det["passed"]:
                passed_cnt += 1
            else:
                failed_cnt += 1
                if det["defectCode"] == "MISSING_VIAL":
                    missing_cnt += 1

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
            elif send_event(event, args.device_id):
                print(f"[SENT] {det} -> {event['eventId']}")
            else:
                enqueue_offline(event)
                print(f"[OFFLINE] Queued {event['eventId']} ({det['defectCode'] or 'PASS'})")

        print(f"SUMMARY run={args.run_id} total={total} pass={passed_cnt} fail={failed_cnt} missing_vial={missing_cnt}")
        return 0
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
