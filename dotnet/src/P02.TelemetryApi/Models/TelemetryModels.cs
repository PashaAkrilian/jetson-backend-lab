namespace P02.TelemetryApi.Models;

public sealed record CreateRunRequest(string RunId, string DeviceId);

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
