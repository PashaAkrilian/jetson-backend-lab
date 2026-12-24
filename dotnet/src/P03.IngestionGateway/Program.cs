using System.Collections.Concurrent;
using Microsoft.Extensions.Http.Resilience;
using P03.IngestionGateway.Models;
using Serilog;

var builder = WebApplication.CreateBuilder(args);

Log.Logger = new LoggerConfiguration()
    .WriteTo.Console()
    .CreateLogger();
builder.Host.UseSerilog();

var telemetryBaseUrl = builder.Configuration["TelemetryApi:BaseUrl"] ?? "http://127.0.0.1:5080";

builder.Services.AddSingleton<DeduplicationStore>();
builder.Services.AddHttpClient("TelemetryApi", client =>
{
    client.BaseAddress = new Uri(telemetryBaseUrl);
    client.Timeout = TimeSpan.FromSeconds(10);
})
.AddStandardResilienceHandler(options =>
{
    options.Retry.MaxRetryAttempts = 3;
    options.Retry.Delay = TimeSpan.FromMilliseconds(200);
    options.CircuitBreaker.SamplingDuration = TimeSpan.FromSeconds(30);
});

var app = builder.Build();

app.MapGet("/health", () => Results.Ok(new { status = "ok", service = "P03.IngestionGateway" }));

app.MapPost("/api/edge/heartbeat", (EdgeHeartbeatRequest req, ILogger<Program> logger) =>
{
    logger.LogInformation(
        "Heartbeat {DeviceId} | Temp={Temp}C | FreeRAM={Ram}MB | Queue={Queue}",
        req.DeviceId, req.CpuTempC, req.FreeRamMb, req.PendingQueueCount);

    return Results.Accepted();
});

app.MapPost("/api/edge/batch", async (
    EdgeBatchRequest batch,
    IHttpClientFactory httpFactory,
    DeduplicationStore dedup,
    CancellationToken ct) =>
{
    var client = httpFactory.CreateClient("TelemetryApi");
    var accepted = 0;
    var deduplicated = 0;
    var failed = 0;

    foreach (var evt in batch.Events)
    {
        if (!dedup.TryMarkSeen(evt.EventId))
        {
            deduplicated++;
            continue;
        }

        var payload = new
        {
            runId = evt.RunId,
            sampleCode = evt.SampleCode,
            passed = evt.Passed,
            confidence = evt.Confidence,
            defectCode = evt.DefectCode
        };

        var resp = await client.PostAsJsonAsync("/api/results", payload, ct);
        if (resp.IsSuccessStatusCode)
            accepted++;
        else
            failed++;
    }

    return Results.Ok(new
    {
        batch.DeviceId,
        total = batch.Events.Count,
        accepted,
        deduplicated,
        failed
    });
});

app.Run();

public sealed class DeduplicationStore
{
    private readonly ConcurrentDictionary<string, byte> _seen = new();

    public bool TryMarkSeen(string eventId) => _seen.TryAdd(eventId, 1);
}
