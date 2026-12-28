using System.Diagnostics;
using P01.Core;

namespace P19.WatchdogSim;

public sealed record WatchdogReport(
    ModuleStatus FinalStatus,
    bool WasCancelledByWatchdog,
    TimeSpan ElapsedSinceLastHeartbeat,
    string Detail);

public sealed class HeartbeatWatchdog : IDisposable
{
    private readonly TimeSpan _heartbeatTimeout;
    private readonly object _gate = new();
    private CancellationTokenSource _cts = new();
    private long _lastPulseTimestamp;
    private int _heartbeatCount;

    public HeartbeatWatchdog(TimeSpan heartbeatTimeout)
    {
        if (heartbeatTimeout <= TimeSpan.Zero)
            throw new ArgumentOutOfRangeException(nameof(heartbeatTimeout), "Heartbeat timeout must be positive.");

        _heartbeatTimeout = heartbeatTimeout;
        _lastPulseTimestamp = Stopwatch.GetTimestamp();
    }

    public ModuleStatus Status { get; private set; } = ModuleStatus.Idle;
    public CancellationToken WatchdogToken => _cts.Token;
    public int HeartbeatCount => Volatile.Read(ref _heartbeatCount);
    public string? FaultReason { get; private set; }

    public void Pulse()
    {
        lock (_gate)
        {
            if (Status == ModuleStatus.Faulted)
                return;

            _lastPulseTimestamp = Stopwatch.GetTimestamp();
            Interlocked.Increment(ref _heartbeatCount);
        }
    }

    public void Reset()
    {
        lock (_gate)
        {
            _cts.Dispose();
            _cts = new CancellationTokenSource();
            _lastPulseTimestamp = Stopwatch.GetTimestamp();
            Status = ModuleStatus.Idle;
            FaultReason = null;
        }
    }

    public async Task<WatchdogReport> MonitorAsync(TimeSpan checkInterval, CancellationToken stopToken = default)
    {
        if (checkInterval <= TimeSpan.Zero)
            throw new ArgumentOutOfRangeException(nameof(checkInterval), "Check interval must be positive.");

        lock (_gate)
        {
            if (Status == ModuleStatus.Faulted)
                return new WatchdogReport(ModuleStatus.Faulted, true, ElapsedSinceLastPulse(), FaultReason ?? "Watchdog already faulted.");

            Status = ModuleStatus.Busy;
            _lastPulseTimestamp = Stopwatch.GetTimestamp();
        }

        try
        {
            while (!stopToken.IsCancellationRequested)
            {
                await Task.Delay(checkInterval, stopToken);
                var elapsed = ElapsedSinceLastPulse();
                if (elapsed > _heartbeatTimeout)
                {
                    CancellationTokenSource toCancel;
                    var reason = $"Heartbeat timeout exceeded ({elapsed.TotalMilliseconds:F0}ms > {_heartbeatTimeout.TotalMilliseconds:F0}ms).";
                    lock (_gate)
                    {
                        Status = ModuleStatus.Faulted;
                        FaultReason = reason;
                        toCancel = _cts;
                    }

                    toCancel.Cancel();
                    return new WatchdogReport(ModuleStatus.Faulted, true, elapsed, reason);
                }
            }
        }
        catch (OperationCanceledException) when (stopToken.IsCancellationRequested)
        {
            // Clean shutdown before timeout
        }

        lock (_gate)
        {
            if (Status != ModuleStatus.Faulted)
                Status = ModuleStatus.Idle;
        }

        return new WatchdogReport(Status, false, ElapsedSinceLastPulse(), "Stopped cleanly within heartbeat budget.");
    }

    public async Task<WatchdogReport> ExecuteWithWatchdogAsync(
        Func<CancellationToken, Task> workload,
        TimeSpan checkInterval,
        CancellationToken externalToken = default)
    {
        ArgumentNullException.ThrowIfNull(workload);

        if (Status == ModuleStatus.Faulted)
            throw new InvalidOperationException($"Watchdog is Faulted ({FaultReason}); call Reset() before executing new work.");

        using var monitorStop = CancellationTokenSource.CreateLinkedTokenSource(externalToken);
        using var workLinked = CancellationTokenSource.CreateLinkedTokenSource(externalToken, WatchdogToken);

        var monitorTask = MonitorAsync(checkInterval, monitorStop.Token);
        try
        {
            await workload(workLinked.Token);
        }
        catch (OperationCanceledException) when (WatchdogToken.IsCancellationRequested)
        {
            // Expected cancellation triggered by watchdog timeout
        }
        finally
        {
            monitorStop.Cancel();
        }

        return await monitorTask;
    }

    private TimeSpan ElapsedSinceLastPulse()
    {
        long last;
        lock (_gate)
        {
            last = _lastPulseTimestamp;
        }
        return Stopwatch.GetElapsedTime(last);
    }

    public void Dispose() => _cts.Dispose();
}
