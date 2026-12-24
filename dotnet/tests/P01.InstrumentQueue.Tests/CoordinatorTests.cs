using P01.Core;
using P01.Modules;

namespace P01.Tests;

public class CoordinatorTests
{
	[Fact]
	public async Task EqueueAndRunAsync_ShouldCancelCleanly_AndReleaseLock()
	{
		var coordinator = new InstrumentCoordinator();
		var stage = new MockInstrumentModule("Stage-X");
		using var cts = new CancellationTokenSource();

		var runningTask = coordinator.EnqueueAndRunAsync(
			stage,
			new CommandRequest("RUN-T1", "Move", DurationMs: 1000),
			cts.Token);

		await Task.Delay(100);
		cts.Cancel();

		var cancelledResult = await runningTask;
		Assert.Equal(CommandOutcome.Cancelled, cancelledResult.Outcome);
		Assert.Equal(ModuleStatus.Idle, stage.Status);

		var nextResult = await coordinator.EnqueueAndRunAsync(
            		stage,
            		new CommandRequest("RUN-T2", "Home", DurationMs: 50),
            		CancellationToken.None);

        Assert.Equal(CommandOutcome.Succeeded, nextResult.Outcome);
	}

	[Fact]
	public async Task EqueueAndRunAsync_ShouldIsolateFault_OnTimeout()
	{
		var coordinator = new InstrumentCoordinator();
		var sensor = new MockInstrumentModule("Sensor-1");

		var result = await coordinator.EnqueueAndRunAsync(
			sensor,
			new CommandRequest("RUN-T3", "Read", DurationMs: 20, SimulateTimeout: true),
			CancellationToken.None);

		Assert.Equal(CommandOutcome.Faulted, result.Outcome);
		Assert.Equal(ModuleStatus.Faulted, sensor.Status);
	}
}
