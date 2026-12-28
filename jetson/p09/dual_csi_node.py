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
DEFAULT_CSI0_DIR = Path("jetson/samples/p09/csi0")
DEFAULT_CSI1_DIR = Path("jetson/samples/p09/csi1")


def build_gst_pipeline(
    sensor_id: int,
    width: int = 1280,
    height: int = 720,
    fps: int = 30,
    flip_method: int = 0,
) -> str:
    if sensor_id not in (0, 1):
        raise ValueError(f"Unsupported CSI sensor_id: {sensor_id}. Expected 0 or 1.")
    return (
        f"nvarguscamerasrc sensor-id={sensor_id} ! "
        f"video/x-raw(memory:NVMM),width={width},height={height},framerate={fps}/1 ! "
        f"nvvidconv flip-method={flip_method} ! " 
        f"video/x-raw,format=BGRx ! videoconvert ! "
        f"video/x-raw,format=BGR ! appsink drop=true"
    )


def analyze_csi_frame(img: np.ndarray | None, camera_id: str, frame_name: str) -> dict:
    if img is None or not isinstance(img, np.ndarray) or img.size == 0:
        return {
            "cameraId": camera_id,
            "frame": frame_name,
            "valid": False,
            "meanLuma": 0.0,
            "defectCode": "FRAME_EMPTY",
        }

    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if img.ndim == 3 else img
    mean_luma = float(np.mean(gray))
    defect_code = None
    if mean_luma < 15.0:
        defect_code = "UNDER_EXPOSED"
    elif mean_luma > 245.0:
        defect_code = "OVER_EXPOSED"

    return {
        "cameraId": camera_id,
        "frame": frame_name,
        "valid": defect_code is None,
        "meanLuma": round(mean_luma, 2),
        "defectCode": defect_code,
    }


def pair_csi_frames(
    csi0_img: np.ndarray | None,
    csi1_img: np.ndarray | None,
    pair_name: str,
) -> dict:
    top = analyze_csi_frame(csi0_img, "CSI-0", pair_name)
    side = analyze_csi_frame(csi1_img, "CSI-1", pair_name)

    passed = top["valid"] and side["valid"]
    defect_code = top["defectCode"] or side["defectCode"]
    confidence = 0.96 if passed else 0.65

    return {
        "pair": pair_name,
        "passed": passed,
        "confidence": confidence,
        "defectCode": defect_code,
        "csi0": top,
        "csi1": side,
    }


def enqueue_offline(event: dict, queue_file: Path = QUEUE_FILE) -> None:
    queue_file.parent.mkdir(parents=True, exist_ok=True)
    with queue_file.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(event, separators=(",", ":")) + "\n")


def send_batch(gateway_url: str, device_id: str, events: list[dict], timeout: float = 4.0) -> bool:
    url = f"{gateway_url.rstrip('/')}/api/edge/batch"
    body = json.dumps({"deviceId": device_id, "events": events}).encode("utf-8")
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


def collect_frames(folder: Path) -> dict[str, Path]:
    if not folder.exists():
        return {}
    exts = {".png", ".jpg", ".jpeg"}
    return {
        p.name: p
        for p in sorted(folder.iterdir())
        if p.is_file() and p.suffix.lower() in exts
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="P09 Dual-CSI Inspection Node")
    parser.add_argument("--csi0-dir", type=Path, default=DEFAULT_CSI0_DIR)
    parser.add_argument("--csi1-dir", type=Path, default=DEFAULT_CSI1_DIR)
    parser.add_argument("--run-id", default=os.getenv("RUN_ID", "RUN-PG-01"))
    parser.add_argument("--device-id", default=os.getenv("DEVICE_ID", "jetson-nano-b01"))
    parser.add_argument("--gateway-url", default=GATEWAY_URL)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    frame0 = collect_frames(args.csi0_dir)
    frame1 = collect_frames(args.csi1_dir)
    shared_names = sorted(set(frame0.keys()) & set(frame1.keys()))

    if not shared_names:
        print("[WARN] No paired CSI-0/CSI-1 frames found.")
        return 1

    new_iso = datetime.now(timezone.utc).isoformat()
    events: list[dict] = []
    passed_cnt = 0 
    failed_cnt = 0

    for idx, name in enumerate(shared_names, start=1):
        img0 = cv2.imread(str(frame0[name]))
        img1 = cv2.imread(str(frame1[name]))
        paired = pair_csi_frames(img0, img1, name)

        if paired["passed"]:
            passed_cnt += 1
        else:
            failed_cnt += 1

        event = {
            "eventId": f"EVT-09-{uuid.uuid4().hex[:8]}",
            "runId": args.run_id,
            "sampleCode": f"CSI-PAIR-{idx:02d}",
            "passed": paired["passed"],
            "confidence": paired["confidence"],
            "defectCode": paired["defectCode"],
            "capturedAtUtc": new_iso,
        }
        events.append(event)

        if args.dry_run:
            print(f"[DRY-RUN] {paired['pair']} -> passed={paired['passed']} defect={paired['defectCode']}")

    if not args.dry_run:
        if not send_batch(args.gateway_url, args.device_id, events):
            for evt in events:
                enqueue_offline(evt)
            print(f"[OFFLINE] Queued {len(events)} dual-CSI events.")

    print (
        f"SUMMARY run={args.run_id} total={len(events)} "
        f"pass={passed_cnt} fail={failed_cnt}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

        

