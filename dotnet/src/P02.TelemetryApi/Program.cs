using Microsoft.EntityFrameworkCore;
using P02.TelemetryApi.Data;
using P02.TelemetryApi.Models;
using Serilog;

var builder = WebApplication.CreateBuilder(args);

Log.Logger = new LoggerConfiguration()
    .WriteTo.Console()
    .CreateLogger();
builder.Host.UseSerilog();

var connectionString = builder.Configuration.GetConnectionString("TelemetryDb")
    ?? throw new InvalidOperationException("Connection string 'TelemetryDb' is not configured.");

builder.Services.AddDbContext<TelemetryDbContext>(options =>
    options.UseNpgsql(connectionString));

var app = builder.Build();

app.MapPost("/api/runs", async (CreateRunRequest req, TelemetryDbContext db, CancellationToken ct) =>
{
    if (await db.TestRuns.AnyAsync(r => r.RunId == req.RunId, ct))
        return Results.Conflict(new { message = $"Run '{req.RunId}' already exists." });

    db.TestRuns.Add(new TestRunEntity
    {
        RunId = req.RunId,
        DeviceId = req.DeviceId,
        Status = "Active",
        CreatedAt = DateTimeOffset.UtcNow
    });

    try
    {
        await db.SaveChangesAsync(ct);
    }
    catch (DbUpdateException)
    {
        if (await db.TestRuns.AsNoTracking().AnyAsync(r => r.RunId == req.RunId, ct))
            return Results.Conflict(new { message = $"Run '{req.RunId}' already exists." });
        throw;
    }

    return Results.Created($"/api/runs/{req.RunId}", req);
});

app.MapPost("/api/results", async (InspectionResultRequest req, TelemetryDbContext db, CancellationToken ct) =>
{
    if (!await db.TestRuns.AnyAsync(r => r.RunId == req.RunId, ct))
        return Results.NotFound(new { message = $"Run '{req.RunId}' not found." });

    db.InspectionResults.Add(new InspectionResultEntity
    {
        RunId = req.RunId,
        SampleCode = req.SampleCode,
        Passed = req.Passed,
        Confidence = req.Confidence,
        DefectCode = req.DefectCode,
        CreatedAt = DateTimeOffset.UtcNow
    });

    await db.SaveChangesAsync(ct);
    return Results.Accepted($"/api/analytics/yield/{req.RunId}", req);
});

app.MapGet("/api/analytics/yield/{runId}", async (string runId, TelemetryDbContext db, CancellationToken ct) =>
{
    if (!await db.TestRuns.AnyAsync(r => r.RunId == runId, ct))
        return Results.NotFound();

    var total = await db.InspectionResults.CountAsync(r => r.RunId == runId, ct);
    var passed = total == 0
        ? 0
        : await db.InspectionResults.CountAsync(r => r.RunId == runId && r.Passed, ct);
    var failed = total - passed;
    var pct = total == 0 ? 0.0 : Math.Round(passed * 100.0 / total, 2);

    return Results.Ok(new YieldResponse(runId, total, passed, failed, pct));
});

app.Run();

public partial class Program;
