using P01.Core;
using P01.Modules;

var coordinator = new InstrumentCoordinator();
var camera = new MockInstrumentModule("Camera-CSI0");
using var cts = new CancellationTokenSource();

_ = Task.Run(async () => 
{
	await Task.Delay(450);
	Console.WriteLine("\n[E-STOP] Triggerd!");
	cts.Cancel();
});

var tasks = Enumerable.Range(1, 4).Select(i =>
    coordinator.EnqueueAndRunAsync(
        camera,
        new CommandRequest("RUN-001", $"Capture-{i}", DurationMs: 300),
        cts.Token));

var results = await Task.WhenAll(tasks);
foreach (var r in results)
{
	Console.WriteLine($"{r.RunId} | {r.ModuleName} | {r.CommandName} | {r.Outcome} | {r.Detail}");
}
