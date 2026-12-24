using System.Collections.Concurrent;

namespace P01.Core;

public sealed class InstrumentCoordinator
{
    private readonly ConcurrentDictionary<string, SemaphoreSlim> _locks = new();

    public async Task<CommandResult> EnqueueAndRunAsync(
        IInstrumentModule module,
        CommandRequest request,
        CancellationToken ct)
    {
        var gate = _locks.GetOrAdd(module.Name, _ => new SemaphoreSlim(1, 1));
        var acquired = false;

        try
        {
            await gate.WaitAsync(ct);
            acquired = true;

            return await module.ExecuteAsync(request, ct);
        }
        catch (OperationCanceledException)
        {
            return new CommandResult(
                request.RunId,
                module.Name,
                request.CommandName,
                CommandOutcome.Cancelled,
                "Command aborted via CancellationToken.");
        }
        finally
        {
            if (acquired)
            {
                gate.Release();
            }
        }
    }
}
