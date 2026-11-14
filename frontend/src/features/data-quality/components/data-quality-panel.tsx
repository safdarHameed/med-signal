import { ChevronDown, FlaskConical } from "lucide-react";

import { cn } from "@/lib/utils";
import type { DataQualityAssessment, QualityFinding, QualityLevel } from "@/types/data-quality";

import { DIMENSION_LABEL, QUALITY_META } from "../quality-meta";

export function QualityBadge({ status, className }: { status: QualityLevel; className?: string }) {
  const meta = QUALITY_META[status];
  return (
    <span
      className={cn(
        "inline-flex h-6 items-center gap-1.5 rounded-md border px-2 text-xs font-medium whitespace-nowrap",
        meta.tone,
        className,
      )}
    >
      <meta.icon className="size-3.5" aria-hidden />
      {meta.label}
    </span>
  );
}

function FindingRow({ f }: { f: QualityFinding }) {
  const tone =
    f.severity === "FAIL"
      ? "border-l-status-critical"
      : f.severity === "WARNING"
        ? "border-l-status-warning"
        : "border-l-border";
  const hint = typeof f.details.hint === "string" ? f.details.hint : null;
  return (
    <li className={cn("border-l-2 py-1 pl-2.5 text-sm", tone)} title={f.rule_id}>
      <span className="text-foreground">{f.message}</span>
      {(f.threshold || hint) && (
        <span className="block text-xs text-muted-foreground">
          {f.threshold && `Rule: ${f.threshold}. `}
          {hint}
        </span>
      )}
    </li>
  );
}

/**
 * Overall data reliability and the five quality dimensions at the replay time.
 * Separate from (and never mixed with) clinical-risk indicators.
 */
export function DataQualityPanel({ quality }: { quality: DataQualityAssessment }) {
  const issues = quality.dimensions.reduce(
    (n, d) => n + d.findings.filter((f) => f.severity !== "INFO").length,
    0,
  );
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <QualityBadge status={quality.overall_status} className="h-7 text-sm" />
        <span className="text-sm text-muted-foreground">
          {quality.overall_status === "INSUFFICIENT_DATA"
            ? "Not enough data yet to judge reliability."
            : issues === 0
              ? `No data-quality issues among ${quality.observations_considered} available values.`
              : `${issues} data-quality issue${issues === 1 ? "" : "s"} to review.`}
        </span>
        {quality.reliability_index !== null && (
          <span
            className="tabular ml-auto text-xs text-muted-foreground"
            title="Experimental summary: mean of assessed dimensions (Reliable = 1, Check data = 0.5, Data problem = 0). Not a probability; always read the individual results."
          >
            Reliability index {quality.reliability_index.toFixed(2)} (experimental)
          </span>
        )}
      </div>

      <ul className="grid gap-2 sm:grid-cols-2 xl:grid-cols-5" aria-label="Data-quality dimensions">
        {quality.dimensions.map((d) => {
          const meta = QUALITY_META[d.status];
          const label = DIMENSION_LABEL[d.dimension] ?? { label: d.dimension, question: "" };
          const actionable = d.findings.filter((f) => f.severity !== "INFO");
          const context = d.findings.filter((f) => f.severity === "INFO");
          return (
            <li key={d.dimension} className="flex flex-col gap-1 rounded-lg border bg-background p-3">
              <span className="text-xs font-medium text-muted-foreground" title={label.question}>
                {label.label}
              </span>
              <span
                className={cn(
                  "inline-flex items-center gap-1 text-sm font-semibold whitespace-nowrap",
                  meta.className,
                )}
              >
                <meta.icon className="size-4" aria-hidden />
                {meta.label}
              </span>
              <p className="text-xs leading-snug text-foreground/85">{d.summary}</p>
              {(actionable.length > 0 || context.length > 0) && (
                <details className="group mt-0.5">
                  <summary className="flex cursor-pointer list-none items-center gap-1 text-xs font-medium text-brand-teal">
                    <ChevronDown className="size-3.5 transition-transform group-open:rotate-180" aria-hidden />
                    {actionable.length > 0
                      ? `Why? (${actionable.length})`
                      : `Context (${context.length})`}
                  </summary>
                  <ul className="mt-1.5 flex flex-col gap-1">
                    {[...actionable, ...context].map((f, i) => (
                      <FindingRow key={`${f.rule_id}-${i}`} f={f} />
                    ))}
                  </ul>
                </details>
              )}
            </li>
          );
        })}
      </ul>

      <p className="flex items-start gap-1.5 text-[11px] text-muted-foreground">
        <FlaskConical className="mt-px size-3.5 shrink-0" aria-hidden />
        <span>
          {quality.disclaimer} Overall status is the most severe assessed dimension; a missing or
          questionable measurement is not evidence of clinical deterioration.
        </span>
      </p>
    </div>
  );
}
