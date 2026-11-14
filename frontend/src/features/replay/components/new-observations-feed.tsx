import { Inbox } from "lucide-react";

import { formatElapsed, formatVitalValue } from "@/lib/format";
import type { ReplayObservation } from "@/types/replay";

import { METHOD_LABEL, OBSERVATION_LABEL } from "../labels";

/** Observations that became available during the most recent playback step. */
export function NewObservationsFeed({
  items,
  total,
  truncated,
  since,
  until,
  idleMessage = "Newly available observations appear here during playback.",
}: {
  items: ReplayObservation[];
  total: number;
  truncated: boolean;
  since: number | null;
  until: number;
  /** Shown before the first step (no `since` yet). */
  idleMessage?: string;
}) {
  return (
    <div className="flex flex-col gap-2">
      <p className="text-xs text-muted-foreground" aria-live="polite">
        {since === null
          ? idleMessage
          : total === 0
            ? `No new observations between ${formatElapsed(since)} and ${formatElapsed(until)}.`
            : `${total} new observation${total === 1 ? "" : "s"} became available between ${formatElapsed(since)} and ${formatElapsed(until)}${truncated ? ` (showing ${items.length})` : ""}.`}
      </p>
      {items.length === 0 ? (
        <div className="flex items-center justify-center gap-2 rounded-md border border-dashed py-6 text-xs text-muted-foreground">
          <Inbox className="size-4" aria-hidden /> Waiting for data
        </div>
      ) : (
        <ul className="flex max-h-72 flex-col divide-y overflow-y-auto rounded-md border">
          {items.map((o) => (
            <li
              key={o.id}
              className="flex items-center justify-between gap-3 px-3 py-1.5 text-sm"
            >
              <span className="min-w-0">
                <span className="font-medium text-foreground">
                  {OBSERVATION_LABEL[o.observation_type].short}
                </span>
                <span className="ml-1.5 text-xs text-muted-foreground">
                  {METHOD_LABEL[o.measurement_method]}
                </span>
              </span>
              <span className="tabular shrink-0 font-medium">
                {formatVitalValue(o.value)}
                <span
                  className="ml-1 text-xs font-normal text-muted-foreground"
                  title={`Source unit: ${o.unit}`}
                >
                  {o.normalized_unit !== null && o.normalized_value === o.value
                    ? o.normalized_unit
                    : o.unit}
                </span>
              </span>
              <span className="tabular hidden shrink-0 text-[11px] text-muted-foreground sm:block">
                charted {formatElapsed(o.charted_elapsed_seconds)} · available{" "}
                {formatElapsed(o.available_elapsed_seconds)}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
