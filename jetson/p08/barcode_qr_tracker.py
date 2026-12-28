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

def load_manifest(manifest_path: Path | None) -> set[str]:
    if manifest_path is None or not manifest_path.exists():
        return set()
    data = json.loads(manifest_path.read_text(encoding="utf-8"))
    if isinstance(data, dict):
        codes = data.get("expectedCodes", [])
    elif isinstance(data, list):
        codes = data
    else:
        raise ValueError("Invalid manifest format: expected dict or list.")
    return {str(c).strip() for c in codes if str(c).strip()}


def decode_qr_codes(img: np.ndarray) -> list[str]:
    if img is None or img.size == 0:
        raise ValueError("Invalid frame for QR decoding.")
    detector = cv2.QRCodeDetector()
    decoded_list: list[str] = []

    if hasattr(detector, "detectAndDecodeMulti"):
        ok, decoded_info, _, _ = detector.detectAndDecodeMulti(img)
        if ok and decoded_info:
            for val in decoded_info:
                cleaned = val.strip()
                if cleaned:
                    decoded_list.append(cleaned)
        if decoded_list:
            return decoded_list

    text, _, _ = detector.detectAndDecode(img)
    if text and text.strip():
        decoded_list.append(text.strip())
    return decoded_list


def track_sample_frame(
    img: np.ndarray,
    frame_name: str,
    expected_codes: set[str],
    seen_codes: set[str],
) -> dict:
    codes = decode_qr_codes(img)
    primary = codes[0] if codes else ""

    if not primary:
        return {
            "frame": frame_name,
            "code": None,
            "passed": False,
            "confidence": 0.50,
            "defectCode": "UNREADABLE_CODE",
        }

    if expected_codes and primary not in expected_codes:
        return {
            "frame": frame_name,
            "code": primary, 
            "passed": False,
            "confidence": 0.90,
            "defectCode": "UNKNOWN_SAMPLE",
        }

    if primary in seen_codes:
        return {
            "frame": frame_name,
            "code": primary,
            "passed": False,
            "confidence": 0.98,
            "defectCode": "DUPLICATE_SAMPLE",
        }

    seen_codes.add(primary)
    return {
        "frame": frame_name,
        "code": primary,
        "passed": True,
        "confidence": 0.98,
        "defectCode": None,
    }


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


def main() -> int:
    parser = argparse.ArgumentParser(description="P08 Barcode/QR Sample Traker")
    parser.add_argument("--input-dir", default="jetson/samples/p08")
    parser.add_argument("--manifest", default="jetson/samples/p08/manifest.json")
    parser.add_argument("--run-id", default=os.getenv("RUN_ID", "RUN-PG-01"))
    parser.add_argument("--device-id", default="jetson-nano-b01")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    input_dir = Path(args.input_dir)
    if not input_dir.exists():
        print(f"[ERROR] Input directory not found: {input_dir}")
        return 2

    manifest_path = Path(args.manifest) if args.manifest else None
    expected_codes = load_manifest(manifest_path)
    seen_codes: set[str] = set()

    files = sorted(
        p for p in input_dir.iterdir()
        if p.suffix.lower() in {".png", ".jpg", ".jpeg"}
    )
    if not files:
        print("[WARN] No Image frames found for QR/barcode tracking.")
        return 1

    now_iso = datetime.now(timezone.utc).isoformat()
    total = passed_cnt = failed_cnt = 0 
    defect_counts: dict[str, int] = {}

    for idx, path in enumerate(files, start=1):
        img = cv2.imread(str(path))
        if img is None:
            continue
        res = track_sample_frame(img, path.name, expected_codes, seen_codes)
        total +=1
        if res["passed"]:
            passed_cnt += 1
        else:
            failed_cnt += 1
            dcode = res["defectCode"] or "UNKNOWN_DEFECT"
            defect_counts[dcode] = defect_counts.get(dcode, 0) + 1

        event = {
            "eventId": f"EVT-P08-{uuid.uuid4().hex[:8]}",
            "runId": args.run_id,
            "sampleCode": res["code"] or f"SCAN-P08-{idx:02d}",
            "passed": res["passed"],
            "confidence": res["confidence"],
            "defectCode": res["defectCode"],
            "capturedAtUtc": now_iso,
        }

        if args.dry_run:
            print(f"[DRY-RUN] {res} -> {event['sampleCode']}")
        elif send_event(event, args.device_id):
            print(f"[SENT] {res} -> {event['eventId']}")
        else:
            enqueue_offline(event)
            print(f"[OFFLINE] Queued {event['eventId']} ({res['defectCode'] or 'PASS'})")


    print(
        f"SUMMARY run={args.run_id} total={total} pass={passed_cnt} "
        f"fail={failed_cnt} defects={json.dumps(defect_counts, sort_keys=True)}"
    )
    return 0

if __name__ == "__main__":
    raise SystemExit(main())

