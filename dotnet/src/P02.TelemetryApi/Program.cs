using System.Collections.Concurrent;
using P02.TelemetryApi.Models;
using Serilog;

var builder = WebApplication.CreateBuilder(args);

Log.Logger = new LoggerConfiguration()
	.WriteTo.Console()
	.CreateLogger();
builder.Host.UseSerilog();

builder.Services.AddSingleton<TelemetryStore>();

var app = builder.Build();

app.MapPost("/api/runs", (CreateRunRequest req, TelemetryStore store) =>
{
	var created = store.CreateRun(req);
	return created
	? Results.Created($"/api/runs/{req.RunId}", req)
	: Results.Conflict(new { message = $"Run '{req.RunId}' already exists."});
});

app.MapPost("/api/results", (InspectionResultRequest req, TelemetryStore store) => 
{
	if (!store.RunExists(req.RunId))
		return Results.NotFound(new { massage = $"Run '{req.RunId}' not found." });
	
	store.AddResult(req);
	return Results.Accepted($"/api/analytics/yield/{req.RunId})", req);
});

app.MapGet("/api/analytics/yield/{runId}", (string runId, TelemetryStore store) => 
{
	var yield = store.GetYield(runId);
	return yield is null ? Results.NotFound() : Results.Ok(yield);
});

app.Run();

public sealed class TelemetryStore 
{
	private readonly ConcurrentDictionary<string, CreateRunRequest> _runs = new();
    private readonly ConcurrentDictionary<string, List<InspectionResultRequest>> _results = new();
    	private readonly object _gate = new();

	public bool CreateRun(CreateRunRequest req)
	{
		if (!_runs.TryAdd(req.RunId, req)) return false;
		_results[req.RunId] = [];
		return true;
	}

	public bool RunExists(string runId) => _runs.ContainsKey(runId);

	public void AddResult(InspectionResultRequest req)
	{
		lock (_gate)
		{
			if (_results.TryGetValue(req.RunId, out var list))
				list.Add(req);
		}
	}

	public YieldResponse? GetYield(string runId)
	{
        if (!_results.TryGetValue(runId, out var list)) return null;
		lock (_gate)
		{
			var total = list.Count;
			var passed = list.Count(x => x.Passed);
			var failed = total - passed;
			var pct = total == 0 ? 0.0 : Math.Round(passed * 100.0 / total, 2);
			return new YieldResponse(runId, total, passed, failed, pct);
		}
	}
}
