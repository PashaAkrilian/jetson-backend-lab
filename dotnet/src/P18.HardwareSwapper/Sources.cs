using System.Net.Http.Json;
using System.Text.Json;

namespace P18.HardwareSwapper;

public sealed class SimulatedInspectionSource(string deviceId = "sim-local-01") : IInspectionSource
{
    private int _sequence;

    public string SourceName => $"Simulator:{deviceId}";
    public InspectionSourceMode Mode => InspectionSourceMode.Simulator;

    public Task<InspectionReading> InspectAsync(string runId, string sampleCode, CancellationToken ct = default)
    {
        ct.ThrowIfCancellationRequested();
        var seq = Interlocked.Increment(ref _sequence);
        var passed = seq % 4 != 0;
        var reading = new InspectionReading(
            EventId: $"EVT-SIM-{seq:D4}",
            RunId: runId,
            SampleCode: sampleCode,
            Passed: passed,
            Confidence: passed ? 0.96 : 0.81,
            DefectCode: passed ? null : "LOW_FILL",
            SourceName: SourceName,
            CapturedAtUtc: DateTimeOffset.UtcNow);

        return Task.FromResult(reading);
    }
}

public sealed class JetsonHttpInspectionSource : IInspectionSource
{
    private static readonly JsonSerializerOptions JsonOptions = new(JsonSerializerDefaults.Web);
    private readonly HttpClient _httpClient;
    private readonly string _deviceId;

    public JetsonHttpInspectionSource(HttpClient httpClient, string deviceId = "jetson-nano-b01")
    {
        _httpClient = httpClient ?? throw new ArgumentNullException(nameof(httpClient));
        if (_httpClient.BaseAddress is null)
            throw new ArgumentException("HttpClient.BaseAddress must be configured for JetsonHttpInspectionSource.", nameof(httpClient));
        _deviceId = deviceId;
    }

    public string SourceName => $"JetsonHttp:{_deviceId}";
    public InspectionSourceMode Mode => InspectionSourceMode.JetsonHttp;

    public async Task<InspectionReading> InspectAsync(string runId, string sampleCode, CancellationToken ct = default)
    {
        var query = $"/api/inspect?runId={Uri.EscapeDataString(runId)}&sampleCode={Uri.EscapeDataString(sampleCode)}&deviceId={Uri.EscapeDataString(_deviceId)}";
        using var response = await _httpClient.GetAsync(query, ct);
        response.EnsureSuccessStatusCode();

        var dto = await response.Content.ReadFromJsonAsync<JetsonInspectPayload>(JsonOptions, ct)
            ?? throw new InvalidOperationException("Jetson inspection endpoint returned an empty payload.");

        return new InspectionReading(
            EventId: string.IsNullOrWhiteSpace(dto.EventId) ? $"EVT-JET-{Guid.NewGuid():N}"[..16] : dto.EventId,
            RunId: string.IsNullOrWhiteSpace(dto.RunId) ? runId : dto.RunId,
            SampleCode: string.IsNullOrWhiteSpace(dto.SampleCode) ? sampleCode : dto.SampleCode,
            Passed: dto.Passed,
            Confidence: dto.Confidence,
            DefectCode: dto.DefectCode,
            SourceName: SourceName,
            CapturedAtUtc: dto.CapturedAtUtc ?? DateTimeOffset.UtcNow);
    }

    private sealed record JetsonInspectPayload(
        string? EventId,
        string? RunId,
        string? SampleCode,
        bool Passed,
        double Confidence,
        string? DefectCode,
        DateTimeOffset? CapturedAtUtc);
}

public static class InspectionSourceFactory
{
    public static IInspectionSource Create(HardwareSwapperOptions options, HttpClient? httpClient = null)
    {
        ArgumentNullException.ThrowIfNull(options);

        return options.Mode switch
        {
            InspectionSourceMode.Simulator => new SimulatedInspectionSource(options.DeviceId),
            InspectionSourceMode.JetsonHttp => CreateHttpSource(options, httpClient),
            _ => throw new ArgumentOutOfRangeException(nameof(options), options.Mode, "Unsupported inspection source mode.")
        };
    }

    public static IInspectionSource FromEnvironment(
        Func<string, string?>? envReader = null,
        HttpClient? httpClient = null)
    {
        envReader ??= Environment.GetEnvironmentVariable;
        var modeRaw = (envReader("INSPECTION_SOURCE_MODE") ?? "simulator").Trim().ToLowerInvariant();
        var deviceId = envReader("DEVICE_ID")?.Trim();
        if (string.IsNullOrWhiteSpace(deviceId))
            deviceId = "jetson-nano-b01";

        var mode = modeRaw switch
        {
            "simulator" or "sim" => InspectionSourceMode.Simulator,
            "jetson-http" or "jetsonhttp" or "http" => InspectionSourceMode.JetsonHttp,
            _ => throw new ArgumentException($"Invalid INSPECTION_SOURCE_MODE '{modeRaw}'. Use 'simulator' or 'jetson-http'.")
        };

        Uri? baseUri = null;
        if (mode == InspectionSourceMode.JetsonHttp)
        {
            var rawUrl = envReader("JETSON_SOURCE_URL")?.Trim();
            if (string.IsNullOrWhiteSpace(rawUrl) || !Uri.TryCreate(rawUrl, UriKind.Absolute, out baseUri))
                throw new ArgumentException("JETSON_SOURCE_URL must be a valid absolute URI when mode is 'jetson-http'.");
        }

        return Create(new HardwareSwapperOptions(mode, deviceId, baseUri), httpClient);
    }

    private static JetsonHttpInspectionSource CreateHttpSource(HardwareSwapperOptions options, HttpClient? httpClient)
    {
        if (httpClient is not null)
        {
            if (httpClient.BaseAddress is null && options.JetsonBaseUri is not null)
                httpClient.BaseAddress = options.JetsonBaseUri;
            return new JetsonHttpInspectionSource(httpClient, options.DeviceId);
        }

        if (options.JetsonBaseUri is null)
            throw new ArgumentException("JetsonBaseUri is required when Mode is JetsonHttp.", nameof(options));

        var client = new HttpClient
        {
            BaseAddress = options.JetsonBaseUri,
            Timeout = options.Timeout ?? TimeSpan.FromSeconds(5)
        };
        return new JetsonHttpInspectionSource(client, options.DeviceId);
    }
}
