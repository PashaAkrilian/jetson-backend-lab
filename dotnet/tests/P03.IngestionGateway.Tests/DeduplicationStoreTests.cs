using P03.IngestionGateway.Models;
using P03.IngestionGateway.Services;
using Xunit;

namespace P03.IngestionGateway.Tests;

public sealed class DeduplicationStoreTests
{
    private sealed class FakeDeduplicationStore : IDeduplicationStore
    {
        private readonly HashSet<string> _seen = [];

        public Task<bool> IsAlreadySeenAsync(string eventId, CancellationToken ct) =>
            Task.FromResult(_seen.Contains(eventId));

        public Task MarkCommittedAsync(string eventId, string deviceId, string runId, CancellationToken ct)
        {
            _seen.Add(eventId);
            return Task.CompletedTask;
        }
    }

    [Fact]
    public async Task MarkCommittedAsync_ShouldMarkEventAsSeen()
    {
        IDeduplicationStore store = new FakeDeduplicationStore();

        Assert.False(await store.IsAlreadySeenAsync("EVT-DUP-01", CancellationToken.None));

        await store.MarkCommittedAsync("EVT-DUP-01", "jetson-nano-b01", "RUN-PG-01", CancellationToken.None);

        Assert.True(await store.IsAlreadySeenAsync("EVT-DUP-01", CancellationToken.None));
    }

    [Fact]
    public void EdgeBatchRequest_ShouldPreserveEventsOrder()
    {
        var now = DateTimeOffset.UtcNow;
        var batch = new EdgeBatchRequest(
            "jetson-nano-b01",
            [
                new EdgeInspectionEvent("EVT-1", "RUN-PG-01", "VIAL-01", true, 0.98, null, now),
                new EdgeInspectionEvent("EVT-2", "RUN-PG-01", "VIAL-02", false, 0.87, "LOW_FILL", now)
            ]);

        Assert.Equal(2, batch.Events.Count);
        Assert.Equal("LOW_FILL", batch.Events[1].DefectCode);
    }
}
