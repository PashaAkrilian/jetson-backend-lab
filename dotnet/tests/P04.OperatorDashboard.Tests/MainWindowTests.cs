using System.Net;
using System.Net.Http;
using System.Text;
using System.Text.Json;
using System.Windows.Threading;
using P04.OperatorDashboard;

namespace P04.OperatorDashboard.Tests;

public sealed class MainWindowTests
{
    private sealed class StubHttpMessageHandler(Func<HttpRequestMessage, CancellationToken, Task<HttpResponseMessage>> handler)
        : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken) =>
            handler(request, cancellationToken);
    }

    private static Task RunOnStaAsync(Func<Task> testAction)
    {
        var tcs = new TaskCompletionSource(TaskCreationOptions.RunContinuationsAsynchronously);
        var thread = new Thread(() =>
        {
            SynchronizationContext.SetSynchronizationContext(
                new DispatcherSynchronizationContext(Dispatcher.CurrentDispatcher));
            var frame = new DispatcherFrame();

            async Task ExecuteAsync()
            {
                try
                {
                    await testAction();
                    tcs.TrySetResult();
                }
                catch (Exception ex)
                {
                    tcs.TrySetException(ex);
                }
                finally
                {
                    frame.Continue = false;
                }
            }

            _ = ExecuteAsync();
            Dispatcher.PushFrame(frame);
            Dispatcher.CurrentDispatcher.InvokeShutdown();
        });
        thread.SetApartmentState(ApartmentState.STA);
        thread.IsBackground = true;
        thread.Start();
        return tcs.Task;
    }

    [Fact]
    public Task RefreshAllAsync_UpdatesHealthBadgesAndYieldCards() => RunOnStaAsync(async () =>
    {
        using var http = new HttpClient(new StubHttpMessageHandler((req, _) =>
        {
            var url = req.RequestUri!.ToString();
            if (url.EndsWith("/health", StringComparison.Ordinal))
            {
                return Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK)
                {
                    Content = new StringContent("""{"status":"ok"}""", Encoding.UTF8, "application/json")
                });
            }

            if (url.EndsWith("/api/analytics/yield/RUN-PG-01", StringComparison.Ordinal))
            {
                return Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK)
                {
                    Content = new StringContent(
                        """{"runId":"RUN-PG-01","total":16,"passed":11,"failed":5,"yieldPercent":68.75}""",
                        Encoding.UTF8,
                        "application/json")
                });
            }

            return Task.FromResult(new HttpResponseMessage(HttpStatusCode.NotFound));
        }));

        var window = new MainWindow(http);
        await window.RefreshAllAsync();

        Assert.Equal("P02 (5080): UP", window.P02StatusText.Text);
        Assert.Equal("P03 (5081): UP", window.P03StatusText.Text);
        Assert.Equal("16", window.TotalText.Text);
        Assert.Equal("11", window.PassedText.Text);
        Assert.Equal("5", window.FailedText.Text);
        Assert.Equal("68.75%", window.YieldText.Text);
        Assert.Contains("Yield RUN-PG-01: total=16 pass=11 fail=5 yield=68.75%", window.LogBox.Text);
    });

    [Fact]
    public Task StartRunAsync_PostsRunIdAndInstrumentIdContractAndRefreshes() => RunOnStaAsync(async () =>
    {
        string? capturedPostBody = null;

        using var http = new HttpClient(new StubHttpMessageHandler(async (req, ct) =>
        {
            var url = req.RequestUri!.ToString();
            if (req.Method == HttpMethod.Post && url.EndsWith("/api/runs", StringComparison.Ordinal))
            {
                capturedPostBody = await req.Content!.ReadAsStringAsync(ct);
                return new HttpResponseMessage(HttpStatusCode.OK)
                {
                    Content = new StringContent(
                        """{"runId":"RUN-PG-02","instrumentId":"jetson-nano-b01","status":"Active"}""",
                        Encoding.UTF8,
                        "application/json")
                };
            }

            if (url.EndsWith("/health", StringComparison.Ordinal))
                return new HttpResponseMessage(HttpStatusCode.OK);

            if (url.EndsWith("/api/analytics/yield/RUN-PG-02", StringComparison.Ordinal))
            {
                return new HttpResponseMessage(HttpStatusCode.OK)
                {
                    Content = new StringContent(
                        """{"runId":"RUN-PG-02","total":0,"passed":0,"failed":0,"yieldPercent":0.0}""",
                        Encoding.UTF8,
                        "application/json")
                };
            }

            return new HttpResponseMessage(HttpStatusCode.NotFound);
        }));

        var window = new MainWindow(http);
        window.RunIdCombo.Text = "RUN-PG-02";

        await window.StartRunAsync();

        Assert.NotNull(capturedPostBody);
        using var doc = JsonDocument.Parse(capturedPostBody);
        Assert.Equal("RUN-PG-02", doc.RootElement.GetProperty("runId").GetString());
        Assert.Equal("jetson-nano-b01", doc.RootElement.GetProperty("instrumentId").GetString());
        Assert.Contains("POST /api/runs (RUN-PG-02) -> 200", window.LogBox.Text);
        Assert.Equal("0.00%", window.YieldText.Text);
    });

    [Fact]
    public Task RefreshAllAsync_WhenServicesOffline_ShowsDownStatusWithoutThrowing() => RunOnStaAsync(async () =>
    {
        using var http = new HttpClient(new StubHttpMessageHandler((_, _) =>
            throw new HttpRequestException("Connection refused")));

        var window = new MainWindow(http);
        await window.RefreshAllAsync();

        Assert.Equal("P02 (5080): DOWN", window.P02StatusText.Text);
        Assert.Equal("P03 (5081): DOWN", window.P03StatusText.Text);
        Assert.Contains("ERROR LoadYield:", window.LogBox.Text);
    });
}
