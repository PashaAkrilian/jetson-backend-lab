using System.Net;
using System.Net.Http.Json;
using Microsoft.AspNetCore.Hosting;
using Microsoft.AspNetCore.Mvc.Testing;
using Microsoft.AspNetCore.TestHost;
using Microsoft.Data.Sqlite;
using Microsoft.EntityFrameworkCore;
using Microsoft.Extensions.DependencyInjection;
using P02.TelemetryApi.Data;
using P02.TelemetryApi.Models;

namespace P02.TelemetryApi.Tests;

public class TelemetryEndpointsTests
{
    [Fact]
    public async Task Endpoints_ShouldPersistRunsResultsAndComputeYield()
    {
        using var connection = new SqliteConnection("DataSource=:memory:");
        await connection.OpenAsync();

        await using var factory = new WebApplicationFactory<Program>()
            .WithWebHostBuilder(builder =>
            {
                builder.ConfigureTestServices(services =>
                {
                    var dbDescriptors = services
                        .Where(d =>
                            d.ServiceType == typeof(DbContextOptions<TelemetryDbContext>) ||
                            d.ServiceType == typeof(DbContextOptions) ||
                            (d.ServiceType.IsGenericType &&
                             d.ServiceType.GenericTypeArguments.Contains(typeof(TelemetryDbContext))))
                        .ToList();

                    foreach (var descriptor in dbDescriptors)
                        services.Remove(descriptor);

                    services.AddDbContext<TelemetryDbContext>(options =>
                        options.UseSqlite(connection));
                });
            });

        using (var scope = factory.Services.CreateScope())
        {
            var db = scope.ServiceProvider.GetRequiredService<TelemetryDbContext>();
            await db.Database.EnsureCreatedAsync();
        }

        using var client = factory.CreateClient();

        // 0. GET /health -> 200 OK
        var healthRes = await client.GetAsync("/health");
        Assert.Equal(HttpStatusCode.OK, healthRes.StatusCode);

        // 1. POST /api/runs -> 201 Created, duplicate -> 200 OK (idempotent)
        var runReq = new { runId = "RUN-001", instrumentId = "jetson-nano-01" };
        var createRes = await client.PostAsJsonAsync("/api/runs", runReq);
        Assert.Equal(HttpStatusCode.Created, createRes.StatusCode);
        Assert.Equal("/api/runs/RUN-001", createRes.Headers.Location?.ToString());

        var createdBody = await createRes.Content.ReadFromJsonAsync<RunResponse>();
        Assert.NotNull(createdBody);
        Assert.Equal("RUN-001", createdBody.RunId);
        Assert.Equal("jetson-nano-01", createdBody.InstrumentId);
        Assert.Equal("Active", createdBody.Status);

        var duplicateRes = await client.PostAsJsonAsync("/api/runs", runReq);
        Assert.Equal(HttpStatusCode.OK, duplicateRes.StatusCode);

        var duplicateBody = await duplicateRes.Content.ReadFromJsonAsync<RunResponse>();
        Assert.NotNull(duplicateBody);
        Assert.Equal("RUN-001", duplicateBody.RunId);
        Assert.Equal("jetson-nano-01", duplicateBody.InstrumentId);

        // 2. POST /api/results -> 404 for unknown run, 202 Accepted for existing run
        var missingRunRes = await client.PostAsJsonAsync(
            "/api/results",
            new InspectionResultRequest("RUN-404", "SMP-0", true, 0.95));
        Assert.Equal(HttpStatusCode.NotFound, missingRunRes.StatusCode);

        var r1 = await client.PostAsJsonAsync("/api/results", new InspectionResultRequest("RUN-001", "SMP-1", true, 0.99));
        var r2 = await client.PostAsJsonAsync("/api/results", new InspectionResultRequest("RUN-001", "SMP-2", true, 0.94));
        var r3 = await client.PostAsJsonAsync("/api/results", new InspectionResultRequest("RUN-001", "SMP-3", false, 0.42, "SCRATCH"));
        Assert.Equal(HttpStatusCode.Accepted, r1.StatusCode);
        Assert.Equal("/api/analytics/yield/RUN-001", r1.Headers.Location?.ToString());
        Assert.Equal(HttpStatusCode.Accepted, r2.StatusCode);
        Assert.Equal(HttpStatusCode.Accepted, r3.StatusCode);

        // 3. GET /api/analytics/yield/{runId} -> 200 OK with expected metrics, 404 for unknown run
        var yieldRes = await client.GetAsync("/api/analytics/yield/RUN-001");
        Assert.Equal(HttpStatusCode.OK, yieldRes.StatusCode);

        var yieldBody = await yieldRes.Content.ReadFromJsonAsync<YieldResponse>();
        Assert.NotNull(yieldBody);
        Assert.Equal("RUN-001", yieldBody.RunId);
        Assert.Equal(3, yieldBody.Total);
        Assert.Equal(2, yieldBody.Passed);
        Assert.Equal(1, yieldBody.Failed);
        Assert.Equal(66.67, yieldBody.YieldPercent);

        var missingYieldRes = await client.GetAsync("/api/analytics/yield/RUN-404");
        Assert.Equal(HttpStatusCode.NotFound, missingYieldRes.StatusCode);
    }

    [Fact]
    public void TelemetryDbContext_WithNpgsql_MapsExpectedTables()
    {
        var options = new DbContextOptionsBuilder<TelemetryDbContext>()
            .UseNpgsql("Host=localhost;Port=5432;Database=jetson_telemetry;Username=postgres;Password=postgres")
            .Options;

        using var db = new TelemetryDbContext(options);

        var runsEntity = db.Model.FindEntityType(typeof(TestRunEntity));
        var resultsEntity = db.Model.FindEntityType(typeof(InspectionResultEntity));

        Assert.NotNull(runsEntity);
        Assert.NotNull(resultsEntity);
        Assert.Equal("test_runs", runsEntity.GetTableName());
        Assert.Equal("inspection_results", resultsEntity.GetTableName());
    }
}
