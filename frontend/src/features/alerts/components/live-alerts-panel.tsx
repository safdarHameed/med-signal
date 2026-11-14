"use client";

import { BellOff, Hospital } from "lucide-react";
import Link from "next/link";
import { useCallback, useState } from "react";

import { Button } from "@/components/ui/button";
import { usePolling } from "@/hooks/use-polling";
import { formatRelativeTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { acknowledgeAlert, listAlerts } from "@/services/alerts";

import {
  CATEGORY_META,
  EVIDENCE_META,
  PRIORITY_META,
  SIMULATED_LABEL,
  STATUS_META,
} from "../engine-meta";

/** Open persisted alerts of one simulated stay, with quick acknowledgement. */
export function LiveAlertsPanel({ stayId }: { stayId: string }) {
  const [busy, setBusy] = useState<string | null>(null);
  const alerts = usePolling(
    useCallback(
      (signal: AbortSignal) =>
        listAlerts(
          {
            icu_stay_id: stayId,
            status: ["NEW", "ACKNOWLEDGED"],
            page_size: 50,
          },
          signal,
        ),
      [stayId],
    ),
    10_000,
  );
  const ack = async (id: string) => {
    setBusy(id);
    try {
      await acknowledgeAlert(id);
      alerts.refresh();
    } finally {
      setBusy(null);
    }
  };
  const items = alerts.data?.items ?? [];
  const groups = (["CLINICAL_OBSERVATION", "DATA_VERIFICATION"] as const).map(
    (c) => ({
      c,
      items: items.filter((a) => a.category === c),
    }),
  );
  return (
    <div className="flex flex-col gap-3">
      <p className="flex items-center gap-2 text-xs font-semibold tracking-wide uppercase">
        <Hospital className="size-4 text-brand-teal" aria-hidden />{" "}
        {SIMULATED_LABEL}
      </p>
      {alerts.status === "error" && !alerts.data && (
        <p className="text-sm text-status-critical-foreground">
          Alerts unavailable: {alerts.error.message}
        </p>
      )}
      {alerts.data && items.length === 0 && (
        <p className="flex items-center gap-2 text-sm text-muted-foreground">
          <BellOff className="size-4" aria-hidden /> No open alerts for this
          bed.
        </p>
      )}
      <div className="grid gap-3 lg:grid-cols-2">
        {groups.map(({ c, items: list }) => {
          const meta = CATEGORY_META[c];
          return (
            <section key={c} className="flex flex-col gap-1.5">
              <h4 className="text-xs font-semibold text-muted-foreground">
                {meta.label} ({list.length})
              </h4>
              <ul className="flex max-h-80 flex-col gap-1.5 overflow-y-auto">
                {list.map((a) => (
                  <li
                    key={a.id}
                    className={cn(
                      "flex flex-col gap-1 rounded-md border bg-background px-3 py-2",
                      meta.accent,
                    )}
                  >
                    <span className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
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
                      {a.evidence_state && (
                        <span className={EVIDENCE_META[a.evidence_state].tone}>
                          {EVIDENCE_META[a.evidence_state].label}
                        </span>
                      )}
                      <span
                        className={cn(
                          "rounded px-1 py-px text-[10px] font-medium",
                          STATUS_META[a.status].className,
                        )}
                      >
                        {STATUS_META[a.status].label}
                      </span>
                      <span className="ml-auto">
                        {formatRelativeTime(a.triggered_at)}
                      </span>
                    </span>
                    <span className="text-sm font-medium">{a.title}</span>
                    <span className="text-xs text-muted-foreground">
                      {a.condition_cleared_at
                        ? "Condition cleared; can be resolved."
                        : "Condition still met."}
                    </span>
                    <span className="flex gap-2">
                      {a.status === "NEW" && (
                        <Button
                          size="sm"
                          variant="outline"
                          disabled={busy === a.id}
                          onClick={() => ack(a.id)}
                        >
                          Acknowledge
                        </Button>
                      )}
                      <Link
                        href={`/alerts?alert=${encodeURIComponent(a.id)}`}
                        className="self-center text-xs font-medium text-brand-teal hover:underline"
                      >
                        Details
                      </Link>
                    </span>
                  </li>
                ))}
              </ul>
            </section>
          );
        })}
      </div>
    </div>
  );
}
