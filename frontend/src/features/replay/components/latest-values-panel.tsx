import { Activity } from "lucide-react";

import { EmptyState } from "@/components/shared/empty-state";
import { formatDuration, formatElapsed, formatVitalValue } from "@/lib/format";
import { cn } from "@/lib/utils";
import { QUALITY_META } from "@/features/data-quality/quality-meta";
import type { MeasurementQuality } from "@/types/data-quality";
import type { LatestValue } from "@/types/replay";

import { METHOD_LABEL, OBSERVATION_LABEL, OBSERVATION_ORDER } from "../labels";

/** Latest available value per observation type, one row per measurement method. */
export function LatestValuesPanel({
  latest,
  freshIds,
  quality = [],
}: {
  latest: LatestValue[];
  freshIds: ReadonlySet<string>;
  /** Per-value data-quality context (from the same snapshot). */
  quality?: MeasurementQuality[];
}) {
  const qualityFor = (row: LatestValue) =>
    quality.find(
      (q) =>
        q.observation_type === row.observation_type &&
        q.measurement_method === row.measurement_method,
    );
  if (latest.length === 0) {
    return (
      <EmptyState
        icon={Activity}
        title="No observations available yet"
        description="Nothing had been recorded by this point of the stay. Press play or move the timeline."
        className="py-10"
      />
    );
  }
  const byType = OBSERVATION_ORDER.map((type) => ({
    type,
    rows: latest.filter((l) => l.observation_type === type),
  })).filter((g) => g.rows.length > 0);

  return (
    <div
      className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4"
      aria-label="Latest available values"
    >
      {byType.map(({ type, rows }) => (
        <section key={type} className="rounded-lg border bg-background p-3">
          <h3 className="mb-2 text-xs font-medium text-muted-foreground">
            {OBSERVATION_LABEL[type].label}
          </h3>
          <ul className="flex flex-col gap-2">
            {rows.map((row) => {
              const o = row.observation;
              const fresh = freshIds.has(o.id);
              // Same value, different spelling (e.g. UCUM "mm[Hg]" vs "mmHg"): show the
              // canonical unit and keep the source unit in the tooltip.
              const respelled =
                o.normalized_unit !== null &&
                o.normalized_unit !== o.unit &&
                o.normalized_value === o.value;
              return (
                <li
                  key={`${row.observation_type}-${row.measurement_method}`}
                  className={cn(
                    "flex flex-col gap-0.5 rounded-md px-2.5 py-2 transition-colors duration-700",
                    fresh
                      ? "bg-brand-teal-soft ring-1 ring-brand-teal/50"
                      : "bg-surface/60",
                  )}
                >
                  <div className="flex items-baseline justify-between gap-2">
                    <span className="tabular text-xl font-semibold leading-tight text-foreground">
                      {formatVitalValue(o.value)}
                      <span
                        className="ml-1 text-xs font-normal text-muted-foreground"
                        title={respelled ? `Source unit: ${o.unit}` : undefined}
                      >
                        {respelled ? o.normalized_unit : o.unit}
                      </span>
                      {!respelled &&
                        o.normalized_unit &&
                        o.normalized_unit !== o.unit &&
                        o.normalized_value !== null && (
                          <span className="ml-2 text-xs font-normal text-muted-foreground">
                            ≈ {formatVitalValue(o.normalized_value)}{" "}
                            {o.normalized_unit}
                          </span>
                        )}
                    </span>
                    {fresh && (
                      <span className="shrink-0 rounded bg-brand-teal px-1.5 py-px text-[10px] font-semibold text-white">
                        NEW
                      </span>
                    )}
                  </div>
                  <span className="text-[11px] font-medium text-foreground/80">
                    {METHOD_LABEL[row.measurement_method]}
                  </span>
                  <ValueQualityNote quality={qualityFor(row)} />
                  <span className="tabular text-[11px] text-muted-foreground">
                    charted {formatElapsed(o.charted_elapsed_seconds)} ·{" "}
                    {formatDuration(row.age_seconds)} ago
                    {o.stay_position === "BEFORE_ADMISSION" && (
                      <span className="text-status-warning-foreground">
                        {" "}
                        · before admission
                      </span>
                    )}
                  </span>
                </li>
              );
            })}
          </ul>
        </section>
      ))}
    </div>
  );
}

/** Why a value is flagged (plain language), or that a newer method supersedes it. */
function ValueQualityNote({
  quality,
}: {
  quality: MeasurementQuality | undefined;
}) {
  if (!quality) return null;
  if (quality.superseded_by_method) {
    return (
      <span className="text-[11px] text-muted-foreground">
        Older reading; a more recent{" "}
        {METHOD_LABEL[quality.superseded_by_method].toLowerCase()} value is
        available.
      </span>
    );
  }
  if (quality.status !== "WARNING" && quality.status !== "FAIL") return null;
  const meta = QUALITY_META[quality.status];
  const reasons = quality.findings
    .filter((f) => f.severity !== "INFO")
    .slice(0, 2);
  return (
    <span
      className={cn(
        "flex items-start gap-1 text-[11px] leading-snug",
        meta.className,
      )}
    >
      <meta.icon className="mt-px size-3.5 shrink-0" aria-hidden />
      <span>
        <span className="font-medium">{meta.label}: </span>
        {reasons.length > 0
          ? reasons.map((f) => f.message).join(" ")
          : `charted ${formatDuration(quality.age_seconds)} ago, older than expected.`}
      </span>
    </span>
  );
}
