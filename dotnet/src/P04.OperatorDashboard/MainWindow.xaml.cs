using System.Globalization;
using System.Net.Http;
using System.Net.Http.Json;
using System.Text.Json;
using System.Windows;

namespace P04.OperatorDashboard;

public partial class MainWindow : Window
{
    private static readonly HttpClient DefaultHttp = new()
    {
        Timeout = TimeSpan.FromSeconds(4)
    };

    private readonly HttpClient _http;
    private readonly string _p02BaseUrl;
    private readonly string _p03BaseUrl;

    public MainWindow()
        : this(
            DefaultHttp,
            Environment.GetEnvironmentVariable("TELEMETRY_API_URL") ?? "http://127.0.0.1:5080",
            Environment.GetEnvironmentVariable("INGESTION_GATEWAY_URL") ?? "http://127.0.0.1:5081")
    {
    }

    internal MainWindow(
        HttpClient http,
        string p02BaseUrl = "http://127.0.0.1:5080",
        string p03BaseUrl = "http://127.0.0.1:5081")
    {
        _http = http;
        _p02BaseUrl = p02BaseUrl.TrimEnd('/');
        _p03BaseUrl = p03BaseUrl.TrimEnd('/');
        InitializeComponent();
        Loaded += async (_, _) => await RefreshAllAsync();
    }

    private string SelectedRunId =>
        string.IsNullOrWhiteSpace(RunIdCombo.Text) ? "RUN-PG-01" : RunIdCombo.Text.Trim();

    private async void RefreshButton_Click(object sender, RoutedEventArgs e) =>
        await RefreshAllAsync();

    private async void StartRunButton_Click(object sender, RoutedEventArgs e) =>
        await StartRunAsync();

    internal async Task StartRunAsync()
    {
        var runId = SelectedRunId;
        try
        {
            var payload = new { runId, instrumentId = "jetson-nano-b01" };
            var resp = await _http.PostAsJsonAsync($"{_p02BaseUrl}/api/runs", payload);
            AppendLog($"POST /api/runs ({runId}) -> {(int)resp.StatusCode} {resp.ReasonPhrase}");
            await RefreshAllAsync();
        }
        catch (Exception ex)
        {
            AppendLog($"ERROR StartRun: {ex.Message}");
        }
    }

    internal async Task RefreshAllAsync()
    {
        await CheckHealthAsync();
        await LoadYieldAsync(SelectedRunId);
    }

    private async Task CheckHealthAsync()
    {
        P02StatusText.Text = await ProbeAsync($"{_p02BaseUrl}/health")
            ? "P02 (5080): UP"
            : "P02 (5080): DOWN";

        P03StatusText.Text = await ProbeAsync($"{_p03BaseUrl}/health")
            ? "P03 (5081): UP"
            : "P03 (5081): DOWN";
    }

    private async Task<bool> ProbeAsync(string url)
    {
        try
        {
            using var resp = await _http.GetAsync(url);
            return resp.IsSuccessStatusCode;
        }
        catch
        {
            return false;
        }
    }

    private async Task LoadYieldAsync(string runId)
    {
        try
        {
            using var resp = await _http.GetAsync($"{_p02BaseUrl}/api/analytics/yield/{runId}");
            if (!resp.IsSuccessStatusCode)
            {
                AppendLog($"GET yield ({runId}) -> {(int)resp.StatusCode}");
                return;
            }

            var json = await resp.Content.ReadAsStringAsync();
            using var doc = JsonDocument.Parse(json);
            var root = doc.RootElement;

            var total = root.TryGetProperty("total", out var t) ? t.GetInt32() : 0;
            var passed = root.TryGetProperty("passed", out var p) ? p.GetInt32() : 0;
            var failed = root.TryGetProperty("failed", out var f) ? f.GetInt32() : 0;
            var yield = root.TryGetProperty("yieldPercent", out var y) ? y.GetDouble() : 0.0;
            var yieldFormatted = yield.ToString("F2", CultureInfo.InvariantCulture);

            TotalText.Text = total.ToString(CultureInfo.InvariantCulture);
            PassedText.Text = passed.ToString(CultureInfo.InvariantCulture);
            FailedText.Text = failed.ToString(CultureInfo.InvariantCulture);
            YieldText.Text = $"{yieldFormatted}%";

            AppendLog($"Yield {runId}: total={total} pass={passed} fail={failed} yield={yieldFormatted}%");
        }
        catch (Exception ex)
        {
            AppendLog($"ERROR LoadYield: {ex.Message}");
        }
    }

    private void AppendLog(string message)
    {
        var line = $"[{DateTime.Now:HH:mm:ss}] {message}";
        LogBox.AppendText(line + Environment.NewLine);
        LogBox.ScrollToEnd();
    }
}
