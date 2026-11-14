import { BellOff } from "lucide-react";

import { formatElapsed, formatVitalValue } from "@/lib/format";
import { cn } from "@/lib/utils";
import { AskAssistantLink } from "@/features/assistant/components/ask-link";
import { METHOD_LABEL } from "@/features/replay/labels";
import type { ReplayAlert, ReplayAlerts } from "@/types/alerts";

import {
  CATEGORY_META,
  CLEARED_ICON,
  EVIDENCE_META,
  PRIORITY_META,
} from "../engine-meta";

function Row({ a, askHref }: { a: ReplayAlert; askHref?: (episodeId: string) => string }) {
  const cat = CATEGORY_META[a.category];
  const ev = EVIDENCE_META[a.evidence_state];
  const o = a.observations[0];
  return (
    <li
      className={cn(
        "flex flex-col gap-0.5 rounded-md border bg-background px-3 py-2",
        cat.accent,
      )}
    >
      <span className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <cat.icon className="size-3.5" aria-hidden />
        {cat.short}
        <span className="inline-flex items-center gap-1">
          <span
            className={cn(
              "size-1.5 rounded-full",
              PRIORITY_META[a.priority].dot,
            )}
            aria-hidden
          />
          {PRIORITY_META[a.priority].label}
        </span>
        <span className={ev.tone}>{ev.label}</span>
        <span className="tabular ml-auto">
          raised {formatElapsed(a.raised_elapsed_seconds)}
          {a.cleared_elapsed_seconds !== null &&
            ` · cleared ${formatElapsed(a.cleared_elapsed_seconds)}`}
        </span>
      </span>
      <span className="text-sm font-medium">{a.title}</span>
      <span className="text-xs text-foreground/80">{a.summary}</span>
      {o && (
        <span className="tabular text-[11px] text-muted-foreground">
          {formatVitalValue(o.value)} {o.unit} ·{" "}
          {METHOD_LABEL[o.measurement_method]} · charted{" "}
          {formatElapsed(o.charted_elapsed_seconds)} · available{" "}
          {formatElapsed(o.available_elapsed_seconds)}
        </span>
      )}
      {askHref && (
        <AskAssistantLink href={askHref(a.episode_id)} className="self-start text-[11px]">
          Explain with the assistant
        </AskAssistantLink>
      )}
    </li>
  );
}

/**
 * Alerts reconstructed for a replay instant from data available then. Clinical and
 * data-verification alerts are listed separately; there are no lifecycle actions for
 * historical data.
 */
export function ReplayAlertsPanel({
  alerts,
  askHref,
}: {
  alerts: ReplayAlerts;
  /** Link to the assistant focused on one episode (optional). */
  askHref?: (episodeId: string) => string;
}) {
  const clinical = alerts.active.filter(
    (a) => a.category === "CLINICAL_OBSERVATION",
  );
  const data = alerts.active.filter((a) => a.category === "DATA_VERIFICATION");
  const Cleared = CLEARED_ICON;
  return (
    <div className="flex flex-col gap-3">
      {alerts.active.length === 0 ? (
        <p className="flex items-center gap-2 text-sm text-muted-foreground">
          <BellOff className="size-4" aria-hidden /> No active alerts at{" "}
          {formatElapsed(alerts.evaluated_elapsed_seconds)}.
        </p>
      ) : (
        <div className="grid gap-3 lg:grid-cols-2">
          {(
            [
              ["Clinical observation", clinical],
              ["Data verification", data],
            ] as const
          ).map(([title, items]) => (
            <section key={title} className="flex flex-col gap-1.5">
              <h4 className="text-xs font-semibold text-muted-foreground">
                {title} ({items.length})
              </h4>
              {items.length === 0 ? (
                <p className="text-xs text-muted-foreground">None active.</p>
              ) : (
                <ul className="flex max-h-80 flex-col gap-1.5 overflow-y-auto">
                  {items.map((a) => (
                    <Row key={a.episode_id} a={a} askHref={askHref} />
                  ))}
                </ul>
              )}
            </section>
          ))}
        </div>
      )}
      {alerts.recently_cleared.length > 0 && (
        <details className="text-xs">
          <summary className="flex cursor-pointer items-center gap-1 font-medium text-brand-teal">
            <Cleared className="size-3.5" aria-hidden /> Cleared in the last 6 h
            ({alerts.recently_cleared.length})
          </summary>
          <ul className="mt-1.5 flex flex-col gap-1.5">
            {alerts.recently_cleared.slice(0, 10).map((a) => (
              <Row key={a.episode_id} a={a} askHref={askHref} />
            ))}
          </ul>
        </details>
      )}
      <p className="text-[11px] text-muted-foreground">
        Reconstructed from data available at this time (ruleset{" "}
        {alerts.ruleset_version}).{" "}
        {(alerts.counts.pending ?? 0) > 0 &&
          `${alerts.counts.pending} condition(s) currently met but not yet raised (overdue or missing measurements must persist 60 min). `}
        {alerts.counts.suppressed ?? 0} short overdue/missing episodes
        suppressed (&lt; 60 min). {alerts.disclaimer}
      </p>
    </div>
  );
}
