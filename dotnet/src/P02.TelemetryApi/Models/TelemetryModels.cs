namespace P02.TelemetryApi.Models;

public sealed record CreateRunRequest(
    string RunId,
    string? InstrumentId = null,
    string? DeviceId = null)
{
    public string? EffectiveInstrumentId =>
        !string.IsNullOrWhiteSpace(InstrumentId) ? InstrumentId.Trim()
        : !string.IsNullOrWhiteSpace(DeviceId) ? DeviceId.Trim()
        : null;
}

public sealed record RunResponse(
    string RunId,
    string InstrumentId,
    string Status);

public sealed record InspectionResultRequest(
    string RunId,
    string SampleCode,
    bool Passed,
    double Confidence,
    string? DefectCode = null);

public sealed record YieldResponse(
    string RunId,
    int Total,
    int Passed,
    int Failed,
    double YieldPercent);
