using P01.Core;

namespace P01.Modules;

public sealed class MockInstrumentModule : IInstrumentModule 
{
	public string Name { get; }
	public ModuleStatus Status { get; private set; } = ModuleStatus.Idle;

	public MockInstrumentModule(string name) => Name = name;

	public async Task<CommandResult> ExecuteAsync(CommandRequest request, CancellationToken ct)
	{
		if (Status == ModuleStatus.Faulted)
		{
			return new CommandResult(
				request.RunId, Name, request.CommandName,
				CommandOutcome.Faulted, "Module is faulted; reset required.");
		}

		Status = ModuleStatus.Busy;
		try 
		{
			await Task.Delay(request.DurationMs, ct);

			if (request.SimulateTimeout)
			{
				Status = ModuleStatus.Faulted;
				return new CommandResult(
					request.RunId, Name, request.CommandName,
					CommandOutcome.Faulted, "Simulated hardware timeout.");
			}

			Status = ModuleStatus.Idle;
				return new CommandResult(
					request.RunId, Name, request.CommandName,
					CommandOutcome.Succeeded, $"Completed in {request.DurationMs}ms.");
		}
		catch (OperationCanceledException)
		{
			Status = ModuleStatus.Idle;
			throw;
		}
	}

	public void ResetFault() => Status = ModuleStatus.Idle;
}
