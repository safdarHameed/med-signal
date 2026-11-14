import type { LucideIcon } from "lucide-react";

import { Card } from "@/components/ui/card";
import { cn } from "@/lib/utils";

export type MetricTone = "brand" | "critical" | "warning" | "neutral";

const TONE_TILE: Record<MetricTone, string> = {
  brand: "bg-brand-navy/[0.06] text-brand-navy dark:bg-accent dark:text-accent-foreground",
  critical: "bg-status-critical-soft text-status-critical-foreground",
  warning: "bg-status-warning-soft text-status-warning-foreground",
  neutral: "bg-status-neutral-soft text-status-neutral-foreground",
};

const TONE_ACCENT: Record<MetricTone, string> = {
  brand: "bg-brand-navy dark:bg-brand-teal",
  critical: "bg-status-critical",
  warning: "bg-status-warning",
  neutral: "bg-status-neutral",
};

export function MetricCard({
  label,
  value,
  description,
  icon: Icon,
  tone = "brand",
}: {
  label: string;
  value: number | string;
  description: string;
  icon: LucideIcon;
  tone?: MetricTone;
}) {
  return (
    <Card className="relative gap-0 py-0 shadow-xs">
      <span className={cn("absolute inset-y-0 left-0 w-[3px]", TONE_ACCENT[tone])} aria-hidden />
      <div className="flex items-start justify-between gap-3 p-4 pl-5">
        <div className="flex min-w-0 flex-col gap-1">
          <p className="text-[13px] font-medium text-muted-foreground">{label}</p>
          <p className="tabular text-3xl font-semibold tracking-tight text-foreground">{value}</p>
        </div>
        <div
          className={cn("flex size-9 shrink-0 items-center justify-center rounded-md", TONE_TILE[tone])}
        >
          <Icon className="size-[18px]" aria-hidden />
        </div>
      </div>
      <p className="border-t bg-surface/60 px-5 py-2.5 text-xs text-muted-foreground">
        {description}
      </p>
    </Card>
  );
}
