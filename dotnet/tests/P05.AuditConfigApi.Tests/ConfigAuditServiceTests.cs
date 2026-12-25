using Microsoft.EntityFrameworkCore;
using P05.AuditConfigApi.Data;
using P05.AuditConfigApi.Models;
using P05.AuditConfigApi.Services;
using Xunit;

namespace P05.AuditConfigApi.Tests;

public sealed class ConfigAuditServiceTests
{
    private static AuditDbContext CreateDbContext()
    {
        var options = new DbContextOptionsBuilder<AuditDbContext>()
            .UseInMemoryDatabase($"p05-test-{Guid.NewGuid():N}")
            .Options;
        return new AuditDbContext(options);
    }

    [Fact]
    public async Task UpsertAsync_ShouldRejectInvalidMinConfidence()
    {
        await using var db = CreateDbContext();
        var service = new ConfigAuditService(db);

        var req = new UpsertConfigRequest(
            "RUN-PG-01", 1.5, 10.0, "default-vial", "pasha", "invalid threshold");

        var (ok, error, snapshot) = await service.UpsertAsync(
            "jetson-nano-b01", req, "corr-invalid", CancellationToken.None);

        Assert.False(ok);
        Assert.Null(snapshot);
        Assert.Contains("minConfidence", error);
    }

    [Fact]
    public async Task UpsertAsync_ShouldIncrementVersion_AndRecordAuditLog()
    {
        await using var db = CreateDbContext();
        var service = new ConfigAuditService(db);

        var req1 = new UpsertConfigRequest(
            "RUN-PG-01", 0.80, 10.0, "default-vial", "pasha", "initial config");
        var res1 = await service.UpsertAsync("jetson-nano-b01", req1, "corr-1", CancellationToken.None);

        Assert.True(res1.Ok);
        Assert.Equal(1, res1.Snapshot!.Version);

        var req2 = new UpsertConfigRequest(
            "RUN-PG-01", 0.90, 8.0, "vial-dual-csi", "pasha", "tighten threshold");
        var res2 = await service.UpsertAsync("jetson-nano-b01", req2, "corr-2", CancellationToken.None);

        Assert.True(res2.Ok);
        Assert.Equal(2, res2.Snapshot!.Version);

        var logs = await service.GetAuditLogsAsync("RUN-PG-01", "corr-2", CancellationToken.None);
        Assert.Single(logs);
        Assert.NotNull(logs[0].OldValuesJson);
        Assert.Equal("corr-2", logs[0].CorrelationId);
    }
}
