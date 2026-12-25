namespace P05.AuditConfigApi.Models;

public sealed record RunConfigSnapshot(
    string ConfigKey,
    string RunId,
    double MinConfidence,
    double MaxDefectRatePct,
    string RoiProfile,
    int Version,
    string UpdatedBy,
    DateTimeOffset UpdatedAtUtc);

public sealed record UpsertConfigRequest(
    string RunId,
    double MinConfidence,
    double MaxDefectRatePct,
    string RoiProfile,
    string Actor,
    string Reason);

public sealed record AuditLogEntry(
    long Id,
    string ConfigKey,
    string RunId,
    string Action,
    string? OldValuesJson,
    string NewValuesJson,
    string Reason,
    string Actor,
    string CorrelationId,
    DateTimeOffset CreatedAtUtc);
