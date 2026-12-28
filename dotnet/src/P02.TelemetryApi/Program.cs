using Microsoft.EntityFrameworkCore;
using P02.TelemetryApi.Data;
using P02.TelemetryApi.Models;
using Serilog;

var builder = WebApplication.CreateBuilder(args);

Log.Logger = new LoggerConfiguration()
    .WriteTo.Console()
    .CreateLogger();
builder.Host.UseSerilog();

var connectionString = Environment.GetEnvironmentVariable("ConnectionStrings__TelemetryDb")
    ?? builder.Configuration.GetConnectionString("TelemetryDb")
    ?? throw new InvalidOperationException("Connection string 'TelemetryDb' is not configured.");

builder.Services.AddDbContext<TelemetryDbContext>(options =>
    options.UseNpgsql(connectionString));

var app = builder.Build();

app.MapGet("/health", () => Results.Ok(new { status = "ok", service = "P02.TelemetryApi" }));

app.MapPost("/api/runs", async (CreateRunRequest req, TelemetryDbContext db, CancellationToken ct) =>
{
    if (string.IsNullOrWhiteSpace(req.RunId))
        return Results.BadRequest(new { message = "runId is required." });

    var runId = req.RunId.Trim();
    var existing = await db.TestRuns.AsNoTracking().FirstOrDefaultAsync(r => r.RunId == runId, ct);
    if (existing is not null)
        return Results.Ok(new RunResponse(existing.RunId, existing.DeviceId, existing.Status));

    var instrumentId = req.EffectiveInstrumentId;
    if (instrumentId is null)
        return Results.BadRequest(new { message = "instrumentId is required." });

    var entity = new TestRunEntity
    {
        RunId = runId,
        DeviceId = instrumentId,
        Status = "Active",
        CreatedAt = DateTimeOffset.UtcNow
    };
    db.TestRuns.Add(entity);

    try
    {
        await db.SaveChangesAsync(ct);
    }
    catch (DbUpdateException)
    {
        var raced = await db.TestRuns.AsNoTracking().FirstOrDefaultAsync(r => r.RunId == runId, ct);
        if (raced is not null)
            return Results.Ok(new RunResponse(raced.RunId, raced.DeviceId, raced.Status));
        throw;
    }

    return Results.Created($"/api/runs/{entity.RunId}", new RunResponse(entity.RunId, entity.DeviceId, entity.Status));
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
