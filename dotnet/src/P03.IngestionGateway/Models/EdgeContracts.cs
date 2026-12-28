namespace P03.IngestionGateway.Models;

public sealed record EdgeHeartbeatRequest(
	string DeviceId,
	double CpuTempC,
	double FreeRamMb,
	int PendingQueueCount,
	DateTimeOffset TimestampUtc,
	string? ThrottleStatus = null,
	double? GpuTempC = null);

public sealed record EdgeInspectionEvent(
	string EventId,
	string RunId,
	string SampleCode,
	bool Passed,
	double Confidence,
	string? DefectCode,
	DateTimeOffset CapturedAtUtc);

public sealed record EdgeBatchRequest(
	string DeviceId,
	IReadOnlyList<EdgeInspectionEvent> Events);
