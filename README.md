# Jetson Backend Lab

Monorepo pembelajaran dan integrasi 20 proyek bertahap (`P01`–`P20`) yang memisahkan **Backend C#/.NET 10 + PostgreSQL** di PC/laptop Linux dan **Edge Vision / Telemetry Worker (Python 3)** di **NVIDIA Jetson Nano 4GB B01** — dikelola pada satu branch `main`.

## Arsitektur & Alur Data

```text
+-------------------------------------------------------------------+
|  NVIDIA Jetson Nano 4GB B01 (Edge Worker: P06–P14)                |
|  Vial/Meniscus/QR/Dual-CSI/TRT FP16 -> Offline JSONL Queue (P11)  |
|  Thermal & RAM Heartbeat (P12) | Replay (P13) | ROI Client (P14)  |
+---------------------------------+---------------------------------+
                                  | HTTP POST /api/edge/batch
                                  | HTTP POST /api/edge/heartbeat
                                  v
+-------------------------------------------------------------------+
|  P03.IngestionGateway (:5081)                                     |
|  Idempotent EventId dedup (ingested_events) + Latest Heartbeats   |
+---------------------------------+---------------------------------+
                                  | HTTP POST /api/results
                                  v
+-------------------------------------------------------------------+
|  P02.TelemetryApi (:5080)  &  P05.AuditConfigApi (:5082)          |
|  Runs, Results, Yield API  |  Versioned ROI Config & Audit Trail  |
+---------------------------------+---------------------------------+
                                  | EF Core / Npgsql
                                  v
+-------------------------------------------------------------------+
|  PostgreSQL (jetson_lab)                                          |
|  test_runs | inspection_results | ingested_events | audit_logs    |
+---------------------------------+---------------------------------+
                                  |
                                  v
+-------------------------------------------------------------------+
|  Operator & Observability Layer                                   |
|  Linux CLI: operator_cli.py, health_dashboard.py (P15),           |
|             spc_report.py (P16), heatmap_report.py (P17)          |
|  Windows WPF: P04.OperatorDashboard (net10.0-windows, CI Windows) |
|  .NET Core Modules: P01 Queue, P18 HardwareSwapper, P19 Watchdog  |
+-------------------------------------------------------------------+
```

## Peta 20 Proyek (`P01`–`P20`)

| Kode | Lokasi | Stack | Ringkasan |
|---|---|---|---|
| **P01** | `dotnet/src/P01.InstrumentQueue` | .NET 10 / xUnit | Antrean instrumen asinkron (`SemaphoreSlim`, `CancellationToken`, `MockInstrumentModule`). |
| **P02** | `dotnet/src/P02.TelemetryApi` | ASP.NET Core / EF Core / PG | Telemetry API (`:5080`): `POST /api/runs`, `POST /api/results`, `GET /api/analytics/yield/{runId}`, `/health`. |
| **P03** | `dotnet/src/P03.IngestionGateway` | ASP.NET Core / Npgsql | Gateway edge (`:5081`): `POST /api/edge/batch`, `POST/GET /api/edge/heartbeat(s)`, deduplikasi `ingested_events`. |
| **P04** | `dotnet/src/P04.OperatorDashboard` + `tools/operator_cli.py` | WPF (`net10.0-windows`) / Python | Dashboard operator Windows (build khusus CI Windows) + monitor CLI Linux. |
| **P05** | `dotnet/src/P05.AuditConfigApi` | ASP.NET Core / EF Core | Konfigurasi ROI/threshold berversi (`GET/PUT /api/configs/{key}`) & audit log `X-Correlation-Id`. |
| **P06** | `jetson/p06/vial_presence_detector.py` | Python / OpenCV | Detektor keberadaan vial berbasis ROI + fallback offline JSONL. |
| **P07** | `jetson/p07/liquid_level_estimator.py` | Python / OpenCV | Estimator tinggi cairan & meniskus (gradien Sobel vertikal). |
| **P08** | `jetson/p08/barcode_qr_tracker.py` | Python / OpenCV | Pelacak QR/barcode sampel terhadap manifest + deteksi duplikat. |
| **P09** | `jetson/p09/dual_csi_node.py` | Python / GStreamer / OpenCV | Node kamera ganda MIPI CSI-2 (`nvarguscamerasrc`) & validasi eksposur. |
| **P10** | `jetson/p10/trt_defect_classifier.py` | Python / NumPy / TensorRT | Klasifikasi cacat FP16 (`.plan`/`.engine`/`.onnx` atau fallback heuristik FP16). |
| **P11** | `jetson/p11/offline_sync_worker.py` | Python 3 | Sinkronisasi antrean offline JSONL (rotasi `.1`, retry/backoff, rewrite antrean). |
| **P12** | `jetson/p12/thermal_heartbeat_agent.py` | Python 3 / sysfs / procfs | Agen heartbeat suhu & RAM (`NORMAL` / `WARM_THROTTLE` / `CRITICAL_THROTTLE`). |
| **P13** | `jetson/p13/replay_harness.py` | Python 3 / OpenCV / NumPy | Replay harness deterministik berbasis manifest frame & koordinat grid. |
| **P14** | `jetson/p14/roi_config_client.py` | Python 3 | Klien konfigurasi ROI remote (P05) dengan fallback cache lokal & default aman. |
| **P15** | `tools/health_dashboard.py` | Python 3 | Dashboard CLI ringkasan suhu, RAM, antrean, dan status throttling armada edge. |
| **P16** | `tools/spc_report.py` | Python 3 / PostgreSQL | Laporan Statistical Process Control (p-chart 3-sigma) & pareto cacat PostgreSQL. |
| **P17** | `tools/heatmap_report.py` | Python 3 | Agregasi koordinat cacat per plate/grid berdasarkan `runId` (output ASCII & JSON). |
| **P18** | `dotnet/src/P18.HardwareSwapper` | .NET 10 / xUnit | Abstraksi Factory/Strategy `IInspectionSource` untuk switch simulator lokal vs HTTP Jetson. |
| **P19** | `dotnet/src/P19.WatchdogSim` | .NET 10 / xUnit | Simulator watchdog heartbeat timeout yang memicu `CancellationTokenSource.Cancel()` & status `Faulted`. |
| **P20** | `capstone/smoke_e2e.sh` + `tools/smoke_pipeline.sh` | Bash / CLI | Verifikasi integrasi end-to-end (Python tests, `--dry-run`, `.NET` non-WPF, & cek `/health`). |

## Verifikasi Standar (Linux)

> **Catatan Linux:** Jangan jalankan `dotnet build`/`dotnet test` pada `P04.OperatorDashboard` (`net10.0-windows`) di Linux. Gunakan `dotnet/JetsonBackendLab.slnx` yang hanya berisi seluruh proyek non-WPF.

```bash
# 1. Verifikasi end-to-end lengkap (P01–P20 non-WPF)
bash capstone/smoke_e2e.sh

# 2. Atau jalankan secara terpisah:
find jetson tools -name '*.py' -print0 | xargs -0 python3 -m py_compile
PYTHONPATH=. python3 -m unittest discover -s jetson/tests -p "test_*.py" -v

PYTHONPATH=. python3 jetson/p11/offline_sync_worker.py --dry-run
PYTHONPATH=. python3 jetson/p12/thermal_heartbeat_agent.py --dry-run
PYTHONPATH=. python3 jetson/p13/replay_harness.py --dry-run
PYTHONPATH=. python3 jetson/p14/roi_config_client.py --dry-run
PYTHONPATH=. python3 tools/health_dashboard.py --dry-run
PYTHONPATH=. python3 tools/heatmap_report.py --dry-run

dotnet build dotnet/JetsonBackendLab.slnx
dotnet test dotnet/JetsonBackendLab.slnx --no-build
```

## Menjalankan Layanan Backend Live (PostgreSQL + P02 + P03)

```bash
export ConnectionStrings__TelemetryDb="Host=127.0.0.1;Port=5432;Database=jetson_lab;Username=postgres;Password=postgres"

# Inisialisasi skema tabel PostgreSQL (test_runs, inspection_results, ingested_events)
psql -h 127.0.0.1 -U postgres -d jetson_lab -f dotnet/src/P02.TelemetryApi/Sql/init.sql

# Jalankan P02 & P03 di terminal terpisah
dotnet run --project dotnet/src/P02.TelemetryApi/P02.TelemetryApi.csproj --urls "http://127.0.0.1:5080"
dotnet run --project dotnet/src/P03.IngestionGateway/P03.IngestionGateway.csproj --urls "http://127.0.0.1:5081"

# Kirim batch & heartbeat, lalu pantau
python3 jetson/edge_worker.py
python3 tools/operator_cli.py
bash tools/smoke_pipeline.sh
```
