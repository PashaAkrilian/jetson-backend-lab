using P19.WatchdogSim;

using var watchdog = new HeartbeatWatchdog(TimeSpan.FromMilliseconds(150));
Console.WriteLine($"[P19] Initial Status={watchdog.Status}");

var report = await watchdog.ExecuteWithWatchdogAsync(
    async ct =>
    {
        for (var i = 1; i <= 2; i++)
        {
            await Task.Delay(50, ct);
            watchdog.Pulse();
            Console.WriteLine($"[P19] Pulse #{i} received | Status={watchdog.Status}");
        }

        Console.WriteLine("[P19] Simulating Jetson heartbeat loss...");
        await Task.Delay(TimeSpan.FromSeconds(5), ct);
    },
    checkInterval: TimeSpan.FromMilliseconds(25));

Console.WriteLine(
    $"[P19] FinalStatus={report.FinalStatus} | CancelledByWatchdog={report.WasCancelledByWatchdog} | " +
    $"Detail={report.Detail}");
