namespace P01.Core;

public enum ModuleStatus { Idle, Busy, Faulted }
public enum CommandOutcome { Succeeded, Cancelled, Faulted }

public sealed record CommandRequest (
	string RunId,
	string CommandName,
	int DurationMs,
	bool SimulateTimeout = false);

public sealed record CommandResult(
	string RunId,
	string ModuleName,
	string CommandName,
	CommandOutcome Outcome,
	string Detail);

public interface IInstrumentModule
{
	string Name { get; }
	ModuleStatus Status { get; }
	Task<CommandResult> ExecuteAsync(CommandRequest request, CancellationToken ct);
}
