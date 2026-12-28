using System.Collections.Concurrent;
using P03.IngestionGateway.Models;
using P03.IngestionGateway.Services;
using Serilog;

var builder = WebApplication.CreateBuilder(args);

Log.Logger = new LoggerConfiguration()
    .WriteTo.Console()
    .CreateLogger();
builder.Host.UseSerilog();

var telemetryBaseUrl = builder.Configuration["TelemetryApi:BaseUrl"] ?? "http://127.0.0.1:5080";
var dbConn = Environment.GetEnvironmentVariable("ConnectionStrings__TelemetryDb")
    ?? builder.Configuration.GetConnectionString("TelemetryDb")
    ?? throw new InvalidOperationException("ConnectionStrings:TelemetryDb is missing.");

var latestHeartbeats = new ConcurrentDictionary<string, EdgeHeartbeatRequest>(StringComparer.OrdinalIgnoreCase);

builder.Services.AddSingleton<IDeduplicationStore>(_ => new PostgresDeduplicationStore(dbConn));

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
    latestHeartbeats[req.DeviceId] = req;
    logger.LogInformation(
        "Heartbeat {DeviceId} | Temp={Temp}C | FreeRAM={Ram}MB | Queue={Queue} | Status={Status}",
        req.DeviceId, req.CpuTempC, req.FreeRamMb, req.PendingQueueCount, req.ThrottleStatus ?? "UNKNOWN");

    return Results.Accepted();
});

app.MapGet("/api/edge/heartbeats", () => Results.Ok(latestHeartbeats.Values.OrderBy(h => h.DeviceId)));

app.MapPost("/api/edge/batch", async (
    EdgeBatchRequest batch,
    IHttpClientFactory httpFactory,
    IDeduplicationStore dedup,
    ILogger<Program> logger,
    CancellationToken ct) =>
{
    var client = httpFactory.CreateClient("TelemetryApi");
    var accepted = 0;
    var deduplicated = 0;
    var failed = 0;

    foreach (var evt in batch.Events)
    {
        if (await dedup.IsAlreadySeenAsync(evt.EventId, ct))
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

        try
        {
            var resp = await client.PostAsJsonAsync("/api/results", payload, ct);
            if (resp.IsSuccessStatusCode)
            {
                await dedup.MarkCommittedAsync(evt.EventId, batch.DeviceId, evt.RunId, ct);
                accepted++;
            }
            else
            {
                failed++;
            }
        }
        catch (HttpRequestException ex)
        {
            logger.LogWarning(ex, "Failed forwarding {EventId} to TelemetryApi", evt.EventId);
            failed++;
        }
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
