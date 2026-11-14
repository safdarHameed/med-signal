"use client";

import {
  BellRing,
  CloudOff,
  DatabaseZap,
  Info,
  CircleSlash,
  RefreshCw,
  ScanSearch,
  TriangleAlert,
  Users,
} from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { EmptyState } from "@/components/shared/empty-state";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { AlertFeed } from "@/features/alerts/components/alert-feed";
import { RiskModelStatusCard } from "@/features/risk/components/risk-model-status-card";
import { usePolling } from "@/hooks/use-polling";
import { ApiError } from "@/lib/api-client";
import { env } from "@/lib/env";
import { formatClockTime } from "@/lib/format";
import { cn } from "@/lib/utils";
import { getDashboardOverview } from "@/services/dashboard";
import type { DashboardOverview } from "@/types/dashboard";

import { PatientTable } from "../../patients/components/patient-table";
import { AlertActivityChart } from "./alert-activity-chart";
import { MetricCard } from "./metric-card";
import {
  ChartCardSkeleton,
  FeedSkeleton,
  MetricCardsSkeleton,
  TableSkeleton,
} from "./overview-skeleton";
import { TrendChart } from "./trend-chart";

const REFRESH_INTERVAL_MS = 60_000;
const SEED_COMMAND = "python -m app.devtools.seed";

// --- Layout (shared by loading and loaded states so nothing shifts) ----------------------

function OverviewLayout({
  metrics,
  table,
  feed,
  alertChart,
  riskChart,
}: Record<"metrics" | "table" | "feed" | "alertChart" | "riskChart", ReactNode>) {
  return (
    <>
      {metrics}
      <div className="grid items-start gap-6 xl:grid-cols-3">
        <Card className="min-w-0 xl:col-span-2">
          <CardHeader>
            <CardTitle>Patient Monitoring</CardTitle>
            <CardDescription>
              Latest available observations for seeded demo patients with an active ICU stay.
            </CardDescription>
          </CardHeader>
          <CardContent className="px-0">{table}</CardContent>
        </Card>
        <Card className="min-w-0">
          <CardHeader>
            <CardTitle>Alert Activity</CardTitle>
            <CardDescription>Open alerts, by priority and then most recent.</CardDescription>
          </CardHeader>
          <CardContent className="px-0">{feed}</CardContent>
        </Card>
      </div>
      <section aria-labelledby="trends-heading" className="flex flex-col gap-3">
        <h2 id="trends-heading" className="text-sm font-semibold text-foreground">
          Monitoring Trends
        </h2>
        <div className="grid gap-6 lg:grid-cols-5">
          {alertChart}
          {riskChart}
        </div>
      </section>
    </>
  );
}

function LoadingOverview() {
  return (
    <div className="flex flex-col gap-6" aria-busy="true" aria-label="Loading dashboard">
      <OverviewLayout
        metrics={<MetricCardsSkeleton />}
        table={<TableSkeleton />}
        feed={<FeedSkeleton />}
        alertChart={<ChartCardSkeleton className="min-w-0 lg:col-span-3" />}
        riskChart={<ChartCardSkeleton className="min-w-0 lg:col-span-2" height={200} />}
      />
    </div>
  );
}

// --- Error & empty states --------------------------------------------------------------

function describeError(error: Error): string {
  if (error instanceof ApiError) {
    if (error.code === "network_error") return "The MedSignal API could not be reached.";
    if (error.code === "timeout") return "The MedSignal API did not respond in time.";
    if (error.code === "invalid_response") return error.message;
    return `The API returned an error${error.status ? ` (HTTP ${error.status})` : ""}: ${error.message}`;
  }
  return "An unexpected error occurred while loading the dashboard.";
}

function ConnectionError({
  error,
  onRetry,
  retrying,
}: {
  error: Error;
  onRetry: () => void;
  retrying: boolean;
}) {
  return (
    <Card>
      <CardContent>
        <EmptyState
          icon={CloudOff}
          title="Dashboard data is unavailable"
          description={
            <>
              {describeError(error)} No data is shown rather than placeholder values. Expected at{" "}
              <code className="font-mono text-xs">{env.apiBaseUrl}</code>.
            </>
          }
        >
          <Button onClick={onRetry} disabled={retrying} size="sm" className="mt-1">
            <RefreshCw className={cn(retrying && "animate-spin")} />
            {retrying ? "Retrying…" : "Retry"}
          </Button>
        </EmptyState>
      </CardContent>
    </Card>
  );
}

function NoRecordsNotice() {
  return (
    <div
      role="status"
      className="flex flex-col gap-1 rounded-lg border border-dashed bg-background px-4 py-3 text-sm sm:flex-row sm:items-center sm:gap-3"
    >
      <DatabaseZap className="size-4 shrink-0 text-muted-foreground" aria-hidden />
      <p className="text-muted-foreground">
        <span className="font-medium text-foreground">No demonstration records available.</span>{" "}
        The database is connected but contains no monitored patients or alerts. In development, run{" "}
        <code className="rounded bg-muted px-1 py-0.5 font-mono text-xs">{SEED_COMMAND}</code> in
        the backend to create synthetic data.
      </p>
    </div>
  );
}

function SeedDataNotice() {
  return (
    <div
      role="note"
      className="flex flex-col gap-1 rounded-lg border border-dashed bg-background px-4 py-3 text-sm sm:flex-row sm:items-center sm:gap-3"
    >
      <Info className="size-4 shrink-0 text-muted-foreground" aria-hidden />
      <p className="text-muted-foreground">
        <span className="font-medium text-foreground">
          This overview shows invented seed records (SYNTHETIC_DEMO)
        </span>{" "}
        that demonstrate the monitoring layout. Historical MIMIC-IV Demo stays are in{" "}
        <Link href="/replay" className="font-medium text-brand-teal hover:underline">
          Replay
        </Link>
        ; the simulated live feed is in{" "}
        <Link href="/virtual-hospital" className="font-medium text-brand-teal hover:underline">
          Virtual Hospital
        </Link>
        ; per-source figures are in{" "}
        <Link href="/analytics" className="font-medium text-brand-teal hover:underline">
          Analytics
        </Link>
        .
      </p>
    </div>
  );
}

function SnapshotBar({
  data,
  stale,
  error,
  fetching,
  onRefresh,
}: {
  data: DashboardOverview;
  stale: boolean;
  error: Error | undefined;
  fetching: boolean;
  onRefresh: () => void;
}) {
  const sources = data.data_sources.length ? data.data_sources.join(", ") : "none";
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
      <span>
        Updated <time dateTime={data.generated_at}>{formatClockTime(data.generated_at)}</time>
      </span>
      <span aria-hidden>·</span>
      <span>
        Data source: <span className="font-medium text-foreground">{sources}</span>
      </span>
      {stale && error && (
        <span className="inline-flex items-center gap-1 text-status-warning-foreground" role="alert">
          <TriangleAlert className="size-3.5" aria-hidden />
          Refresh failed. Showing the last successful snapshot. {describeError(error)}
        </span>
      )}
      <Button
        variant="ghost"
        size="xs"
        className="ml-auto text-muted-foreground"
        onClick={onRefresh}
        disabled={fetching}
        aria-label="Refresh dashboard data"
      >
        <RefreshCw className={cn(fetching && "animate-spin")} />
        Refresh
      </Button>
    </div>
  );
}

// --- Main ------------------------------------------------------------------------------

export function OverviewDashboard() {
  const { status, data, error, isFetching, refresh } = usePolling(
    getDashboardOverview,
    REFRESH_INTERVAL_MS,
  );

  if (!data) {
    if (status === "error") {
      return <ConnectionError error={error} onRetry={refresh} retrying={isFetching} />;
    }
    return <LoadingOverview />;
  }

  const { metrics } = data;
  const isEmpty =
    metrics.monitored_patients === 0 &&
    data.recent_alerts.length === 0 &&
    data.alert_trends.every((p) => p.total === 0);

  return (
    <div className="flex flex-col gap-6">
      <SnapshotBar
        data={data}
        stale={status === "error"}
        error={error}
        fetching={isFetching}
        onRefresh={refresh}
      />
      {isEmpty && <NoRecordsNotice />}
      <SeedDataNotice />
      <OverviewLayout
        metrics={
          <section aria-label="Key metrics" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <MetricCard
              label="Monitored Patients"
              value={metrics.monitored_patients}
              description="Patients with an active ICU stay"
              icon={Users}
              tone="brand"
            />
            <MetricCard
              label="Clinical Prediction Model"
              value="Not available"
              description="No validated model; no risk scores are shown"
              icon={CircleSlash}
              tone="neutral"
            />
            <MetricCard
              label="Alerts Requiring Review"
              value={metrics.alerts_requiring_review}
              description="Alerts in NEW status"
              icon={BellRing}
              tone="warning"
            />
            <MetricCard
              label="Data Verification Needed"
              value={metrics.data_verification_needed}
              description="Latest data quality stale, incomplete or unverified"
              icon={ScanSearch}
              tone="neutral"
            />
          </section>
        }
        table={<PatientTable patients={data.patients} generatedAt={data.generated_at} />}
        feed={<AlertFeed alerts={data.recent_alerts} generatedAt={data.generated_at} />}
        alertChart={
          <TrendChart
            className="min-w-0 lg:col-span-3"
            title={`Alert activity, last ${data.alert_trend_days} days`}
            description="Alerts triggered per UTC day, by category"
            footnote="Counted from stored alert records. Demonstration data is synthetic."
          >
            <AlertActivityChart data={data.alert_trends} />
          </TrendChart>
        }
        riskChart={
          <div className="min-w-0 lg:col-span-2">
            <RiskModelStatusCard />
          </div>
        }
      />
    </div>
  );
}
