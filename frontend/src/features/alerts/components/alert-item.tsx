import Link from "next/link";
import { CheckCheck } from "lucide-react";

import { formatRelativeTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { DashboardAlert } from "@/types/dashboard";

import { ALERT_CATEGORY_META } from "../alert-category";

const PRIORITY_LABEL: Record<DashboardAlert["priority"], string> = {
  CRITICAL: "Critical",
  HIGH: "High",
  MEDIUM: "Medium",
  LOW: "Low",
};

export function AlertItem({
  alert,
  generatedAt,
}: {
  alert: DashboardAlert;
  generatedAt: string;
}) {
  const meta = ALERT_CATEGORY_META[alert.alert_type];
  const urgent = meta.kind === "clinical";

  return (
    <li
      className={cn(
        "relative flex gap-3 px-4 py-3.5",
        urgent && "bg-status-critical-soft/40",
      )}
    >
      {urgent && (
        <span
          className="absolute inset-y-0 left-0 w-[3px] bg-status-critical"
          aria-hidden
        />
      )}
      <div
        className={cn(
          "flex size-8 shrink-0 items-center justify-center rounded-md",
          meta.tileClass,
        )}
      >
        <meta.icon className="size-4" aria-hidden />
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex items-start justify-between gap-2">
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <span
              className={cn(
                "inline-flex h-5 items-center rounded border px-1.5 text-[11px] font-semibold",
                meta.badgeClass,
              )}
            >
              {meta.label}
            </span>
            <span className="tabular text-sm font-medium text-foreground">
              {alert.patient_display_identifier}
            </span>
          </div>
          <time
            dateTime={alert.triggered_at}
            title={new Date(alert.triggered_at).toLocaleString()}
            className="shrink-0 pt-px text-xs whitespace-nowrap text-muted-foreground"
          >
            <span className="sr-only">Triggered </span>
            {formatRelativeTime(alert.triggered_at, generatedAt)}
          </time>
        </div>
        <p className="text-sm font-medium leading-snug text-foreground">
          {alert.title}
        </p>
        <p className="text-sm leading-snug text-muted-foreground">
          {alert.description}
        </p>
        <div className="flex flex-wrap items-center gap-2 pt-0.5 text-xs">
          <span className="text-muted-foreground">
            Priority:{" "}
            <span className="font-medium text-foreground">
              {PRIORITY_LABEL[alert.priority]}
            </span>
          </span>
          {alert.status === "ACKNOWLEDGED" && (
            <span className="inline-flex items-center gap-1 rounded bg-muted px-1.5 py-px text-[11px] font-medium text-muted-foreground">
              <CheckCheck className="size-3" aria-hidden /> Acknowledged
            </span>
          )}
          <span className="ml-auto flex items-center gap-2">
            <Link
              href={`/alerts?alert=${encodeURIComponent(alert.id)}`}
              className="font-medium text-brand-teal hover:underline"
              aria-label={`Review alert for ${alert.patient_display_identifier}`}
            >
              Review
            </Link>
          </span>
        </div>
      </div>
    </li>
  );
}
