using P18.HardwareSwapper;

var modeArg = args.Length > 0 ? args[0].Trim().ToLowerInvariant() : "simulator";
var runId = args.Length > 1 ? args[1] : "RUN-PG-01";
var count = args.Length > 2 && int.TryParse(args[2], out var parsed) ? Math.Max(1, parsed) : 4;

var options = modeArg is "jetson-http" or "http"
    ? new HardwareSwapperOptions(
        InspectionSourceMode.JetsonHttp,
        JetsonBaseUri: new Uri(Environment.GetEnvironmentVariable("JETSON_SOURCE_URL") ?? "http://127.0.0.1:5081"))
    : new HardwareSwapperOptions(InspectionSourceMode.Simulator);

var source = InspectionSourceFactory.Create(options);
Console.WriteLine($"[P18] Active source={source.SourceName} mode={source.Mode}");

for (var i = 1; i <= count; i++)
{
    var reading = await source.InspectAsync(runId, $"VIAL-P18-{i:D2}");
    Console.WriteLine(
        $"{reading.EventId} | {reading.RunId} | {reading.SampleCode} | " +
        $"passed={reading.Passed} | conf={reading.Confidence:F2} | defect={reading.DefectCode ?? "NONE"}");
}
