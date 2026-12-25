namespace P03.IngestionGateway.Services;

public interface IDeduplicationStore
{
    Task<bool> IsAlreadySeenAsync(string eventId, CancellationToken ct);
    Task MarkCommittedAsync(string eventId, string deviceId, string runId, CancellationToken ct);
}
