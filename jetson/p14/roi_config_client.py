from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any
from urllib import error, parse, request

CONFIG_API_URL = os.getenv("CONFIG_API_URL", "http://127.0.0.1:5082")
DEFAULT_CACHE_FILE = Path(os.getenv("ROI_CACHE_FILE", "jetson/.cache/roi_config.cache.json"))

ROI_PROFILES: dict[str, dict[str, int]] = {
    "default-vial": {"x": 220, "y": 90, "w": 200, "h": 320},
    "liquid-meniscus": {"x": 250, "y": 110, "w": 140, "h": 280},
    "vial-dual-csi": {"x": 160, "y": 80, "w": 320, "h": 360},
}


def default_roi_config(config_key: str = "jetson-nano-b01", run_id: str = "RUN-PG-01") -> dict[str, Any]:
    return {
        "configKey": config_key,
        "runId": run_id,
        "minConfidence": 0.80,
        "maxDefectRatePct": 10.0,
        "roiProfile": "default-vial",
        "roi": dict(ROI_PROFILES["default-vial"]),
        "version": 0,
    }


def _parse_roi(raw_roi: Any, roi_profile: str) -> dict[str, int]:
    if raw_roi is None:
        profile_roi = ROI_PROFILES.get(roi_profile)
        if profile_roi is None:
            raise ValueError(f"Unknown roiProfile '{roi_profile}' with no explicit roi.")
        return dict(profile_roi)

    if isinstance(raw_roi, str):
        parts = [int(p.strip()) for p in raw_roi.split(",")]
        if len(parts) != 4:
            raise ValueError(f"Invalid ROI string '{raw_roi}'. Expected 'x,y,w,h'.")
        roi = {"x": parts[0], "y": parts[1], "w": parts[2], "h": parts[3]}
    elif isinstance(raw_roi, dict):
        roi = {k: int(raw_roi[k]) for k in ("x", "y", "w", "h")}
    else:
        raise ValueError("ROI must be a dict {x,y,w,h} or 'x,y,w,h' string.")

    if roi["x"] < 0 or roi["y"] < 0 or roi["w"] <= 0 or roi["h"] <= 0:
        raise ValueError(f"Invalid ROI bounds: {roi}")
    return roi


def normalize_and_validate_config(
    raw: dict[str, Any],
    fallback_key: str = "jetson-nano-b01",
) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ValueError("ROI config payload must be a JSON object.")

    def _pick(camel: str, pascal: str, default: Any = None) -> Any:
        if camel in raw:
            return raw[camel]
        if pascal in raw:
            return raw[pascal]
        return default

    config_key = str(_pick("configKey", "ConfigKey", fallback_key)).strip()
    run_id = str(_pick("runId", "RunId", "RUN-PG-01")).strip()
    min_conf = float(_pick("minConfidence", "MinConfidence", 0.80))
    max_defect = float(_pick("maxDefectRatePct", "MaxDefectRatePct", 10.0))
    roi_profile = str(_pick("roiProfile", "RoiProfile", "default-vial")).strip() or "default-vial"
    version = int(_pick("version", "Version", 0))

    if not config_key:
        raise ValueError("configKey must not be empty.")
    if not (0.0 <= min_conf <= 1.0):
        raise ValueError(f"minConfidence out of range [0, 1]: {min_conf}")
    if not (0.0 <= max_defect <= 100.0):
        raise ValueError(f"maxDefectRatePct out of range [0, 100]: {max_defect}")

    roi = _parse_roi(_pick("roi", "Roi", None), roi_profile)

    return {
        "configKey": config_key,
        "runId": run_id,
        "minConfidence": round(min_conf, 4),
        "maxDefectRatePct": round(max_defect, 2),
        "roiProfile": roi_profile,
        "roi": roi,
        "version": version,
    }


def fetch_remote_config(config_api_url: str, config_key: str, timeout: float = 3.0) -> dict[str, Any]:
    url = f"{config_api_url.rstrip('/')}/api/configs/{parse.quote(config_key, safe='')}"
    req = request.Request(url, headers={"Accept": "application/json"}, method="GET")
    with request.urlopen(req, timeout=timeout) as resp:
        if not (200 <= resp.status < 300):
            raise ValueError(f"Unexpected HTTP status {resp.status}")
        payload = json.loads(resp.read().decode("utf-8"))
    return normalize_and_validate_config(payload, fallback_key=config_key)


def save_cached_config(cache_path: Path, config: dict[str, Any]) -> None:
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")


def load_cached_config(cache_path: Path, fallback_key: str = "jetson-nano-b01") -> dict[str, Any] | None:
    if not cache_path.is_file():
        return None
    try:
        raw = json.loads(cache_path.read_text(encoding="utf-8"))
        return normalize_and_validate_config(raw, fallback_key=fallback_key)
    except (OSError, ValueError, KeyError, TypeError, json.JSONDecodeError):
        return None


def resolve_roi_config(
    config_api_url: str,
    config_key: str,
    cache_path: Path = DEFAULT_CACHE_FILE,
    dry_run: bool = False,
) -> tuple[dict[str, Any], str]:
    if not dry_run:
        try:
            remote_cfg = fetch_remote_config(config_api_url, config_key)
            save_cached_config(cache_path, remote_cfg)
            return remote_cfg, "remote"
        except (error.URLError, TimeoutError, OSError, ValueError, KeyError, json.JSONDecodeError):
            pass

    cached = load_cached_config(cache_path, fallback_key=config_key)
    if cached is not None:
        return cached, "cache"

    return default_roi_config(config_key=config_key), "default"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P14 Remote ROI Config Client")
    parser.add_argument("--config-api-url", default=CONFIG_API_URL)
    parser.add_argument("--config-key", default=os.getenv("DEVICE_ID", "jetson-nano-b01"))
    parser.add_argument("--cache-file", default=str(DEFAULT_CACHE_FILE))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    cfg, source = resolve_roi_config(
        config_api_url=args.config_api_url,
        config_key=args.config_key,
        cache_path=Path(args.cache_file),
        dry_run=args.dry_run,
    )
    roi = cfg["roi"]
    roi_str = f"{roi['x']},{roi['y']},{roi['w']},{roi['h']}"
    prefix = "[DRY-RUN]" if args.dry_run else "[CONFIG]"
    print(f"{prefix} source={source} payload={json.dumps(cfg)}")
    print(
        f"SUMMARY config_key={cfg['configKey']} source={source} "
        f"profile={cfg['roiProfile']} roi={roi_str} "
        f"min_conf={cfg['minConfidence']} version={cfg['version']}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
