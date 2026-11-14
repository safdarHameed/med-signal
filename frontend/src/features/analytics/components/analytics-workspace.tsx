"use client";

import {
  Activity,
  BellRing,
  CloudOff,
  Database,
  History,
  Hospital,
  RefreshCw,
  ScanSearch,
  ShieldCheck,
} from "lucide-react";
import { usePathname, useRouter, useSearchParams } from "next/navigation";
import { useCallback, useState } from "react";

import { EmptyState } from "@/components/shared/empty-state";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { MetricCard } from "@/features/overview/components/metric-card";
import { useAsyncResource } from "@/hooks/use-async-resource";
import { ApiError } from "@/lib/api-client";
import { cn } from "@/lib/utils";
import { getAnalytics, getAnalyticsSources } from "@/services/analytics";
import type {
  AnalyticsBundle,
  AnalyticsSource,
  AnalyticsWindow,
  SourceInventory,
} from "@/types/analytics";

import { formatCount, formatRate, formatShare, formatStayDays, windowLabel } from "../format";
import { AlertsSection } from "./alerts-section";
import { EvaluationSection } from "./evaluation-section";
import { OverviewSection } from "./overview-section";
import { QualitySection } from "./quality-section";

const SOURCES: AnalyticsSource[] = ["MIMIC_IV_DEMO", "VIRTUAL_HOSPITAL"];
const FALLBACK_WINDOWS: Record<AnalyticsSource, AnalyticsWindow[]> = {
  MIMIC_IV_DEMO: ["6h", "24h", "72h", "7d", "full"],
  VIRTUAL_HOSPITAL: ["1h", "6h", "24h", "72h", "7d"],
};
const DEFAULT_WINDOW: Record<AnalyticsSource, AnalyticsWindow> = {
  MIMIC_IV_DEMO: "full",
  VIRTUAL_HOSPITAL: "24h",
};
const toggleClass =
  "text-xs data-pressed:bg-brand-navy data-pressed:text-white dark:data-pressed:bg-primary dark:data-pressed:text-primary-foreground";

function describeError(error: Error): string {
  if (error instanceof ApiError) {
    if (error.code === "network_error") return "The MedSignal API could not be reached.";
    if (error.code === "timeout") return "The analysis did not finish in time.";
    return error.message;
  }
  return "An unexpected error occurred while loading analytics.";
}

// --- Controls -----------------------------------------------------------------------------

function Controls({
  source,
  window,
  windows,
  onChange,
}: {
  source: AnalyticsSource;
  window: AnalyticsWindow;
  windows: AnalyticsWindow[];
  onChange: (source: AnalyticsSource, window?: AnalyticsWindow) => void;
}) {
  const replay = source === "MIMIC_IV_DEMO";
  return (
    <div className="flex flex-col gap-3 rounded-lg border bg-card p-3 sm:flex-row sm:flex-wrap sm:items-center sm:gap-x-6">
      <div className="flex flex-col gap-1.5">
        <span className="text-[11px] font-medium text-muted-foreground">Source (analysed separately)</span>
        <ToggleGroup
          value={[source]}
          onValueChange={(v) => v[0] && v[0] !== source && onChange(v[0] as AnalyticsSource)}
          variant="outline"
          size="sm"
          aria-label="Data source"
          className="flex-wrap"
        >
          <ToggleGroupItem value="MIMIC_IV_DEMO" className={toggleClass}>
            <History className="size-3.5" aria-hidden /> MIMIC-IV Demo · replay
          </ToggleGroupItem>
          <ToggleGroupItem value="VIRTUAL_HOSPITAL" className={toggleClass}>
            <Hospital className="size-3.5" aria-hidden /> Virtual Hospital · simulated
          </ToggleGroupItem>
        </ToggleGroup>
      </div>
      <div className="flex flex-col gap-1.5">
        <span className="text-[11px] font-medium text-muted-foreground">
          {replay ? "Replay horizon (since each admission)" : "Time window (ending now)"}
        </span>
        <ToggleGroup
          value={[window]}
          onValueChange={(v) => v[0] && v[0] !== window && onChange(source, v[0] as AnalyticsWindow)}
          variant="outline"
          size="sm"
          aria-label={replay ? "Replay horizon" : "Time window"}
          className="flex-wrap"
        >
          {windows.map((w) => (
            <ToggleGroupItem key={w} value={w} className={toggleClass}>
              {windowLabel(w, replay)}
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
      </div>
    </div>
  );
}

function Disclaimer() {
  return (
    <div
      role="note"
      className="flex items-start gap-2.5 rounded-lg border border-brand-navy/25 bg-brand-navy/[0.04] px-4 py-3 text-sm dark:border-primary/40"
    >
      <ShieldCheck className="mt-0.5 size-4 shrink-0 text-brand-navy dark:text-primary" aria-hidden />
      <p>
        <span className="font-semibold">Descriptive system analytics, not clinical validation.</span>{" "}
        These figures describe what MedSignal received and how its data-quality checks and
        experimental alert rules behaved. They do not show that alerts are accurate, predict
        deterioration or improve outcomes. No clinical prediction model exists.
      </p>
    </div>
  );
}

function SourceStrip({ inventory }: { inventory: SourceInventory }) {
  return (
    <ul className="grid gap-2 sm:grid-cols-3" aria-label="Data sources (never combined)">
      {inventory.sources.map((s) => (
        <li
          key={s.source}
          className={cn(
            "flex flex-col gap-0.5 rounded-md border px-3 py-2 text-xs",
            s.analysed ? "bg-card" : "border-dashed bg-muted/30 text-muted-foreground",
          )}
        >
          <span className="flex items-center gap-1.5 font-medium text-foreground">
            {s.label}
            {s.simulated && (
              <span className="rounded border border-brand-teal/40 px-1 text-[9px] font-semibold tracking-wide">
                {s.analysed ? "SIMULATED" : "INVENTED"}
              </span>
            )}
          </span>
          <span className="tabular">
            {formatCount(s.patients)} patients · {formatCount(s.stays)} stays ·{" "}
            {formatCount(s.observations)} observations
          </span>
          {!s.analysed && <span>{s.description}</span>}
        </li>
      ))}
    </ul>
  );
}

function ScopeBar({
  data,
  refreshing,
  onRefresh,
}: {
  data: AnalyticsBundle;
  refreshing: boolean;
  onRefresh: () => void;
}) {
  const s = data.overview.scope;
  const computed = data.quality.scope.replay_analysis_computed_at;
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
      <span className="inline-flex items-center gap-1.5 font-medium text-foreground">
        {s.simulated ? <Hospital className="size-3.5" aria-hidden /> : <History className="size-3.5" aria-hidden />}
        {s.source_label}
      </span>
      {s.simulated && (
        <span className="rounded-full border border-brand-teal/40 px-2 py-0.5 text-[10px] font-semibold text-foreground">
          SIMULATED DATA
        </span>
      )}
      <span aria-hidden>·</span>
      <span>{s.description}</span>
      <span aria-hidden>·</span>
      <span>
        Snapshot as of <time dateTime={s.as_of}>{new Date(s.as_of).toLocaleString()}</time>
        {s.mode === "LIVE_WINDOW" ? " (window end; shared by every figure below)" : ""}
      </span>
      {computed && (
        <>
          <span aria-hidden>·</span>
          <span>
            Replay analysis computed{" "}
            <time dateTime={computed}>{new Date(computed).toLocaleString()}</time>, reused while
            the MIMIC data are unchanged
          </span>
        </>
      )}
      <Button
        variant="ghost"
        size="xs"
        className="ml-auto text-muted-foreground"
        onClick={onRefresh}
        disabled={refreshing}
        aria-label="Take a new analytics snapshot"
      >
        <RefreshCw className={cn(refreshing && "animate-spin")} />
        Refresh
      </Button>
    </div>
  );
}

function SummaryMetrics({ data }: { data: AnalyticsBundle }) {
  const { overview, quality, alerts } = data;
  const flagged = quality.overall
    .filter((s) => s.status === "WARNING" || s.status === "FAIL")
    .reduce((n, s) => n + s.count, 0);
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
      <MetricCard
        label="Observations"
        value={formatCount(overview.observations)}
        icon={Activity}
        description={`${formatRate(overview.observations_per_stay_day)} per stay-day · available in scope`}
      />
      <MetricCard
        label="Stays analysed"
        value={formatCount(overview.stays)}
        icon={Database}
        tone="neutral"
        description={`${formatCount(overview.patients)} patients · ${formatStayDays(overview.scope.exposure_stay_days)}`}
      />
      <MetricCard
        label="Stay-hours with quality findings"
        value={formatShare(quality.checkpoints ? flagged / quality.checkpoints : null)}
        icon={ScanSearch}
        tone="warning"
        description={`WARNING or FAIL at ${formatCount(flagged)} of ${formatCount(quality.checkpoints)} hourly checkpoints`}
      />
      <MetricCard
        label="Alerts per stay-day"
        value={formatRate(alerts.per_stay_day, 1)}
        icon={BellRing}
        tone="critical"
        description={`${formatCount(alerts.total)} alerts from experimental rules`}
      />
    </div>
  );
}

function LoadingState({ slow }: { slow: boolean }) {
  return (
    <div className="flex flex-col gap-6" aria-busy="true" aria-label="Loading analytics">
      {slow && (
        <p role="status" className="flex items-center gap-2 text-sm text-muted-foreground">
          <RefreshCw className="size-4 animate-spin" aria-hidden />
          Running the alert and data-quality engines over every MIMIC replay stay for the first
          time. This takes about half a minute; results are then cached until the data changes.
        </p>
      )}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {Array.from({ length: 4 }, (_, i) => (
          <Skeleton key={i} className="h-[118px] rounded-xl" />
        ))}
      </div>
      <div className="grid gap-6 xl:grid-cols-2">
        <Skeleton className="h-[520px] rounded-xl" />
        <Skeleton className="h-[520px] rounded-xl" />
      </div>
      <Skeleton className="h-[420px] rounded-xl" />
    </div>
  );
}

// --- Workspace ------------------------------------------------------------------------------

export function AnalyticsWorkspace() {
  const router = useRouter();
  const pathname = usePathname();
  const params = useSearchParams();
  const source: AnalyticsSource = SOURCES.includes(params.get("source") as AnalyticsSource)
    ? (params.get("source") as AnalyticsSource)
    : "MIMIC_IV_DEMO";

  // One snapshot = one server-issued instant (the inventory's generated_at), shared by all
  // four analytics requests. Changing source/window or pressing Refresh takes a new one.
  const [snapshot, setSnapshot] = useState(0);
  const inventory = useAsyncResource(`sources|${source}|${params.get("window")}|${snapshot}`, getAnalyticsSources);
  // Only a freshly loaded inventory provides the snapshot instant (no double fetch with the
  // previous selection's instant while a new one is on its way).
  const asOf = inventory.status === "success" ? inventory.data.generated_at : undefined;
  const item = inventory.data?.sources.find((s) => s.source === source);
  const windows = item?.windows.length ? item.windows : FALLBACK_WINDOWS[source];
  const requested = params.get("window") as AnalyticsWindow | null;
  const window = requested && windows.includes(requested) ? requested : DEFAULT_WINDOW[source];

  const fetcher = useCallback(
    (signal: AbortSignal) =>
      asOf ? getAnalytics(source, window, asOf, signal) : new Promise<never>(() => {}),
    [source, window, asOf],
  );
  const result = useAsyncResource(`${source}|${window}|${asOf ?? "pending"}`, fetcher);

  const onChange = (next: AnalyticsSource, nextWindow?: AnalyticsWindow) => {
    const q = new URLSearchParams(params.toString());
    q.set("source", next);
    q.set("window", nextWindow ?? DEFAULT_WINDOW[next]);
    router.replace(`${pathname}?${q.toString()}`, { scroll: false });
  };

  const data = result.data;
  const current =
    data && data.overview.scope.source === source && data.overview.scope.window === window;
  const updating = result.status === "loading" || (!!data && data.overview.scope.as_of !== asOf);
  const slow = source === "MIMIC_IV_DEMO" && item?.precomputed === false;

  return (
    <div className="flex flex-col gap-6">
      <Disclaimer />
      <Controls source={source} window={window} windows={windows} onChange={onChange} />
      {inventory.data && <SourceStrip inventory={inventory.data} />}

      {inventory.status === "error" && !asOf && (
        <Card>
          <CardContent>
            <EmptyState
              icon={CloudOff}
              title="Analytics are unavailable"
              description={`${describeError(inventory.error)} No figures are shown rather than placeholder values.`}
            >
              <Button onClick={inventory.retry} size="sm" className="mt-1">
                <RefreshCw /> Retry
              </Button>
            </EmptyState>
          </CardContent>
        </Card>
      )}

      {result.status === "error" && (
        <Card>
          <CardContent>
            <EmptyState
              icon={CloudOff}
              title="Analytics are unavailable"
              description={`${describeError(result.error)} No figures are shown rather than placeholder values.`}
            >
              <Button onClick={result.retry} size="sm" className="mt-1">
                <RefreshCw /> Retry
              </Button>
            </EmptyState>
          </CardContent>
        </Card>
      )}

      {inventory.status !== "error" && result.status === "loading" && !current && (
        <LoadingState slow={slow} />
      )}

      {data && current && (
        <div
          className={cn("flex flex-col gap-6 transition-opacity", updating && "opacity-60")}
          data-source={data.overview.scope.source}
          data-window={data.overview.scope.window}
          data-as-of={data.overview.scope.as_of}
        >
          <ScopeBar
            data={data}
            refreshing={updating}
            onRefresh={() => setSnapshot((n) => n + 1)}
          />
          {data.overview.scope.stays_included === 0 ? (
            <Card>
              <CardContent>
                <EmptyState
                  icon={Database}
                  title="No stays in this scope"
                  description={
                    source === "VIRTUAL_HOSPITAL"
                      ? "No Virtual Hospital stay overlaps this window. Start the simulation (python -m app.virtual_hospital.cli demo) or choose a longer window."
                      : "No completed MIMIC-IV Demo stays are loaded. Run the ingestion first (see docs/INGESTION_GUIDE.md)."
                  }
                />
              </CardContent>
            </Card>
          ) : (
            <>
              <SummaryMetrics data={data} />
              <div className="grid items-start gap-6 xl:grid-cols-2">
                <OverviewSection data={data.overview} />
                <QualitySection data={data.quality} />
              </div>
              <AlertsSection data={data.alerts} />
            </>
          )}
          <EvaluationSection data={data.evaluation} />
        </div>
      )}
    </div>
  );
}
