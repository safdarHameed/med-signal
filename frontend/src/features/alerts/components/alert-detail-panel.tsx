"use client";

import { ChevronDown, CloudOff, Hospital, ScrollText } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { formatVitalValue } from "@/lib/format";
import { cn } from "@/lib/utils";
import {
  AskAssistantLink,
  assistantHref,
} from "@/features/assistant/components/ask-link";
import {
  METHOD_LABEL,
  OBSERVATION_LABEL,
  SOURCE_LABEL,
} from "@/features/replay/labels";
import type { AlertDetail, EvidenceObservation } from "@/types/alerts";

import {
  CATEGORY_META,
  EVIDENCE_META,
  PRIORITY_META,
  SIMULATED_LABEL,
  STATUS_META,
} from "../engine-meta";

const time = (iso: string | null | undefined) =>
  iso
    ? new Date(iso).toLocaleString([], {
        dateStyle: "short",
        timeStyle: "medium",
      })
    : "—";

function ObservationTable({ items }: { items: EvidenceObservation[] }) {
  return (
    <div className="overflow-x-auto rounded-md border">
      <table className="w-full text-left text-xs">
        <thead className="bg-surface text-muted-foreground">
          <tr>
            <th className="px-2 py-1.5 font-medium">Measurement</th>
            <th className="px-2 py-1.5 font-medium">Value</th>
            <th className="px-2 py-1.5 font-medium">Taken (charted)</th>
            <th className="px-2 py-1.5 font-medium">Recorded in source</th>
            <th className="px-2 py-1.5 font-medium">Received by MedSignal</th>
            <th className="px-2 py-1.5 font-medium">Available</th>
            <th className="px-2 py-1.5 font-medium">Source</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {items.map((o) => (
            <tr key={o.id}>
              <td className="px-2 py-1.5">
                {OBSERVATION_LABEL[o.observation_type]?.short ??
                  o.observation_type}{" "}
                <span className="text-muted-foreground">
                  · {METHOD_LABEL[o.measurement_method]}
                </span>
              </td>
              <td className="tabular px-2 py-1.5 font-medium">
                {formatVitalValue(o.value)} {o.unit}
              </td>
              <td className="tabular px-2 py-1.5">{time(o.charted_at)}</td>
              <td className="tabular px-2 py-1.5">{time(o.recorded_at)}</td>
              <td className="tabular px-2 py-1.5">{time(o.received_at)}</td>
              <td className="tabular px-2 py-1.5">{time(o.available_at)}</td>
              <td className="px-2 py-1.5">
                {SOURCE_LABEL[o.source_dataset as keyof typeof SOURCE_LABEL] ??
                  o.source_dataset}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Full explanation of one persisted alert, with lifecycle actions and audit history. */
export function AlertDetailPanel({
  alert,
  loading,
  error,
  onAction,
}: {
  alert: AlertDetail | undefined;
  loading: boolean;
  error: Error | undefined;
  onAction: (action: "acknowledge" | "resolve", note: string) => Promise<void>;
}) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState<string | null>(null);

  if (!alert) {
    if (error)
      return (
        <p className="flex items-center gap-2 p-4 text-sm text-status-critical-foreground">
          <CloudOff className="size-4" aria-hidden /> {error.message}
        </p>
      );
    return loading ? (
      <Skeleton className="h-96 w-full" />
    ) : (
      <p className="p-6 text-sm text-muted-foreground">
        Select an alert to see why it was raised.
      </p>
    );
  }

  const cat = alert.category ? CATEGORY_META[alert.category] : null;
  const ev = alert.evidence_state ? EVIDENCE_META[alert.evidence_state] : null;
  const latest = alert.evidence.latest ?? alert.evidence.onset;
  const run = async (action: "acknowledge" | "resolve") => {
    setBusy(true);
    setActionError(null);
    try {
      await onAction(action, note);
      setNote("");
    } catch (e) {
      setActionError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <article
      className={cn(
        "flex flex-col gap-4 rounded-lg border bg-background p-4",
        cat?.accent,
      )}
    >
      {alert.simulated && (
        <p className="flex items-center gap-2 rounded-md border border-brand-teal/50 bg-brand-teal-soft px-3 py-1.5 text-xs font-semibold tracking-wide uppercase">
          <Hospital className="size-4 text-brand-teal" aria-hidden />{" "}
          {SIMULATED_LABEL}
        </p>
      )}
      <header className="flex flex-col gap-2">
        <div className="flex flex-wrap items-center gap-2 text-xs">
          {cat && (
            <span
              className={cn(
                "inline-flex items-center gap-1 rounded-md border px-2 py-0.5 font-medium",
                cat.badge,
              )}
            >
              <cat.icon className="size-3.5" aria-hidden /> {cat.label}
            </span>
          )}
          <span className="inline-flex items-center gap-1.5">
            <span
              className={cn(
                "size-2 rounded-full",
                PRIORITY_META[alert.priority].dot,
              )}
              aria-hidden
            />
            {PRIORITY_META[alert.priority].label}
          </span>
          <span
            className={cn(
              "rounded px-1.5 py-0.5 font-medium",
              STATUS_META[alert.status].className,
            )}
          >
            {STATUS_META[alert.status].label}
          </span>
          {alert.condition_cleared_at ? (
            <span className="text-muted-foreground">
              Condition cleared {time(alert.condition_cleared_at)}
            </span>
          ) : alert.rule_id ? (
            <span className="text-muted-foreground">Condition still met</span>
          ) : null}
        </div>
        <h2 className="text-lg font-semibold leading-snug">
          {alert.patient_display_identifier} · {alert.title}
        </h2>
        <p className="text-sm text-foreground/85">{alert.description}</p>
        {cat && <p className="text-xs text-muted-foreground">{cat.hint}</p>}
      </header>

      {ev && (
        <div className="flex items-start gap-2 rounded-md bg-surface px-3 py-2 text-sm">
          <ev.icon
            className={cn("mt-0.5 size-4 shrink-0", ev.tone)}
            aria-hidden
          />
          <div>
            <p className={cn("font-medium", ev.tone)}>{ev.label}</p>
            <p className="text-xs text-muted-foreground">{ev.detail}</p>
            {latest?.evidence_notes?.map((n) => (
              <p key={n} className="text-xs text-foreground/80">
                • {n}
              </p>
            ))}
          </div>
        </div>
      )}

      {alert.rule && (
        <section className="flex flex-col gap-1 text-sm">
          <h3 className="text-xs font-semibold text-muted-foreground uppercase">
            Why the rule fired
          </h3>
          <p>
            <span className="font-medium">{alert.rule.rule_id}</span>:{" "}
            {alert.rule.condition}. {alert.rule.explanation}
          </p>
          <details className="group text-xs">
            <summary className="flex cursor-pointer list-none items-center gap-1 font-medium text-brand-teal">
              <ChevronDown
                className="size-3.5 transition-transform group-open:rotate-180"
                aria-hidden
              />
              Threshold source and limitations
            </summary>
            <p className="mt-1">
              Source: {alert.rule.source}. {alert.rule.source_note}
            </p>
            <ul className="mt-1 list-disc pl-4 text-muted-foreground">
              {alert.rule.limitations.map((l) => (
                <li key={l}>{l}</li>
              ))}
              <li>
                Experimental ruleset {alert.rule.version}; requires clinical
                review before any real use.
              </li>
            </ul>
          </details>
        </section>
      )}

      {latest?.observations && latest.observations.length > 0 && (
        <section className="flex flex-col gap-1.5">
          <h3 className="text-xs font-semibold text-muted-foreground uppercase">
            Triggering measurements
          </h3>
          <ObservationTable items={latest.observations} />
          {latest.other_methods_present &&
            latest.other_methods_present.length > 0 && (
              <p className="text-xs text-muted-foreground">
                Other methods present for this measurement:{" "}
                {latest.other_methods_present.join(", ")}. The rule uses the
                method with the most recent value.
              </p>
            )}
        </section>
      )}

      {latest?.quality_findings && latest.quality_findings.length > 0 && (
        <section className="flex flex-col gap-1">
          <h3 className="text-xs font-semibold text-muted-foreground uppercase">
            Data-quality findings
          </h3>
          <ul className="flex flex-col gap-1 text-sm">
            {latest.quality_findings.map((f, i) => (
              <li
                key={`${f.rule_id}-${i}`}
                className="border-l-2 border-dashed border-l-status-warning pl-2"
              >
                {f.message}{" "}
                <span className="text-xs text-muted-foreground">
                  ({f.rule_id}, {f.severity})
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {alert.simulated && alert.rule_id && alert.icu_stay_id && (
        <AskAssistantLink
          href={assistantHref.live(alert.icu_stay_id, alert.id)}
          className="self-start"
        >
          Ask the assistant to explain this alert
        </AskAssistantLink>
      )}

      {alert.allowed_actions.length > 0 && (
        <section className="flex flex-col gap-2 rounded-md border bg-surface/60 p-3">
          <label
            className="text-xs font-medium text-muted-foreground"
            htmlFor="alert-note"
          >
            Note (optional)
          </label>
          <Input
            id="alert-note"
            value={note}
            maxLength={500}
            onChange={(e) => setNote(e.target.value)}
            placeholder="e.g. measurement re-checked"
          />
          <div className="flex flex-wrap gap-2">
            {alert.allowed_actions.includes("acknowledge") && (
              <Button
                size="sm"
                disabled={busy}
                onClick={() => run("acknowledge")}
              >
                Acknowledge
              </Button>
            )}
            {alert.allowed_actions.includes("resolve") && (
              <Button
                size="sm"
                variant="outline"
                disabled={busy}
                onClick={() => run("resolve")}
              >
                Resolve
              </Button>
            )}
          </div>
          {alert.rule_id && !alert.condition_cleared_at && (
            <p className="text-xs text-muted-foreground">
              Resolving is possible once the rule condition has cleared.
              Acknowledging never resolves an alert.
            </p>
          )}
          {actionError && (
            <p className="text-xs text-status-critical-foreground">
              {actionError}
            </p>
          )}
        </section>
      )}

      <section className="flex flex-col gap-1">
        <h3 className="flex items-center gap-1 text-xs font-semibold text-muted-foreground uppercase">
          <ScrollText className="size-3.5" aria-hidden /> History
        </h3>
        <ol className="flex flex-col gap-1 text-xs">
          {alert.events.map((e) => (
            <li key={e.id} className="flex flex-wrap gap-x-2">
              <span className="tabular text-muted-foreground">
                {time(e.occurred_at)}
              </span>
              <span className="font-medium">
                {e.event_type.replaceAll("_", " ").toLowerCase()}
              </span>
              <span className="text-foreground/80">{e.description}</span>
              {typeof e.metadata.note === "string" && e.metadata.note && (
                <span className="italic">“{e.metadata.note}”</span>
              )}
              {typeof e.metadata.recurrence_of === "string" && (
                <span className="text-muted-foreground">
                  (recurrence of an earlier alert)
                </span>
              )}
            </li>
          ))}
        </ol>
      </section>
    </article>
  );
}
