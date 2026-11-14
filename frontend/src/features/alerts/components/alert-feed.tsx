"use client";

import { BellOff } from "lucide-react";
import { useMemo, useState } from "react";

import { EmptyState } from "@/components/shared/empty-state";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import type { AlertType } from "@/types/clinical";
import type { DashboardAlert } from "@/types/dashboard";

import { ALERT_CATEGORIES, ALERT_CATEGORY_META } from "../alert-category";
import { AlertItem } from "./alert-item";

type CategoryFilter = AlertType | "ALL";

const FILTER_LABELS = {
  ALL: "All categories",
  ...Object.fromEntries(
    ALERT_CATEGORIES.map((c) => [c, ALERT_CATEGORY_META[c].label]),
  ),
} as Record<CategoryFilter, string>;

/**
 * Open alerts as returned by the backend (already ordered by priority, then most
 * recent). The category filter only narrows the list; it never reorders it.
 */
export function AlertFeed({
  alerts,
  generatedAt,
}: {
  alerts: readonly DashboardAlert[];
  generatedAt: string;
}) {
  const [category, setCategory] = useState<CategoryFilter>("ALL");
  const visible = useMemo(
    () => alerts.filter((a) => category === "ALL" || a.alert_type === category),
    [alerts, category],
  );

  if (alerts.length === 0) {
    return (
      <EmptyState
        icon={BellOff}
        title="No open alerts"
        description="There are no NEW or acknowledged alerts in the database."
        className="border-t"
      />
    );
  }

  return (
    <div className="flex flex-col">
      <div className="flex items-center justify-between gap-2 border-b px-4 pb-3">
        <p className="text-xs text-muted-foreground" aria-live="polite">
          {visible.length} of {alerts.length} open
        </p>
        <Select
          value={category}
          onValueChange={(value) =>
            setCategory((value as CategoryFilter | null) ?? "ALL")
          }
          items={FILTER_LABELS}
        >
          <SelectTrigger
            size="sm"
            className="w-[200px]"
            aria-label="Filter alerts by category"
          >
            <SelectValue />
          </SelectTrigger>
          <SelectContent align="end">
            {(Object.keys(FILTER_LABELS) as CategoryFilter[]).map((value) => (
              <SelectItem key={value} value={value}>
                {FILTER_LABELS[value]}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {visible.length === 0 ? (
        <EmptyState icon={BellOff} title="No alerts in this category" />
      ) : (
        <ul className="divide-y" aria-label="Alert activity">
          {visible.map((alert) => (
            <AlertItem key={alert.id} alert={alert} generatedAt={generatedAt} />
          ))}
        </ul>
      )}
    </div>
  );
}
