import { Droplets, Syringe } from "lucide-react";

import { EmptyState } from "@/components/shared/empty-state";
import { formatElapsed } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { ReplaySnapshot, ReplayTreatmentSegment } from "@/types/replay";

function rate(seg: ReplayTreatmentSegment) {
  return seg.rate === null ? "—" : `${seg.rate.toLocaleString(undefined, { maximumFractionDigits: 4 })} ${seg.rate_unit ?? ""}`;
}

/**
 * Infusions as recorded: each row is a rate *segment*. Segments sharing an order group
 * are rate changes of the same order, not separate treatment courses.
 */
export function TreatmentPanel({ treatments }: { treatments: ReplaySnapshot["treatments"] }) {
  const { active, segments, segments_truncated } = treatments;
  // Within each order group, segments after the earliest one are rate changes.
  const firstInGroup = new Map<number, number>();
  for (const s of segments) {
    const prev = firstInGroup.get(s.order_group);
    if (prev === undefined || s.start_elapsed_seconds < prev) {
      firstInGroup.set(s.order_group, s.start_elapsed_seconds);
    }
  }

  if (segments.length === 0) {
    return (
      <EmptyState
        icon={Syringe}
        title="No infusions recorded yet"
        description="Vasopressor infusion segments appear here once they become available."
        className="py-8"
      />
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <div>
        <h3 className="mb-1.5 text-xs font-medium text-muted-foreground">
          Running now ({active.length})
        </h3>
        {active.length === 0 ? (
          <p className="text-sm text-muted-foreground">No infusion running at this time.</p>
        ) : (
          <ul className="flex flex-col gap-1.5">
            {active.map((s) => (
              <li
                key={s.id}
                className="flex flex-col gap-0.5 rounded-md border border-brand-teal/30 bg-brand-teal-soft/50 px-3 py-2"
              >
                <span className="flex items-center justify-between gap-2">
                  <span className="flex items-center gap-2 text-sm font-medium text-foreground">
                    <Droplets className="size-4 text-brand-teal" aria-hidden />
                    {s.medication_name}
                  </span>
                  <span className="tabular text-sm font-semibold">{rate(s)}</span>
                </span>
                <span className="tabular text-[11px] text-muted-foreground">
                  running since {formatElapsed(s.start_elapsed_seconds)} · order #{s.order_group}
                </span>
              </li>
            ))}
          </ul>
        )}
      </div>
      <div>
        <h3 className="mb-1.5 text-xs font-medium text-muted-foreground">
          Segments recorded so far (newest first{segments_truncated ? ", truncated" : ""})
        </h3>
        <ul className="flex max-h-64 flex-col divide-y overflow-y-auto rounded-md border text-sm">
          {segments.map((s) => {
            const rateChange = firstInGroup.get(s.order_group) !== s.start_elapsed_seconds;
            return (
              <li key={s.id} className="flex flex-col gap-0.5 px-3 py-1.5">
                <span className="flex items-center justify-between gap-3">
                <span className="min-w-0">
                  <span className="font-medium">{s.medication_name}</span>
                  <span
                    className={cn(
                      "ml-2 inline-block rounded px-1.5 py-px text-[10px] font-medium whitespace-nowrap",
                      rateChange ? "bg-status-warning-soft text-status-warning-foreground" : "bg-muted text-muted-foreground",
                    )}
                  >
                    {rateChange ? "rate change" : "start"} · order #{s.order_group}
                  </span>
                </span>
                <span className="tabular shrink-0 text-right font-medium">{rate(s)}</span>
                </span>
                <span className="tabular text-[11px] text-muted-foreground">
                  {formatElapsed(s.start_elapsed_seconds)} →{" "}
                  {s.ongoing ? "running" : s.end_elapsed_seconds === null ? "—" : formatElapsed(s.end_elapsed_seconds)}
                  {s.status ? ` · ${s.status}` : ""}
                </span>
              </li>
            );
          })}
        </ul>
      </div>
    </div>
  );
}
