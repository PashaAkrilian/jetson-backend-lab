from __future__ import annotations

import argparse
import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from jetson.p10.trt_defect_classifier import classify_defect_fp16, enqueue_offline, send_batch

GATEWAY_URL = os.getenv("INGESTION_GATEWAY_URL", "http://127.0.0.1:5081")
QUEUE_FILE = Path(os.getenv("QUEUE_FILE", "jetson/offline_queue.jsonl"))


def build_default_manifest(run_id: str = "RUN-PG-01") -> list[dict[str, Any]]:
    return [
        {
            "sampleCode": "WELL-A01",
            "syntheticMode": "normal",
            "expectedDefect": None,
            "gridRow": 0,
            "gridCol": 0,
            "runId": run_id,
        },
        {
            "sampleCode": "WELL-A02",
            "syntheticMode": "over_exposed",
            "expectedDefect": "OVER_EXPOSED",
            "gridRow": 0,
            "gridCol": 1,
            "runId": run_id,
        },
        {
            "sampleCode": "WELL-B03",
            "syntheticMode": "low_fill",
            "expectedDefect": "LOW_FILL",
            "gridRow": 1,
            "gridCol": 2,
            "runId": run_id,
        },
        {
            "sampleCode": "WELL-C04",
            "syntheticMode": "under_exposed",
            "expectedDefect": "UNDER_EXPOSED",
            "gridRow": 2,
            "gridCol": 3,
            "runId": run_id,
        },
    ]


def load_replay_manifest(manifest_path: Path) -> list[dict[str, Any]]:
    if not manifest_path.is_file():
        raise FileNotFoundError(f"Replay manifest not found: {manifest_path}")

    raw = json.loads(manifest_path.read_text(encoding="utf-8"))
    if isinstance(raw, dict):
        items = raw.get("frames")
        default_run_id = raw.get("runId")
    elif isinstance(raw, list):
        items = raw
        default_run_id = None
    else:
        raise ValueError("Replay manifest must be a JSON object with 'frames' or a JSON list.")

    if not isinstance(items, list) or not items:
        raise ValueError("Replay manifest contains no frame entries.")

    validated: list[dict[str, Any]] = []
    for idx, entry in enumerate(items):
        if not isinstance(entry, dict) or not str(entry.get("sampleCode", "")).strip():
            raise ValueError(f"Invalid manifest entry at index {idx}: 'sampleCode' is required.")
        normalized = dict(entry)
        if default_run_id and "runId" not in normalized:
            normalized["runId"] = default_run_id
        validated.append(normalized)

    return validated


def _synthesize_frame(mode: str, seed: int = 42) -> np.ndarray | None:
    key = mode.strip().lower()
    if key == "empty":
        return None
    if key == "over_exposed":
        return np.full((128, 128, 3), 250, dtype=np.uint8)
    if key == "under_exposed":
        return np.full((128, 128, 3), 10, dtype=np.uint8)
    if key == "low_fill":
        return np.full((128, 128, 3), 110, dtype=np.uint8)
    if key == "particle":
        img = np.zeros((128, 128, 3), dtype=np.uint8)
        img[:, :64, :] = 255
        return img
    rng = np.random.default_rng(seed)
    return np.clip(rng.normal(128, 25, size=(128, 128, 3)), 0, 255).astype(np.uint8)


def evaluate_replay_entry(
    entry: dict[str, Any],
    run_id: str,
    base_dir: Path | None = None,
) -> dict[str, Any]:
    sample_code = str(entry["sampleCode"]).strip()
    frame_path_raw = entry.get("framePath")
    img: np.ndarray | None = None

    if frame_path_raw:
        path = Path(frame_path_raw)
        if not path.is_absolute() and base_dir is not None:
            path = base_dir / path
        img = cv2.imread(str(path))
    else:
        img = _synthesize_frame(str(entry.get("syntheticMode", "normal")))

    pred = classify_defect_fp16(img, sample_code=sample_code)
    event: dict[str, Any] = {
        "eventId": f"EVT-P13-{uuid.uuid4().hex[:8]}",
        "runId": str(entry.get("runId") or run_id),
        "sampleCode": sample_code,
        "passed": pred["passed"],
        "confidence": pred["confidence"],
        "defectCode": pred["defectCode"],
        "capturedAtUtc": datetime.now(timezone.utc).isoformat(),
    }

    for coord_key in ("gridRow", "gridCol", "x", "y"):
        if coord_key in entry:
            event[coord_key] = entry[coord_key]

    expected_matched: bool | None = None
    if "expectedDefect" in entry:
        expected_matched = event["defectCode"] == entry["expectedDefect"]

    return {"event": event, "expectedMatched": expected_matched}


def run_replay(
    entries: list[dict[str, Any]],
    run_id: str,
    device_id: str,
    gateway_url: str = GATEWAY_URL,
    queue_file: Path = QUEUE_FILE,
    base_dir: Path | None = None,
    dry_run: bool = False,
) -> dict[str, Any]:
    events: list[dict[str, Any]] = []
    passed_cnt = 0
    failed_cnt = 0
    matched_cnt = 0
    checked_cnt = 0

    for entry in entries:
        res = evaluate_replay_entry(entry, run_id=run_id, base_dir=base_dir)
        evt = res["event"]
        events.append(evt)
        if evt["passed"]:
            passed_cnt += 1
        else:
            failed_cnt += 1
        if res["expectedMatched"] is not None:
            checked_cnt += 1
            if res["expectedMatched"]:
                matched_cnt += 1

    if not dry_run and events:
        if not send_batch(gateway_url, device_id, events):
            for evt in events:
                enqueue_offline(evt, queue_file=queue_file)

    return {
        "total": len(events),
        "passed": passed_cnt,
        "failed": failed_cnt,
        "checkedExpected": checked_cnt,
        "matchedExpected": matched_cnt,
        "events": events,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P13 Deterministic Frame Replay Harness")
    parser.add_argument("--manifest", default="")
    parser.add_argument("--run-id", default=os.getenv("RUN_ID", "RUN-PG-01"))
    parser.add_argument("--device-id", default=os.getenv("DEVICE_ID", "jetson-nano-b01"))
    parser.add_argument("--gateway-url", default=GATEWAY_URL)
    parser.add_argument("--queue-file", default=str(QUEUE_FILE))
    parser.add_argument("--output-jsonl", default="")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    base_dir: Path | None = None
    if args.manifest:
        manifest_path = Path(args.manifest)
        try:
            entries = load_replay_manifest(manifest_path)
        except (FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
            print(f"[ERROR] {exc}")
            return 2
        base_dir = manifest_path.parent
    else:
        entries = build_default_manifest(args.run_id)

    summary = run_replay(
        entries=entries,
        run_id=args.run_id,
        device_id=args.device_id,
        gateway_url=args.gateway_url,
        queue_file=Path(args.queue_file),
        base_dir=base_dir,
        dry_run=args.dry_run,
    )

    if args.dry_run:
        for evt in summary["events"]:
            print(
                f"[DRY-RUN] {evt['sampleCode']} -> passed={evt['passed']} "
                f"defect={evt['defectCode']} conf={evt['confidence']}"
            )
    elif args.output_jsonl:
        out_path = Path(args.output_jsonl)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(
            "\n".join(json.dumps(e) for e in summary["events"]) + "\n",
            encoding="utf-8",
        )

    print(
        f"SUMMARY run={args.run_id} total={summary['total']} "
        f"pass={summary['passed']} fail={summary['failed']} "
        f"matched={summary['matchedExpected']}/{summary['checkedExpected']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
