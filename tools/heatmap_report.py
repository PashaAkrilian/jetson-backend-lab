from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

from tools.spc_report import parse_pg_config

WELL_RE = re.compile(r"([A-Ha-h])\s*[-_]?(\d{1,2})\b")
NUM_RE = re.compile(r"(\d+)$")


def sample_dry_run_events(run_id: str = "RUN-PG-01") -> list[dict[str, Any]]:
    return [
        {"runId": run_id, "sampleCode": "WELL-A01", "passed": True, "defectCode": None, "gridRow": 0, "gridCol": 0},
        {"runId": run_id, "sampleCode": "WELL-A02", "passed": False, "defectCode": "OVER_EXPOSED", "gridRow": 0, "gridCol": 1},
        {"runId": run_id, "sampleCode": "WELL-A02", "passed": False, "defectCode": "OVER_EXPOSED", "gridRow": 0, "gridCol": 1},
        {"runId": run_id, "sampleCode": "WELL-B03", "passed": False, "defectCode": "LOW_FILL", "gridRow": 1, "gridCol": 2},
        {"runId": run_id, "sampleCode": "WELL-C04", "passed": False, "defectCode": "PARTICLE_CONTAMINATION", "gridRow": 2, "gridCol": 3},
        {"runId": "OTHER-RUN", "sampleCode": "WELL-H12", "passed": False, "defectCode": "LOW_FILL", "gridRow": 7, "gridCol": 11},
    ]


def load_events_from_file(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        raise FileNotFoundError(f"Events file not found: {path}")
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        return []
    if text.startswith("["):
        data = json.loads(text)
        return [item for item in data if isinstance(item, dict)]

    events: list[dict[str, Any]] = []
    for line in text.splitlines():
        cleaned = line.strip()
        if not cleaned:
            continue
        parsed = json.loads(cleaned)
        if isinstance(parsed, dict):
            events.append(parsed)
    return events


def fetch_events_from_db(run_id: str) -> list[dict[str, Any]]:
    cfg = parse_pg_config()
    if cfg is None:
        raise RuntimeError("PostgreSQL environment variables (e.g. ConnectionStrings__TelemetryDb) are not set.")

    psql_bin = shutil.which("psql")
    if not psql_bin:
        raise RuntimeError("psql is not installed.")

    sql = (
        "SELECT run_id, sample_code, passed, COALESCE(defect_code, '') "
        "FROM inspection_results WHERE run_id = :'run_id' ORDER BY id ASC;\n"
    )
    env = {**os.environ, "PGCONNECT_TIMEOUT": "4"}
    if cfg["password"]:
        env["PGPASSWORD"] = cfg["password"]

    proc = subprocess.run(
        [
            psql_bin, "-X", "-q", "-A", "-t", "-F", "\t",
            "-v", "ON_ERROR_STOP=1",
            "-h", cfg["host"], "-p", str(cfg["port"]),
            "-U", cfg["user"], "-d", cfg["dbname"],
            "-v", f"run_id={run_id}",
        ],
        input=sql,
        text=True,
        capture_output=True,
        env=env,
        timeout=5.0,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError((proc.stderr or proc.stdout or f"psql exited {proc.returncode}").strip())

    events: list[dict[str, Any]] = []
    for line in proc.stdout.splitlines():
        parts = line.split("\t")
        if len(parts) < 4:
            continue
        r_id, sample_code, passed_raw, defect = parts[:4]
        events.append(
            {
                "runId": r_id.strip(),
                "sampleCode": sample_code.strip(),
                "passed": passed_raw.strip().lower() in ("t", "true", "1"),
                "defectCode": defect.strip() or None,
            }
        )
    return events


def resolve_cell(event: dict[str, Any], rows: int, cols: int) -> tuple[int, int]:
    if "gridRow" in event and "gridCol" in event:
        r = max(0, min(rows - 1, int(event["gridRow"])))
        c = max(0, min(cols - 1, int(event["gridCol"])))
        return (r, c)

    if "x" in event and "y" in event:
        fw = max(1.0, float(event.get("frameWidth", 640.0)))
        fh = max(1.0, float(event.get("frameHeight", 480.0)))
        x_val = float(event["x"])
        y_val = float(event["y"])
        col = int((x_val if x_val <= 1.0 else x_val / fw) * cols)
        row = int((y_val if y_val <= 1.0 else y_val / fh) * rows)
        return (max(0, min(rows - 1, row)), max(0, min(cols - 1, col)))

    sample = str(event.get("sampleCode", "")).strip()
    well_match = WELL_RE.search(sample)
    if well_match:
        r = ord(well_match.group(1).upper()) - ord("A")
        c = int(well_match.group(2)) - 1
        return (max(0, min(rows - 1, r)), max(0, min(cols - 1, c)))

    num_match = NUM_RE.search(sample)
    if num_match:
        idx = max(0, int(num_match.group(1)) - 1) % max(1, rows * cols)
        return (idx // cols, idx % cols)

    return (0, 0)


def _cell_label(row: int, col: int) -> str:
    row_char = chr(ord("A") + (row % 26))
    return f"{row_char}{col + 1:02d}"


def build_heatmap(
    events: list[dict[str, Any]],
    run_id: str,
    rows: int = 8,
    cols: int = 12,
) -> dict[str, Any]:
    if rows <= 0 or cols <= 0:
        raise ValueError("Grid rows and cols must be positive integers.")

    matrix = [[0 for _ in range(cols)] for _ in range(rows)]
    defect_counts: dict[str, int] = {}
    total_events = 0
    total_defects = 0

    for evt in events:
        if str(evt.get("runId", "")) != run_id:
            continue
        total_events += 1
        passed = bool(evt.get("passed", True))
        defect_code = evt.get("defectCode")
        if passed and not defect_code:
            continue

        r, c = resolve_cell(evt, rows, cols)
        matrix[r][c] += 1
        total_defects += 1
        code = str(defect_code).strip() if defect_code else "UNSPECIFIED"
        defect_counts[code] = defect_counts.get(code, 0) + 1

    hotspots: list[dict[str, Any]] = []
    for r in range(rows):
        for c in range(cols):
            if matrix[r][c] > 0:
                hotspots.append({"cell": _cell_label(r, c), "row": r, "col": c, "defects": matrix[r][c]})
    hotspots.sort(key=lambda item: (-item["defects"], item["row"], item["col"]))

    return {
        "runId": run_id,
        "rows": rows,
        "cols": cols,
        "totalEvents": total_events,
        "totalDefects": total_defects,
        "matrix": matrix,
        "defectCounts": dict(sorted(defect_counts.items(), key=lambda kv: (-kv[1], kv[0]))),
        "hotspots": hotspots[:10],
    }


def render_ascii_heatmap(report: dict[str, Any]) -> str:
    rows = int(report["rows"])
    cols = int(report["cols"])
    matrix = report["matrix"]
    col_header = "    " + " ".join(f"{c + 1:02d}" for c in range(cols))
    lines = [
        f"HEATMAP RUN={report['runId']} grid={rows}x{cols} "
        f"events={report['totalEvents']} defects={report['totalDefects']}",
        col_header,
    ]
    for r in range(rows):
        row_label = chr(ord("A") + (r % 26))
        cells = []
        for c in range(cols):
            val = int(matrix[r][c])
            cells.append(" ." if val == 0 else (f"{val:2d}" if val < 100 else "##"))
        lines.append(f" {row_label}  " + " ".join(cells))

    if report["hotspots"]:
        hs = ", ".join(f"{h['cell']}={h['defects']}" for h in report["hotspots"][:5])
        lines.append(f"hotspots: {hs}")
    else:
        lines.append("hotspots: none")

    if report["defectCounts"]:
        dc = ", ".join(f"{k}={v}" for k, v in report["defectCounts"].items())
        lines.append(f"defects: {dc}")

    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="P17 Plate/Grid Defect Heatmap Report")
    parser.add_argument("--run-id", default=os.getenv("RUN_ID", "RUN-PG-01"))
    parser.add_argument("--input", default="", help="Path to events JSON/JSONL file")
    parser.add_argument("--from-db", action="store_true", help="Load events from PostgreSQL")
    parser.add_argument("--rows", type=int, default=8)
    parser.add_argument("--cols", type=int, default=12)
    parser.add_argument("--format", choices=("ascii", "json"), default="ascii")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    try:
        if args.input:
            events = load_events_from_file(Path(args.input))
        elif args.from_db:
            events = fetch_events_from_db(args.run_id)
        elif args.dry_run:
            events = sample_dry_run_events(args.run_id)
        else:
            default_q = Path(os.getenv("QUEUE_FILE", "jetson/offline_queue.jsonl"))
            events = load_events_from_file(default_q) if default_q.is_file() else sample_dry_run_events(args.run_id)
        report = build_heatmap(events, run_id=args.run_id, rows=args.rows, cols=args.cols)
    except (FileNotFoundError, ValueError, RuntimeError, json.JSONDecodeError) as exc:
        print(f"[ERROR] {exc}")
        return 2

    if args.format == "json":
        print(json.dumps(report, indent=2))
    else:
        print(render_ascii_heatmap(report))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
