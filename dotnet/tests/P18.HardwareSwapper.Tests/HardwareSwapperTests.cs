using System.Net;
using System.Text;
using P18.HardwareSwapper;

namespace P18.HardwareSwapper.Tests;

public sealed class HardwareSwapperTests
{
    private sealed class StubHttpHandler(Func<HttpRequestMessage, CancellationToken, Task<HttpResponseMessage>> handler)
        : HttpMessageHandler
    {
        protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken cancellationToken) =>
            handler(request, cancellationToken);
    }

    [Fact]
    public async Task Factory_CreatesSimulatorSource_AndProducesDeterministicReadings()
    {
        var source = InspectionSourceFactory.Create(new HardwareSwapperOptions(InspectionSourceMode.Simulator, "sim-01"));

        Assert.Equal(InspectionSourceMode.Simulator, source.Mode);
        var r1 = await source.InspectAsync("RUN-18", "VIAL-01");
        var r2 = await source.InspectAsync("RUN-18", "VIAL-02");
        var r3 = await source.InspectAsync("RUN-18", "VIAL-03");
        var r4 = await source.InspectAsync("RUN-18", "VIAL-04");

        Assert.True(r1.Passed);
        Assert.True(r2.Passed);
        Assert.True(r3.Passed);
        Assert.False(r4.Passed);
        Assert.Equal("LOW_FILL", r4.DefectCode);
    }

    [Fact]
    public async Task Factory_CreatesJetsonHttpSource_AndParsesJsonPayload()
    {
        Uri? capturedUri = null;
        using var http = new HttpClient(new StubHttpHandler((req, _) =>
        {
            capturedUri = req.RequestUri;
            return Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK)
            {
                Content = new StringContent(
                    """{"eventId":"EVT-J-01","runId":"RUN-18","sampleCode":"VIAL-09","passed":false,"confidence":0.89,"defectCode":"OVER_EXPOSED"}""",
                    Encoding.UTF8,
                    "application/json")
            });
        }))
        {
            BaseAddress = new Uri("http://192.168.1.50:5081")
        };

        var source = InspectionSourceFactory.Create(
            new HardwareSwapperOptions(InspectionSourceMode.JetsonHttp, "jetson-nano-b01", http.BaseAddress),
            http);

        var reading = await source.InspectAsync("RUN-18", "VIAL-09");

        Assert.Equal(InspectionSourceMode.JetsonHttp, source.Mode);
        Assert.NotNull(capturedUri);
        Assert.Contains("sampleCode=VIAL-09", capturedUri!.Query);
        Assert.Equal("EVT-J-01", reading.EventId);
        Assert.False(reading.Passed);
        Assert.Equal("OVER_EXPOSED", reading.DefectCode);
    }

    [Fact]
    public void FromEnvironment_SwitchesModes_AndValidatesMissingJetsonUrl()
    {
        var sim = InspectionSourceFactory.FromEnvironment(key => key switch
        {
            "INSPECTION_SOURCE_MODE" => "simulator",
            _ => null
        });
        Assert.Equal(InspectionSourceMode.Simulator, sim.Mode);

        Assert.Throws<ArgumentException>(() =>
            InspectionSourceFactory.FromEnvironment(key => key switch
            {
                "INSPECTION_SOURCE_MODE" => "jetson-http",
                _ => null
            }));

        using var http = new HttpClient(new StubHttpHandler((_, _) =>
            Task.FromResult(new HttpResponseMessage(HttpStatusCode.OK))));
        var jetson = InspectionSourceFactory.FromEnvironment(
            key => key switch
            {
                "INSPECTION_SOURCE_MODE" => "jetson-http",
                "JETSON_SOURCE_URL" => "http://127.0.0.1:5081",
                _ => null
            },
            http);
        Assert.Equal(InspectionSourceMode.JetsonHttp, jetson.Mode);
    }

    [Fact]
    public async Task JetsonHttpSource_PropagatesHttpFailureAndCancellation()
    {
        using var failingHttp = new HttpClient(new StubHttpHandler((_, _) =>
            Task.FromResult(new HttpResponseMessage(HttpStatusCode.ServiceUnavailable))))
        {
            BaseAddress = new Uri("http://127.0.0.1:5081")
        };

        var source = new JetsonHttpInspectionSource(failingHttp);
        await Assert.ThrowsAsync<HttpRequestException>(() => source.InspectAsync("RUN-18", "VIAL-01"));

        using var cts = new CancellationTokenSource();
        cts.Cancel();
        await Assert.ThrowsAnyAsync<OperationCanceledException>(() =>
            new SimulatedInspectionSource().InspectAsync("RUN-18", "VIAL-01", cts.Token));
    }
}
