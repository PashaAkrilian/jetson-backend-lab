using Npgsql;

namespace P03.IngestionGateway.Services;

public sealed class PostgresDeduplicationStore(string connectionString) : IDeduplicationStore
{
    public async Task<bool> IsAlreadySeenAsync(string eventId, CancellationToken ct)
    {
        await using var conn = new NpgsqlConnection(connectionString);
        await conn.OpenAsync(ct);

        const string sql = "SELECT 1 FROM ingested_events WHERE event_id = @event_id LIMIT 1;";
        await using var cmd = new NpgsqlCommand(sql, conn);
        cmd.Parameters.AddWithValue("event_id", eventId);

        var result = await cmd.ExecuteScalarAsync(ct);
        return result is not null;
    }

    public async Task MarkCommittedAsync(string eventId, string deviceId, string runId, CancellationToken ct)
    {
        await using var conn = new NpgsqlConnection(connectionString);
        await conn.OpenAsync(ct);

        const string sql = """
            INSERT INTO ingested_events (event_id, device_id, run_id)
            VALUES (@event_id, @device_id, @run_id)
            ON CONFLICT (event_id) DO NOTHING;
            """;

        await using var cmd = new NpgsqlCommand(sql, conn);
        cmd.Parameters.AddWithValue("event_id", eventId);
        cmd.Parameters.AddWithValue("device_id", deviceId);
        cmd.Parameters.AddWithValue("run_id", runId);

        await cmd.ExecuteNonQueryAsync(ct);
    }
}
