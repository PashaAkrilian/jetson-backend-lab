using P03.IngestionGateway.Models;
using Xunit;

namespace P03.IngestionGateway.Tests;

public sealed class DeduplicationStoreTests
{
    [Fact]
    public void TryMarkSeen_ShouldRejectDuplicateEventId()
    {
        var store = new DeduplicationStore();

        var first = store.TryMarkSeen("EVT-DUP-01");
        var second = store.TryMarkSeen("EVT-DUP-01");

        Assert.True(first);
        Assert.False(second);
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
