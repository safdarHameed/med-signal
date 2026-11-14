import { Info } from "lucide-react";
import type { ReactNode } from "react";

import { cn } from "@/lib/utils";
import type { QualityLevel } from "@/types/data-quality";

import { formatCount, formatShare } from "../format";

export const QUALITY_META: Record<QualityLevel, { label: string; bar: string; dot: string }> = {
  GOOD: { label: "Good", bar: "bg-status-ok", dot: "bg-status-ok" },
  WARNING: { label: "Warning", bar: "bg-status-warning", dot: "bg-status-warning" },
  FAIL: { label: "Fail", bar: "bg-status-critical", dot: "bg-status-critical" },
  INSUFFICIENT_DATA: {
    label: "Insufficient data",
    bar: "bg-status-neutral/60",
    dot: "bg-status-neutral",
  },
  NOT_ASSESSED: { label: "Not assessed", bar: "bg-muted", dot: "bg-muted-foreground" },
};

/** A number the API returned, tagged so UI/API consistency can be checked. */
export function Metric({
  id,
  value,
  children,
  className,
}: {
  id: string;
  value: number | null;
  children: ReactNode;
  className?: string;
}) {
  return (
    <span data-metric={id} data-value={value ?? ""} className={cn("tabular", className)}>
      {children}
    </span>
  );
}

/** Small explanatory text under a heading. */
export function Explainer({ children, className }: { children: ReactNode; className?: string }) {
  return <p className={cn("text-xs leading-relaxed text-muted-foreground", className)}>{children}</p>;
}

export function Note({ children }: { children: ReactNode }) {
  return (
    <p className="flex gap-1.5 text-xs leading-relaxed text-muted-foreground">
      <Info className="mt-0.5 size-3.5 shrink-0" aria-hidden />
      <span>{children}</span>
    </p>
  );
}

export function SectionTitle({ children, hint }: { children: ReactNode; hint?: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <h3 className="text-sm font-semibold text-foreground">{children}</h3>
      {hint ? <Explainer>{hint}</Explainer> : null}
    </div>
  );
}

/** Horizontal bar list. Bar widths are relative to the largest value shown. */
export function BarList({
  items,
  barClass = "bg-brand-teal/70",
  metricPrefix,
  empty = "Nothing to show in this scope.",
  showShare = true,
}: {
  items: { key: string; label: ReactNode; count: number; share?: number | null; barClass?: string }[];
  barClass?: string;
  metricPrefix?: string;
  empty?: string;
  showShare?: boolean;
}) {
  const max = Math.max(0, ...items.map((i) => i.count));
  if (!items.length || max === 0) {
    return <p className="text-sm text-muted-foreground">{empty}</p>;
  }
  return (
    <ul className="flex flex-col gap-2">
      {items.map((i) => (
        <li key={i.key} className="flex flex-col gap-1">
          <div className="flex items-baseline justify-between gap-3 text-sm">
            <span className="min-w-0 truncate text-foreground/90">{i.label}</span>
            <span className="shrink-0 text-xs text-muted-foreground">
              <Metric
                id={metricPrefix ? `${metricPrefix}.${i.key}` : i.key}
                value={i.count}
                className="font-medium text-foreground"
              >
                {formatCount(i.count)}
              </Metric>
              {showShare && i.share !== undefined ? ` · ${formatShare(i.share)}` : null}
            </span>
          </div>
          <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted" aria-hidden>
            <div
              className={cn("h-full rounded-full", i.barClass ?? barClass)}
              style={{ width: `${(i.count / max) * 100}%` }}
            />
          </div>
        </li>
      ))}
    </ul>
  );
}

/** One stacked bar of quality statuses (shares of checkpoints) with a legend. */
export function StatusBar({
  statuses,
  metricPrefix,
}: {
  statuses: { status: QualityLevel; count: number; share: number | null }[];
  metricPrefix: string;
}) {
  const total = statuses.reduce((s, x) => s + x.count, 0);
  return (
    <div className="flex flex-col gap-2">
      <div
        className="flex h-3 w-full overflow-hidden rounded-full bg-muted"
        role="img"
        aria-label={statuses
          .map((s) => `${QUALITY_META[s.status].label}: ${formatShare(s.share)}`)
          .join(", ")}
      >
        {total > 0 &&
          statuses
            .filter((s) => s.count > 0)
            .map((s) => (
              <div
                key={s.status}
                className={QUALITY_META[s.status].bar}
                style={{ width: `${(s.count / total) * 100}%` }}
              />
            ))}
      </div>
      <ul className="flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
        {statuses.map((s) => (
          <li key={s.status} className="inline-flex items-center gap-1.5">
            <span className={cn("size-2 rounded-full", QUALITY_META[s.status].dot)} aria-hidden />
            {QUALITY_META[s.status].label}
            <Metric
              id={`${metricPrefix}.${s.status}`}
              value={s.count}
              className="font-medium text-foreground"
            >
              {formatCount(s.count)}
            </Metric>
            <span>({formatShare(s.share)})</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

export function KeyValue({
  label,
  children,
  hint,
}: {
  label: ReactNode;
  children: ReactNode;
  hint?: ReactNode;
}) {
  return (
    <div className="flex flex-col gap-0.5 rounded-md border bg-surface/50 px-3 py-2">
      <span className="text-[11px] font-medium text-muted-foreground">{label}</span>
      <span className="text-sm font-semibold text-foreground">{children}</span>
      {hint ? <span className="text-[11px] leading-snug text-muted-foreground">{hint}</span> : null}
    </div>
  );
}
