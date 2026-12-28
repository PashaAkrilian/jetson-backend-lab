using P01.Core;
using P19.WatchdogSim;

namespace P19.WatchdogSim.Tests;

public sealed class WatchdogSimTests
{
    [Fact]
    public async Task HeartbeatTimeout_TriggersCancellationToken_AndTransitionsToFaulted()
    {
        using var watchdog = new HeartbeatWatchdog(TimeSpan.FromMilliseconds(120));
        var workloadObservedCancellation = false;

        var report = await watchdog.ExecuteWithWatchdogAsync(
            async ct =>
            {
                try
                {
                    await Task.Delay(TimeSpan.FromSeconds(5), ct);
                }
                catch (OperationCanceledException)
                {
                    workloadObservedCancellation = true;
                    throw;
                }
            },
            checkInterval: TimeSpan.FromMilliseconds(20));

        Assert.True(workloadObservedCancellation);
        Assert.True(watchdog.WatchdogToken.IsCancellationRequested);
        Assert.True(report.WasCancelledByWatchdog);
        Assert.Equal(ModuleStatus.Faulted, report.FinalStatus);
        Assert.Equal(ModuleStatus.Faulted, watchdog.Status);
        Assert.NotNull(watchdog.FaultReason);
    }

    [Fact]
    public async Task RegularHeartbeats_AllowWorkloadToCompleteCleanly()
    {
        using var watchdog = new HeartbeatWatchdog(TimeSpan.FromMilliseconds(250));
        var completed = false;

        var report = await watchdog.ExecuteWithWatchdogAsync(
            async ct =>
            {
                for (var i = 0; i < 4; i++)
                {
                    await Task.Delay(40, ct);
                    watchdog.Pulse();
                }
                completed = true;
            },
            checkInterval: TimeSpan.FromMilliseconds(20));

        Assert.True(completed);
        Assert.False(report.WasCancelledByWatchdog);
        Assert.False(watchdog.WatchdogToken.IsCancellationRequested);
        Assert.Equal(ModuleStatus.Idle, report.FinalStatus);
        Assert.Equal(ModuleStatus.Idle, watchdog.Status);
        Assert.Equal(4, watchdog.HeartbeatCount);
    }

    [Fact]
    public async Task FaultedWatchdog_RejectsExecutionUntilReset()
    {
        using var watchdog = new HeartbeatWatchdog(TimeSpan.FromMilliseconds(80));
        await watchdog.ExecuteWithWatchdogAsync(
            ct => Task.Delay(TimeSpan.FromSeconds(5), ct),
            checkInterval: TimeSpan.FromMilliseconds(15));

        Assert.Equal(ModuleStatus.Faulted, watchdog.Status);

        await Assert.ThrowsAsync<InvalidOperationException>(() =>
            watchdog.ExecuteWithWatchdogAsync(_ => Task.CompletedTask, TimeSpan.FromMilliseconds(15)));

        watchdog.Reset();
        Assert.Equal(ModuleStatus.Idle, watchdog.Status);
        Assert.False(watchdog.WatchdogToken.IsCancellationRequested);

        var recovered = await watchdog.ExecuteWithWatchdogAsync(
            async ct =>
            {
                await Task.Delay(20, ct);
                watchdog.Pulse();
            },
            checkInterval: TimeSpan.FromMilliseconds(15));

        Assert.False(recovered.WasCancelledByWatchdog);
        Assert.Equal(ModuleStatus.Idle, recovered.FinalStatus);
    }
}
