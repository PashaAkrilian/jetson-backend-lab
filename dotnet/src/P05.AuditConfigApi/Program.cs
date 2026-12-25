using Microsoft.EntityFrameworkCore;
using P05.AuditConfigApi.Data;
using P05.AuditConfigApi.Models;
using P05.AuditConfigApi.Services;
using Serilog;

var builder = WebApplication.CreateBuilder(args);

Log.Logger = new LoggerConfiguration()
    .WriteTo.Console()
    .CreateLogger();
builder.Host.UseSerilog();

var connStr = builder.Configuration.GetConnectionString("TelemetryDb")
    ?? Environment.GetEnvironmentVariable("ConnectionStrings__TelemetryDb")
    ?? "Host=127.0.0.1;Port=5432;Database=jetson_lab;Username=postgres;Password=postgres";

builder.Services.AddDbContext<AuditDbContext>(opt => opt.UseNpgsql(connStr));
builder.Services.AddScoped<ConfigAuditService>();

var app = builder.Build();

app.MapGet("/health", () => Results.Ok(new { status = "ok", service = "P05.AuditConfigApi" }));

app.MapGet("/api/configs/{configKey}", async (string configKey, AuditDbContext db, CancellationToken ct) =>
{
    var row = await db.RunConfigs.AsNoTracking().FirstOrDefaultAsync(x => x.ConfigKey == configKey, ct);
    return row is null ? Results.NotFound() : Results.Ok(row);
});

app.MapPut("/api/configs/{configKey}", async (
    string configKey,
    UpsertConfigRequest req,
    HttpContext ctx,
    ConfigAuditService service,
    CancellationToken ct) =>
{
    var corrId = ctx.Request.Headers["X-Correlation-Id"].FirstOrDefault();
    if (string.IsNullOrWhiteSpace(corrId))
        corrId = $"corr-{Guid.NewGuid():N}";

    ctx.Response.Headers["X-Correlation-Id"] = corrId;

    var (ok, error, snapshot) = await service.UpsertAsync(configKey, req, corrId, ct);
    return ok ? Results.Ok(snapshot) : Results.BadRequest(new { error, correlationId = corrId });
});

app.MapGet("/api/audit", async (
    string? runId,
    string? correlationId,
    ConfigAuditService service,
    CancellationToken ct) =>
{
    var logs = await service.GetAuditLogsAsync(runId, correlationId, ct);
    return Results.Ok(logs);
});

app.Run();
