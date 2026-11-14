"use client";

import { CloudOff } from "lucide-react";
import { useCallback, useMemo, useRef } from "react";

import { EmptyState } from "@/components/shared/empty-state";
import { Button } from "@/components/ui/button";
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { DataQualityPanel } from "@/features/data-quality/components/data-quality-panel";
import { LiveAlertsPanel } from "@/features/alerts/components/live-alerts-panel";
import { AskAssistantLink, assistantHref } from "@/features/assistant/components/ask-link";
import { RiskModelStatusCard } from "@/features/risk/components/risk-model-status-card";
import { LatestValuesPanel } from "@/features/replay/components/latest-values-panel";
import { NewObservationsFeed } from "@/features/replay/components/new-observations-feed";
import { usePolling } from "@/hooks/use-polling";
import { formatClockTime, formatElapsed } from "@/lib/format";
import { getLiveSnapshot } from "@/services/virtual-hospital";
import type { LiveSnapshot, VirtualStay } from "@/types/virtual-hospital";

const POLL_MS = 10_000;

/**
 * What MedSignal has *received* for one simulated stay, refreshed every 10 s. Each poll
 * passes the previous elapsed time as `since`, so values that arrived in between are
 * highlighted. Uses the same snapshot builder (availability, data quality) as replay.
 */
export function LiveStayPanel({ stay }: { stay: VirtualStay }) {
  const lastElapsed = useRef<number | null>(null);
  const fetcher = useCallback(
    async (signal: AbortSignal): Promise<LiveSnapshot> => {
      const snap = await getLiveSnapshot(
        stay.stay_id,
        lastElapsed.current,
        signal,
      );
      lastElapsed.current = snap.elapsed_seconds;
      return snap;
    },
    [stay.stay_id],
  );
  const live = usePolling(fetcher, POLL_MS);
  const snap = live.data;
  const freshIds = useMemo(
    () =>
      new Set(
        snap && snap.since_seconds !== null
          ? snap.new_observations.map((o) => o.id)
          : [],
      ),
    [snap],
  );

  if (!snap) {
    return live.status === "error" ? (
      <Card>
        <CardContent>
          <EmptyState
            icon={CloudOff}
            title="Could not load this stay"
            description={live.error.message}
          >
            <Button variant="outline" size="sm" onClick={live.refresh}>
              Retry
            </Button>
          </EmptyState>
        </CardContent>
      </Card>
    ) : (
      <Skeleton className="h-96 w-full" />
    );
  }

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader>
          <CardTitle className="flex flex-wrap items-baseline gap-x-2">
            {stay.patient_display_identifier}
            <span className="text-sm font-normal text-muted-foreground">
              {stay.stay_label} · {stay.unit_name}
            </span>
          </CardTitle>
          <CardDescription>
            {snap.is_active ? "In the virtual ICU for " : "Discharged after "}
            <span className="tabular">
              {formatElapsed(snap.elapsed_seconds)}
            </span>{" "}
            · {snap.available_observation_count} values received · as of{" "}
            {formatClockTime(snap.as_of)}
            {live.isFetching && " · refreshing…"}
          </CardDescription>
          <AskAssistantLink href={assistantHref.live(stay.stay_id)}>
            Ask the assistant about this bed
          </AskAssistantLink>
        </CardHeader>
        {live.status === "error" && (
          <CardContent>
            <p className="flex items-center gap-2 text-sm text-status-critical-foreground">
              <CloudOff className="size-4" aria-hidden />
              Refresh failed ({live.error.message}); showing the last received
              state.
              <Button variant="outline" size="sm" onClick={live.refresh}>
                Retry
              </Button>
            </p>
          </CardContent>
        )}
      </Card>

      <RiskModelStatusCard />

      <Card className="min-w-0">
        <CardHeader>
          <CardTitle>Data reliability</CardTitle>
          <CardDescription>
            Assessed from what MedSignal had received by{" "}
            {formatClockTime(snap.as_of)}. Not a clinical risk score.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <DataQualityPanel quality={snap.data_quality} />
        </CardContent>
      </Card>

      <Card className="min-w-0">
        <CardHeader>
          <CardTitle>Alerts</CardTitle>
          <CardDescription>
            Open alerts raised by the experimental rules for this simulated bed. Acknowledging
            never resolves an alert; it can be resolved once its condition has cleared.
          </CardDescription>
        </CardHeader>
        <CardContent>
          <LiveAlertsPanel stayId={stay.stay_id} />
        </CardContent>
      </Card>

      <Card className="min-w-0">
        <CardHeader>
          <CardTitle>Latest received values</CardTitle>
          <CardDescription>
            One row per measurement method; cuff and arterial pressures are
            never merged. Times are elapsed since admission (T+).
          </CardDescription>
        </CardHeader>
        <CardContent>
          <LatestValuesPanel
            latest={snap.latest}
            freshIds={freshIds}
            quality={snap.data_quality.measurements}
          />
        </CardContent>
      </Card>
      <Card className="min-w-0">
        <CardHeader>
          <CardTitle>Arrived since last refresh</CardTitle>
        </CardHeader>
        <CardContent>
          <NewObservationsFeed
            items={snap.new_observations}
            total={snap.new_observation_count}
            truncated={snap.new_observations_truncated}
            since={snap.since_seconds}
            until={snap.elapsed_seconds}
            idleMessage="Values received after this page was opened appear here (refreshed every 10 s)."
          />
        </CardContent>
      </Card>
    </div>
  );
}
