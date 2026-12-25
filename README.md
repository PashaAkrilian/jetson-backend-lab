# Jetson Backend Lab

End-to-end telemetry pipeline for edge inspection (targeting Jetson edge worker + .NET 10 backend + PostgreSQL), kept on a single `main` branch.

## Architecture
`jetson/edge_worker.py` -> `P03.IngestionGateway` (:5081) -> `P02.TelemetryApi` (:5080) -> `PostgreSQL (jetson_lab)`
Operator monitoring (Linux): `tools/operator_cli.py` (polls yield & checks `/health`).

## Quick Run (Linux)
```bash
export ConnectionStrings__TelemetryDb="Host=127.0.0.1;Port=5432;Database=jetson_lab;Username=postgres;Password=postgres"

# 1. Unit tests (P03)
dotnet test dotnet/tests/P03.IngestionGateway.Tests/P03.IngestionGateway.Tests.csproj --no-restore

# 2. Start P02 & P03 in separate terminals
dotnet run --project dotnet/src/P02.TelemetryApi/P02.TelemetryApi.csproj --no-build --urls "[http://127.0.0.1:5080](http://127.0.0.1:5080)"
dotnet run --project dotnet/src/P03.IngestionGateway/P03.IngestionGateway.csproj --no-build --urls "[http://127.0.0.1:5081](http://127.0.0.1:5081)"

# 3. Flush edge queue / send events & monitor
python3 jetson/edge_worker.py
python3 tools/operator_cli.py
