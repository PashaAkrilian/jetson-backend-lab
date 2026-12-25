using Microsoft.EntityFrameworkCore;

namespace P05.AuditConfigApi.Data;

public sealed class AuditDbContext(DbContextOptions<AuditDbContext> options) : DbContext(options)
{
    public DbSet<RunConfigEntity> RunConfigs => Set<RunConfigEntity>();
    public DbSet<ConfigAuditLogEntity> AuditLogs => Set<ConfigAuditLogEntity>();

    protected override void OnModelCreating(ModelBuilder modelBuilder)
    {
        modelBuilder.Entity<RunConfigEntity>(e =>
        {
            e.ToTable("run_configs");
            e.HasKey(x => x.ConfigKey);
            e.Property(x => x.ConfigKey).HasColumnName("config_key");
            e.Property(x => x.RunId).HasColumnName("run_id").IsRequired();
            e.Property(x => x.MinConfidence).HasColumnName("min_confidence");
            e.Property(x => x.MaxDefectRatePct).HasColumnName("max_defect_rate_pct");
            e.Property(x => x.RoiProfile).HasColumnName("roi_profile").IsRequired();
            e.Property(x => x.Version).HasColumnName("version");
            e.Property(x => x.UpdatedBy).HasColumnName("updated_by").IsRequired();
            e.Property(x => x.UpdatedAtUtc).HasColumnName("updated_at_utc");
        });

        modelBuilder.Entity<ConfigAuditLogEntity>(e =>
        {
            e.ToTable("config_audit_logs");
            e.HasKey(x => x.Id);
            e.Property(x => x.Id).HasColumnName("id");
            e.Property(x => x.ConfigKey).HasColumnName("config_key").IsRequired();
            e.Property(x => x.RunId).HasColumnName("run_id").IsRequired();
            e.Property(x => x.Action).HasColumnName("action").IsRequired();
            e.Property(x => x.OldValuesJson).HasColumnName("old_values_json");
            e.Property(x => x.NewValuesJson).HasColumnName("new_values_json").IsRequired();
            e.Property(x => x.Reason).HasColumnName("reason").IsRequired();
            e.Property(x => x.Actor).HasColumnName("actor").IsRequired();
            e.Property(x => x.CorrelationId).HasColumnName("correlation_id").IsRequired();
            e.Property(x => x.CreatedAtUtc).HasColumnName("created_at_utc");
        });
    }
}

public sealed class RunConfigEntity
{
    public string ConfigKey { get; set; } = string.Empty;
    public string RunId { get; set; } = string.Empty;
    public double MinConfidence { get; set; } = 0.80;
    public double MaxDefectRatePct { get; set; } = 10.0;
    public string RoiProfile { get; set; } = "default-vial";
    public int Version { get; set; } = 1;
    public string UpdatedBy { get; set; } = string.Empty;
    public DateTimeOffset UpdatedAtUtc { get; set; } = DateTimeOffset.UtcNow;
}

public sealed class ConfigAuditLogEntity
{
    public long Id { get; set; }
    public string ConfigKey { get; set; } = string.Empty;
    public string RunId { get; set; } = string.Empty;
    public string Action { get; set; } = "UPSERT_CONFIG";
    public string? OldValuesJson { get; set; }
    public string NewValuesJson { get; set; } = string.Empty;
    public string Reason { get; set; } = string.Empty;
    public string Actor { get; set; } = string.Empty;
    public string CorrelationId { get; set; } = string.Empty;
    public DateTimeOffset CreatedAtUtc { get; set; } = DateTimeOffset.UtcNow;
}
