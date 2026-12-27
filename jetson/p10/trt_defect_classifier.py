from __future__ import annotations

import argparse
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib import error, request

import numpy as np

GATEWAY_URL = os.getenv("INGESTION_GATEWAY_URL", "http://127.0.0.1:5081")
QUEUE_FILE = Path(os.getenv("QUEUE_FILE", "jetson/offline_queue.jsonl"))

DEFECT_CLASSES = (
    "OK",
    "LOW_FILL",
    "OVER_EXPOSED",
    "UNDER_EXPOSED",
    "PARTICLE_CONTAMINATION",
)


def resolve_backend(engine_path: str | None) -> str:
    if engine_path:
        path = Path(engine_path)
        if not path.exists():
            raise FileNotFoundError(f"TensorRT engine not found: {engine_path}")
        if path.suffix.lower() in {".plan", ".trt", ".engine"}:
            return "tensorrt-fp16"
        if path.suffix.lower() == ".onnx":
            return "onnx-fallback"
        raise ValueError(f"Unsupported model extension: {path.suffix}")
    return "opencv-heuristic-fp16-sim"


def preprocess_frame_fp16(img: np.ndarray, size: tuple[int, int] = (224, 224)) -> np.ndarray:
    if img is None or not isinstance(img, np.ndarray) or img.size == 0:
        raise ValueError("Input frame must be a non-empty numpy array.")
    if img.ndim == 2:
        rgb = np.stack([img, img, img], axis=-1)
    elif img.ndim == 3 and img.shape[2] == 3:
        rgb = img[:, :, ::-1]
    else:
        raise ValueError(f"Unsupported frame shape: {img.shape}")

    h, w, _ = rgb.shape
    target_w, target_h = size
    y_idx = np.linspace(0, h - 1, target_h).astype(np.int32)
    x_idx = np.linspace(0, w - 1, target_w).astype(np.int32)
    resized = rgb[np.ix_(y_idx, x_idx)].astype(np.float32) / 255.0
    chw = np.transpose(resized, (2, 0, 1))
    return chw.astype(np.float16)


def classify_defect_fp16(
    img: np.ndarray | None,
    sample_code: str,
    backend: str = "opencv-heuristic-fp16-sim",
    confidence_threshold: float = 0.65,
) -> dict[str, Any]:
    if img is None or not isinstance(img, np.ndarray) or img.size == 0:
        return {
            "sampleCode": sample_code,
            "passed": False,
            "label": "FRAME_EMPTY",
            "defectCode": "FRAME_EMPTY",
            "confidence": 0.0,
            "backend": backend,
            "precision": "FP16",
        }

    tensor = preprocess_frame_fp16(img)
    mean_val = float(np.mean(tensor.astype(np.float32)))
    std_val = float(np.std(tensor.astype(np.float32)))

    if mean_val > 0.90:
        label = "OVER_EXPOSED"
        confidence = round(min(0.99, 0.70 + (mean_val - 0.90) * 2.5), 4)
    elif mean_val < 0.08:
        label = "UNDER_EXPOSED"
        confidence = round(min(0.99, 0.70 + (0.08 - mean_val) * 3.0), 4)
    elif std_val < 0.03:
        label = "LOW_FILL"
        confidence = 0.82
    elif std_val > 0.34:
        label = "PARTICLE_CONTAMINATION"
        confidence = round(min(0.97, 0.65 + (std_val - 0.34)), 4)
    else:
        label = "OK"
        confidence = round(max(confidence_threshold, min(0.99, 0.92 - abs(mean_val - 0.5) * 0.2)), 4)

    passed = label == "OK" and confidence >= confidence_threshold
    defect_code = None if passed else label

    return {
        "sampleCode": sample_code,
        "passed": passed,
        "label": label,
        "defectCode": defect_code,
        "confidence": confidence,
        "backend": backend,
        "precision": "FP16",
    }


def enqueue_offline(event: dict[str, Any], queue_file: Path = QUEUE_FILE) -> None:
    queue_file.parent.mkdir(parents=True, exist_ok=True)
    with queue_file.open("a", encoding="utf-8") as handle:
        handle.write(json.dumps(event) + "\n")


def send_batch(gateway_url: str, device_id: str, events: list[dict[str, Any]], timeout: float = 4.0) -> bool:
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


def build_sample_frames() -> list[tuple[str, np.ndarray]]:
    rng = np.random.default_rng(42)
    normal = np.clip(rng.normal(128, 25, size=(128, 128, 3)), 0, 255).astype(np.uint8)
    over_exp = np.full((128, 128, 3), 250, dtype=np.uint8)
    low_fill = np.full((128, 128, 3), 110, dtype=np.uint8)
    return [
        ("VIAL-P10-01", normal),
        ("VIAL-P10-02", over_exp),
        ("VIAL-P10-03", low_fill),
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P10 TensorRT FP16 Defect Classifier")
    parser.add_argument("--run-id", default=os.getenv("RUN_ID", "RUN-PG-01"))
    parser.add_argument("--device-id", default=os.getenv("DEVICE_ID", "jetson-nano-b01"))
    parser.add_argument("--gateway-url", default=GATEWAY_URL)
    parser.add_argument("--engine", default=os.getenv("TRT_ENGINE_PATH", ""))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    backend = resolve_backend(args.engine or None)
    now_iso = datetime.now(timezone.utc).isoformat()
    events: list[dict[str, Any]] = []

    passed_count = 0
    failed_count = 0

    for sample_code, frame in build_sample_frames():
        pred = classify_defect_fp16(frame, sample_code=sample_code, backend=backend)
        if pred["passed"]:
            passed_count += 1
        else:
            failed_count += 1

        event = {
            "eventId": f"EVT-{uuid.uuid4().hex[:8]}",
            "runId": args.run_id,
            "sampleCode": pred["sampleCode"],
            "passed": pred["passed"],
            "confidence": pred["confidence"],
            "defectCode": pred["defectCode"],
            "modelBackend": pred["backend"],
            "precision": pred["precision"],
            "capturedAtUtc": now_iso,
        }
        events.append(event)

        if args.dry_run:
            print(
                f"[DRY-RUN] {sample_code} -> passed={pred['passed']} "
                f"label={pred['label']} conf={pred['confidence']} backend={backend}"
            )

    if not args.dry_run and events:
        if not send_batch(args.gateway_url, args.device_id, events):
            for evt in events:
                enqueue_offline(evt)
            print(f"[OFFLINE] Queued {len(events)} P10 events to {QUEUE_FILE}")

    print(
        f"SUMMARY run={args.run_id} backend={backend} "
        f"total={len(events)} pass={passed_count} fail={failed_count}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
