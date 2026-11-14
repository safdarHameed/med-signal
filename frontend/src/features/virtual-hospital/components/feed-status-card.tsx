import { CircleAlert, CircleCheck, CloudOff, RadioTower } from "lucide-react";

import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { formatRelativeTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { FeedStatus } from "@/types/virtual-hospital";

import { OUTCOME_LABEL, REASON_LABEL } from "../labels";

/** Health of the simulated FHIR feed: last poll, what was received and what was not stored. */
export function FeedStatusCard({
  feed,
  error,
}: {
  feed: FeedStatus | undefined;
  error: Error | undefined;
}) {
  const run = feed?.last_run ?? null;
  const failed = run?.status === "FAILED";
  return (
    <Card className="min-w-0">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <RadioTower className="size-4 text-brand-teal" aria-hidden />
          FHIR feed
        </CardTitle>
        <CardDescription>
          {feed?.source_label ?? "Local simulated FHIR R4 server"}
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-3 text-sm">
        {!feed && !error && <Skeleton className="h-24 w-full" />}
        {error && (
          <p className="flex items-center gap-2 text-status-critical-foreground">
            <CloudOff className="size-4" aria-hidden /> Feed status unavailable:{" "}
            {error.message}
          </p>
        )}
        {feed && (
          <>
            {run === null ? (
              <p className="text-muted-foreground">
                No sync has run yet. Start the demo with{" "}
                <code className="rounded bg-muted px-1 text-xs">
                  python -m app.virtual_hospital.cli demo
                </code>
                .
              </p>
            ) : (
              <p
                className={cn(
                  "flex items-start gap-2",
                  failed
                    ? "text-status-critical-foreground"
                    : "text-foreground",
                )}
              >
                {failed ? (
                  <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
                ) : (
                  <CircleCheck
                    className="mt-0.5 size-4 shrink-0 text-status-ok-foreground"
                    aria-hidden
                  />
                )}
                <span>
                  Last poll {formatRelativeTime(run.started_at)}:{" "}
                  {failed
                    ? `failed (${run.error ?? "unknown error"})`
                    : "succeeded"}
                  {feed.last_successful_sync_at && failed && (
                    <>
                      {" "}
                      · last success{" "}
                      {formatRelativeTime(feed.last_successful_sync_at)}
                    </>
                  )}
                </span>
              </p>
            )}
            <dl className="grid grid-cols-3 gap-2 text-center">
              {(
                [
                  ["Patients", feed.patients],
                  ["Active stays", feed.active_stays],
                  ["Values stored", feed.observations],
                ] as const
              ).map(([label, value]) => (
                <div
                  key={label}
                  className="rounded-md border bg-background px-2 py-1.5"
                >
                  <dt className="text-[11px] text-muted-foreground">{label}</dt>
                  <dd className="tabular text-base font-semibold">{value}</dd>
                </div>
              ))}
            </dl>
            {feed.issues.length > 0 && (
              <div className="flex flex-col gap-1">
                <p className="text-xs font-medium text-muted-foreground">
                  Received but not stored as-is
                </p>
                <ul className="flex flex-col gap-1 text-xs">
                  {feed.issues.map((i) => (
                    <li
                      key={`${i.resource_type}-${i.outcome}-${i.reason}`}
                      className="flex items-baseline justify-between gap-2"
                    >
                      <span>
                        <span className="font-medium">
                          {OUTCOME_LABEL[i.outcome]}
                        </span>{" "}
                        · {REASON_LABEL[i.reason] ?? i.reason}{" "}
                        <span className="text-muted-foreground">
                          ({i.resource_type})
                        </span>
                      </span>
                      <span className="tabular text-muted-foreground">
                        ×{i.count}
                      </span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}
