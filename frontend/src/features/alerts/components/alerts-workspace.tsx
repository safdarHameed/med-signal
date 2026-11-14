"use client";

import { BellOff, CloudOff, Hospital } from "lucide-react";
import { useRouter, useSearchParams } from "next/navigation";
import { useCallback, useMemo, useState } from "react";

import { EmptyState } from "@/components/shared/empty-state";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useAsyncResource } from "@/hooks/use-async-resource";
import { formatRelativeTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import {
  acknowledgeAlert,
  getAlert,
  listAlerts,
  resolveAlert,
} from "@/services/alerts";
import type { Alert } from "@/types/api";
import type {
  AlertCategory,
  AlertPriority,
  AlertStatus,
  SourceDataset,
} from "@/types/clinical";

import { CATEGORY_META, PRIORITY_META, STATUS_META } from "../engine-meta";
import { AlertDetailPanel } from "./alert-detail-panel";

type CategoryFilter = "ALL" | AlertCategory;
type StatusFilter = "OPEN" | "RESOLVED" | "ALL";
type SourceFilter = "ALL" | SourceDataset;
type PriorityFilter = "ALL" | AlertPriority;

const STATUS: Record<StatusFilter, AlertStatus[] | undefined> = {
  OPEN: ["NEW", "ACKNOWLEDGED"],
  RESOLVED: ["RESOLVED", "DISMISSED"],
  ALL: undefined,
};
const PAGE_SIZE = 25;
const toggleClass =
  "text-xs data-pressed:bg-brand-navy data-pressed:text-white dark:data-pressed:bg-primary dark:data-pressed:text-primary-foreground";

function Filter<T extends string>({
  label,
  value,
  options,
  onChange,
}: {
  label: string;
  value: T;
  options: readonly (readonly [T, string])[];
  onChange: (v: T) => void;
}) {
  return (
    <div className="flex flex-col gap-1">
      <span className="text-[11px] font-medium text-muted-foreground">
        {label}
      </span>
      <ToggleGroup
        value={[value]}
        onValueChange={(v) => v[0] && onChange(v[0] as T)}
        variant="outline"
        size="sm"
        aria-label={label}
      >
        {options.map(([v, text]) => (
          <ToggleGroupItem key={v} value={v} className={toggleClass}>
            {text}
          </ToggleGroupItem>
        ))}
      </ToggleGroup>
    </div>
  );
}

function AlertRow({
  alert,
  selected,
  onSelect,
}: {
  alert: Alert;
  selected: boolean;
  onSelect: () => void;
}) {
  const cat = alert.category ? CATEGORY_META[alert.category] : null;
  const Icon = cat?.icon;
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={selected}
      className={cn(
        "flex w-full flex-col gap-1 rounded-md border bg-background px-3 py-2 text-left transition-colors hover:bg-surface",
        cat?.accent,
        selected && "ring-2 ring-brand-teal/60",
      )}
    >
      <span className="flex items-center gap-2 text-xs text-muted-foreground">
        {Icon && <Icon className="size-3.5" aria-hidden />}
        <span>{cat?.short ?? "Legacy"}</span>
        <span className="inline-flex items-center gap-1">
          <span
            className={cn(
              "size-1.5 rounded-full",
              PRIORITY_META[alert.priority].dot,
            )}
            aria-hidden
          />
          {PRIORITY_META[alert.priority].label.replace(" review priority", "")}
        </span>
        <span
          className={cn(
            "rounded px-1 py-px text-[10px] font-medium",
            STATUS_META[alert.status].className,
          )}
        >
          {STATUS_META[alert.status].label}
        </span>
        {alert.simulated && (
          <span className="inline-flex items-center gap-0.5 rounded border border-brand-teal/40 px-1 py-px text-[10px] font-semibold">
            <Hospital className="size-3" aria-hidden /> SIMULATED
          </span>
        )}
        <span className="ml-auto tabular">
          {formatRelativeTime(alert.triggered_at)}
        </span>
      </span>
      <span className="text-sm font-medium text-foreground">
        {alert.patient_display_identifier} · {alert.title}
      </span>
    </button>
  );
}

/** Alert queue with filters and an explanation panel. */
export function AlertsWorkspace() {
  const router = useRouter();
  const params = useSearchParams();
  const selectedId = params.get("alert");
  const [category, setCategory] = useState<CategoryFilter>("ALL");
  const [status, setStatus] = useState<StatusFilter>("OPEN");
  const [source, setSource] = useState<SourceFilter>("ALL");
  const [priority, setPriority] = useState<PriorityFilter>("ALL");
  const [page, setPage] = useState(1);
  const [version, setVersion] = useState(0);

  const query = useMemo(
    () => ({
      page,
      page_size: PAGE_SIZE,
      category: category === "ALL" ? undefined : [category],
      status: STATUS[status],
      source_dataset: source === "ALL" ? undefined : [source],
      priority: priority === "ALL" ? undefined : [priority],
    }),
    [page, category, status, source, priority],
  );
  const list = useAsyncResource(
    `alerts:${JSON.stringify(query)}:${version}`,
    (signal) => listAlerts(query, signal),
  );
  const detail = useAsyncResource(`alert:${selectedId}:${version}`, (signal) =>
    selectedId ? getAlert(selectedId, signal) : Promise.resolve(undefined),
  );

  const select = useCallback(
    (id: string) =>
      router.replace(`/alerts?alert=${encodeURIComponent(id)}`, {
        scroll: false,
      }),
    [router],
  );
  const onAction = async (action: "acknowledge" | "resolve", note: string) => {
    if (!selectedId) return;
    await (action === "acknowledge"
      ? acknowledgeAlert(selectedId, note)
      : resolveAlert(selectedId, note));
    setVersion((v) => v + 1);
  };
  const reset =
    <T,>(set: (v: T) => void) =>
    (v: T) => {
      set(v);
      setPage(1);
    };
  const data = list.data;

  return (
    <div className="flex flex-col gap-4">
      <p className="rounded-md border border-dashed bg-surface px-3 py-2 text-xs text-muted-foreground">
        Alerts are experimental, rule-based software review prompts. They are
        not diagnoses or clinical triage, and no prediction model is used.
        Clinical observation alerts and data verification alerts are separate.
        Historical MIMIC replay alerts are reconstructed in the Replay view and
        are not listed here.
      </p>
      <div className="flex flex-wrap gap-4">
        <Filter
          label="Category"
          value={category}
          onChange={reset(setCategory)}
          options={
            [
              ["ALL", "All"],
              ["CLINICAL_OBSERVATION", "Clinical"],
              ["DATA_VERIFICATION", "Data verification"],
            ] as const
          }
        />
        <Filter
          label="Status"
          value={status}
          onChange={reset(setStatus)}
          options={
            [
              ["OPEN", "Open"],
              ["RESOLVED", "Closed"],
              ["ALL", "All"],
            ] as const
          }
        />
        <Filter
          label="Review priority"
          value={priority}
          onChange={reset(setPriority)}
          options={
            [
              ["ALL", "All"],
              ["HIGH", "High"],
              ["MEDIUM", "Moderate"],
              ["LOW", "Low"],
            ] as const
          }
        />
        <Filter
          label="Source"
          value={source}
          onChange={reset(setSource)}
          options={
            [
              ["ALL", "All"],
              ["SYNTHETIC_DEMO", "Synthetic demo"],
              ["VIRTUAL_HOSPITAL", "Virtual Hospital"],
            ] as const
          }
        />
      </div>
      <div className="grid gap-4 lg:grid-cols-[minmax(0,26rem)_minmax(0,1fr)]">
        <Card className="min-w-0">
          <CardContent className="flex flex-col gap-2">
            {list.status === "loading" && !data && (
              <Skeleton className="h-64 w-full" />
            )}
            {list.status === "error" && !data && (
              <EmptyState
                icon={CloudOff}
                title="Could not load alerts"
                description={list.error.message}
              >
                <Button variant="outline" size="sm" onClick={list.retry}>
                  Retry
                </Button>
              </EmptyState>
            )}
            {data && data.items.length === 0 && (
              <EmptyState
                icon={BellOff}
                title="No alerts match these filters"
                className="py-8"
              />
            )}
            <ul className="flex flex-col gap-2" aria-label="Alerts">
              {data?.items.map((a) => (
                <li key={a.id}>
                  <AlertRow
                    alert={a}
                    selected={a.id === selectedId}
                    onSelect={() => select(a.id)}
                  />
                </li>
              ))}
            </ul>
            {data && data.total > PAGE_SIZE && (
              <div className="flex items-center justify-between pt-1 text-xs text-muted-foreground">
                <span>
                  {(page - 1) * PAGE_SIZE + 1}–
                  {Math.min(page * PAGE_SIZE, data.total)} of {data.total}
                </span>
                <span className="flex gap-1">
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={page <= 1}
                    onClick={() => setPage(page - 1)}
                  >
                    Previous
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    disabled={page * PAGE_SIZE >= data.total}
                    onClick={() => setPage(page + 1)}
                  >
                    Next
                  </Button>
                </span>
              </div>
            )}
          </CardContent>
        </Card>
        <div className="min-w-0">
          <AlertDetailPanel
            alert={detail.data}
            loading={detail.status === "loading" && !!selectedId}
            error={detail.error}
            onAction={onAction}
          />
        </div>
      </div>
    </div>
  );
}
