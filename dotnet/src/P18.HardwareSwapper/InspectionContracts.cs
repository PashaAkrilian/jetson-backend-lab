namespace P18.HardwareSwapper;

public enum InspectionSourceMode
{
    Simulator,
    JetsonHttp
}

public sealed record InspectionReading(
    string EventId,
    string RunId,
    string SampleCode,
    bool Passed,
    double Confidence,
    string? DefectCode,
    string SourceName,
    DateTimeOffset CapturedAtUtc);

public sealed record HardwareSwapperOptions(
    InspectionSourceMode Mode,
    string DeviceId = "jetson-nano-b01",
    Uri? JetsonBaseUri = null,
    TimeSpan? Timeout = null);

public interface IInspectionSource
{
    string SourceName { get; }
    InspectionSourceMode Mode { get; }
    Task<InspectionReading> InspectAsync(string runId, string sampleCode, CancellationToken ct = default);
}
