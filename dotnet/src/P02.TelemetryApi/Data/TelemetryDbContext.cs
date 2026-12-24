using Microsoft.EntityFrameworkCore;

namespace P02.TelemetryApi.Data;

public sealed class TelemetryDbContext(DbContextOptions<TelemetryDbContext> options) : DbContext(options)
{
    public DbSet<TestRunEntity> TestRuns => Set<TestRunEntity>();
    public DbSet<InspectionResultEntity> InspectionResults => Set<InspectionResultEntity>();

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        modelBuilder.Entity<TestRunEntity>(entity =>
        {
            entity.ToTable("test_runs");
            entity.HasKey(e => e.RunId);

            entity.Property(e => e.RunId).HasColumnName("run_id").HasMaxLength(64);
            entity.Property(e => e.DeviceId).HasColumnName("device_id").HasMaxLength(64).IsRequired();
            entity.Property(e => e.Status).HasColumnName("status").HasMaxLength(64).IsRequired();
            entity.Property(e => e.CreatedAt).HasColumnName("created_at").IsRequired();
        });

        modelBuilder.Entity<InspectionResultEntity>(entity =>
        {
            entity.ToTable("inspection_results");
            entity.HasKey(e => e.Id);

            entity.Property(e => e.Id).HasColumnName("id").ValueGeneratedOnAdd();
            entity.Property(e => e.RunId).HasColumnName("run_id").HasMaxLength(64).IsRequired();
            entity.Property(e => e.SampleCode).HasColumnName("sample_code").HasMaxLength(128).IsRequired();
            entity.Property(e => e.Passed).HasColumnName("passed").IsRequired();
            entity.Property(e => e.Confidence).HasColumnName("confidence").IsRequired();
            entity.Property(e => e.DefectCode).HasColumnName("defect_code").HasMaxLength(64);
            entity.Property(e => e.CreatedAt).HasColumnName("created_at").IsRequired();

            entity.HasOne(e => e.Run)
                .WithMany(r => r.Results)
                .HasForeignKey(e => e.RunId)
                .OnDelete(DeleteBehavior.Cascade);

            entity.HasIndex(e => e.RunId).HasDatabaseName("ix_results_run_id");
            entity.HasIndex(e => e.CreatedAt).HasDatabaseName("ix_results_created_at");
        });
    }
}

public sealed class TestRunEntity
{
    public string RunId { get; set; } = string.Empty;
    public string DeviceId { get; set; } = string.Empty;
    public string Status { get; set; } = "Active";
    public DateTimeOffset CreatedAt { get; set; } = DateTimeOffset.UtcNow;
    public List<InspectionResultEntity> Results { get; set; } = [];
}

public sealed class InspectionResultEntity
{
    public long Id { get; set; }
    public string RunId { get; set; } = string.Empty;
    public string SampleCode { get; set; } = string.Empty;
    public bool Passed { get; set; }
    public double Confidence { get; set; }
    public string? DefectCode { get; set; }
    public DateTimeOffset CreatedAt { get; set; } = DateTimeOffset.UtcNow;
    public TestRunEntity? Run { get; set; }
}
