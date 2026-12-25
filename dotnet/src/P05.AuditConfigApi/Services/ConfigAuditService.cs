using System.Text.Json;
using Microsoft.EntityFrameworkCore;
using Microsoft.EntityFrameworkCore.Storage;
using P05.AuditConfigApi.Data;
using P05.AuditConfigApi.Models;

namespace P05.AuditConfigApi.Services;

public sealed class ConfigAuditService(AuditDbContext db)
{
    public async Task<(bool Ok, string? Error, RunConfigSnapshot? Snapshot)> UpsertAsync(
        string configKey,
        UpsertConfigRequest req,
        string correlationId,
        CancellationToken ct)
    {
        if (string.IsNullOrWhiteSpace(configKey) || string.IsNullOrWhiteSpace(req.RunId))
            return (false, "configKey and runId are required.", null);
        if (req.MinConfidence is < 0.0 or > 1.0)
            return (false, "minConfidence must be between 0.0 and 1.0.", null);
        if (req.MaxDefectRatePct is < 0.0 or > 100.0)
            return (false, "maxDefectRatePct must be between 0.0 and 100.0.", null);
        if (string.IsNullOrWhiteSpace(req.Actor) || string.IsNullOrWhiteSpace(req.Reason))
            return (false, "actor and reason are required for audit trail.", null);

        IDbContextTransaction? tx = db.Database.IsRelational()
            ? await db.Database.BeginTransactionAsync(ct)
            : null;

        await using var _ = tx;

        var existing = await db.RunConfigs.FirstOrDefaultAsync(x => x.ConfigKey == configKey, ct);
        string? oldJson = existing is null
            ? null
            : JsonSerializer.Serialize(new
            {
                existing.RunId,
                existing.MinConfidence,
                existing.MaxDefectRatePct,
                existing.RoiProfile,
                existing.Version
            });

        var now = DateTimeOffset.UtcNow;
        var nextVersion = existing is null ? 1 : existing.Version + 1;

        if (existing is null)
        {
            existing = new RunConfigEntity
            {
                ConfigKey = configKey,
                RunId = req.RunId.Trim(),
                MinConfidence = req.MinConfidence,
                MaxDefectRatePct = req.MaxDefectRatePct,
                RoiProfile = req.RoiProfile.Trim(),
                Version = nextVersion,
                UpdatedBy = req.Actor.Trim(),
                UpdatedAtUtc = now
            };
            db.RunConfigs.Add(existing);
        }
        else
        {
            existing.RunId = req.RunId.Trim();
            existing.MinConfidence = req.MinConfidence;
            existing.MaxDefectRatePct = req.MaxDefectRatePct;
            existing.RoiProfile = req.RoiProfile.Trim();
            existing.Version = nextVersion;
            existing.UpdatedBy = req.Actor.Trim();
            existing.UpdatedAtUtc = now;
        }

        var newJson = JsonSerializer.Serialize(new
        {
            existing.RunId,
            existing.MinConfidence,
            existing.MaxDefectRatePct,
            existing.RoiProfile,
            existing.Version
        });

        db.AuditLogs.Add(new ConfigAuditLogEntity
        {
            ConfigKey = configKey,
            RunId = existing.RunId,
            Action = "UPSERT_CONFIG",
            OldValuesJson = oldJson,
            NewValuesJson = newJson,
            Reason = req.Reason.Trim(),
            Actor = req.Actor.Trim(),
            CorrelationId = correlationId,
            CreatedAtUtc = now
        });

        await db.SaveChangesAsync(ct);
        if (tx is not null)
            await tx.CommitAsync(ct);

        return (true, null, ToSnapshot(existing));
    }

    public async Task<IReadOnlyList<AuditLogEntry>> GetAuditLogsAsync(
        string? runId,
        string? correlationId,
        CancellationToken ct)
    {
        var query = db.AuditLogs.AsNoTracking().AsQueryable();
        if (!string.IsNullOrWhiteSpace(runId))
            query = query.Where(x => x.RunId == runId);
        if (!string.IsNullOrWhiteSpace(correlationId))
            query = query.Where(x => x.CorrelationId == correlationId);

        return await query
            .OrderByDescending(x => x.Id)
            .Take(100)
            .Select(x => new AuditLogEntry(
                x.Id, x.ConfigKey, x.RunId, x.Action,
                x.OldValuesJson, x.NewValuesJson, x.Reason,
                x.Actor, x.CorrelationId, x.CreatedAtUtc))
            .ToListAsync(ct);
    }

    private static RunConfigSnapshot ToSnapshot(RunConfigEntity e) =>
        new(e.ConfigKey, e.RunId, e.MinConfidence, e.MaxDefectRatePct,
            e.RoiProfile, e.Version, e.UpdatedBy, e.UpdatedAtUtc);
}
