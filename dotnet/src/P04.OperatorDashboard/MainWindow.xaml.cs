using System.Net.Http;
using System.Net.Http.Json;
using System.Text.Json;
using System.Windows;

namespace P04.OperatorDashboard;

public partial class MainWindow : Window
{
    private static readonly HttpClient Http = new()
    {
        Timeout = TimeSpan.FromSeconds(4)
    };

    private const string P02BaseUrl = "http://127.0.0.1:5080";
    private const string P03BaseUrl = "http://127.0.0.1:5081";

    public MainWindow()
    {
        InitializeComponent();
        Loaded += async (_, _) => await RefreshAllAsync();
    }

    private string SelectedRunId =>
        string.IsNullOrWhiteSpace(RunIdCombo.Text) ? "RUN-PG-01" : RunIdCombo.Text.Trim();

    private async void RefreshButton_Click(object sender, RoutedEventArgs e) =>
        await RefreshAllAsync();

    private async void StartRunButton_Click(object sender, RoutedEventArgs e)
    {
        var runId = SelectedRunId;
        try
        {
            var payload = new { runId, instrumentId = "jetson-nano-b01" };
            var resp = await Http.PostAsJsonAsync($"{P02BaseUrl}/api/runs", payload);
            AppendLog($"POST /api/runs ({runId}) -> {(int)resp.StatusCode} {resp.ReasonPhrase}");
            await RefreshAllAsync();
        }
        catch (Exception ex)
        {
            AppendLog($"ERROR StartRun: {ex.Message}");
        }
    }

    private async Task RefreshAllAsync()
    {
        await CheckHealthAsync();
        await LoadYieldAsync(SelectedRunId);
    }

    private async Task CheckHealthAsync()
    {
        P02StatusText.Text = await ProbeAsync($"{P02BaseUrl}/health")
            ? "P02 (5080): UP"
            : "P02 (5080): DOWN";

        P03StatusText.Text = await ProbeAsync($"{P03BaseUrl}/health")
            ? "P03 (5081): UP"
            : "P03 (5081): DOWN";
    }

    private static async Task<bool> ProbeAsync(string url)
    {
        try
        {
            using var resp = await Http.GetAsync(url);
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
            using var resp = await Http.GetAsync($"{P02BaseUrl}/api/analytics/yield/{runId}");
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

            TotalText.Text = total.ToString();
            PassedText.Text = passed.ToString();
            FailedText.Text = failed.ToString();
            YieldText.Text = $"{yield:F2}%";

            AppendLog($"Yield {runId}: total={total} pass={passed} fail={failed} yield={yield:F2}%");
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
