#!/usr/bin/env bash
set -euo pipefail

P02_URL="${TELEMETRY_API_URL:-http://127.0.0.1:5080}"
P03_URL="${INGESTION_GATEWAY_URL:-http://127.0.0.1:5081}"
RUN_ID="${RUN_ID:-RUN-PG-01}"

echo "[1/3] Health checks..."
curl -sf "${P02_URL}/health" >/dev/null && echo "  P02: UP" || { echo "  P02: DOWN"; exit 1; }
curl -sf "${P03_URL}/health" >/dev/null && echo "  P03: UP" || { echo "  P03: DOWN"; exit 1; }

echo "[2/3] Yield snapshot (${RUN_ID})..."
curl -sf "${P02_URL}/api/analytics/yield/${RUN_ID}" && echo ""

echo "[3/3] PostgreSQL ingested_events count..."
PGPASSWORD="${PGPASSWORD:-postgres}" psql -h 127.0.0.1 -U postgres -d jetson_lab \
  -c "SELECT COUNT(*) AS total_ingested FROM ingested_events;"
