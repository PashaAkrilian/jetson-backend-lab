#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "${ROOT_DIR}"

REQUIRE_LIVE=0
if [[ "${1:-}" == "--require-live" ]]; then
  REQUIRE_LIVE=1
fi

P02_URL="${TELEMETRY_API_URL:-http://127.0.0.1:5080}"
P03_URL="${INGESTION_GATEWAY_URL:-http://127.0.0.1:5081}"

echo "[1/5] Python syntax check (py_compile)..."
find jetson tools -name '*.py' -print0 | xargs -0 python3 -m py_compile
echo "  py_compile: OK"

echo "[2/5] Python unit tests (jetson/tests)..."
PYTHONPATH=. python3 -m unittest discover -s jetson/tests -p "test_*.py" -v

echo "[3/5] Edge & observability --dry-run checks (P11-P17)..."
PYTHONPATH=. python3 jetson/p11/offline_sync_worker.py --dry-run
PYTHONPATH=. python3 jetson/p12/thermal_heartbeat_agent.py --dry-run
PYTHONPATH=. python3 jetson/p13/replay_harness.py --dry-run
PYTHONPATH=. python3 jetson/p14/roi_config_client.py --dry-run
PYTHONPATH=. python3 tools/health_dashboard.py --dry-run
PYTHONPATH=. python3 tools/heatmap_report.py --dry-run

echo "[4/5] .NET 10 non-WPF build & xUnit tests (skipping P04 WPF on Linux)..."
dotnet build dotnet/JetsonBackendLab.slnx --nologo
dotnet test dotnet/JetsonBackendLab.slnx --no-build --nologo

echo "[5/5] Optional live service health check (P02 :5080 & P03 :5081)..."
LIVE_FAILED=0
if curl -sf --max-time 2 "${P02_URL}/health" >/dev/null 2>&1; then
  echo "  [LIVE] P02.TelemetryApi (${P02_URL}): UP"
else
  echo "  [SKIP] P02.TelemetryApi (${P02_URL}): not running"
  LIVE_FAILED=1
fi

if curl -sf --max-time 2 "${P03_URL}/health" >/dev/null 2>&1; then
  echo "  [LIVE] P03.IngestionGateway (${P03_URL}): UP"
else
  echo "  [SKIP] P03.IngestionGateway (${P03_URL}): not running"
  LIVE_FAILED=1
fi

if [[ "${REQUIRE_LIVE}" -eq 1 && "${LIVE_FAILED}" -ne 0 ]]; then
  echo "[ERROR] --require-live specified, but one or more backend services are not running." >&2
  exit 1
fi

echo "=== CAPSTONE E2E SMOKE CHECK PASSED ==="
