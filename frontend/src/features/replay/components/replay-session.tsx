"use client";

import { CloudOff, Info } from "lucide-react";

import { EmptyState } from "@/components/shared/empty-state";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { DataQualityPanel } from "@/features/data-quality/components/data-quality-panel";
import { ReplayAlertsPanel } from "@/features/alerts/components/replay-alerts-panel";
import { AskAssistantLink, assistantHref } from "@/features/assistant/components/ask-link";
import { RiskModelStatusCard } from "@/features/risk/components/risk-model-status-card";
import { useAsyncResource } from "@/hooks/use-async-resource";
import { formatElapsed } from "@/lib/format";
import { getReplayMetadata } from "@/services/replay";
import type { ReplayMetadata } from "@/types/replay";

import { SOURCE_LABEL } from "../labels";
import { useReplayPlayback } from "../use-replay-playback";
import { LatestValuesPanel } from "./latest-values-panel";
import { NewObservationsFeed } from "./new-observations-feed";
import { ReplayBanner } from "./replay-banner";
import { ReplayControls } from "./replay-controls";
import { TreatmentPanel } from "./treatment-panel";

function SessionSkeleton() {
  return (
    <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading replay">
      <Skeleton className="h-10 w-full" />
      <Skeleton className="h-28 w-full" />
      <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
        {Array.from({ length: 6 }, (_, i) => (
          <Skeleton key={i} className="h-28" />
        ))}
      </div>
    </div>
  );
}

function OutOfStayNote({ metadata }: { metadata: ReplayMetadata }) {
  const o = metadata.out_of_stay;
  const before = o.observations_charted_before_admission;
  const after = o.observations_available_after_discharge;
  if (!before && !after && !o.treatments_available_after_discharge) return null;
  return (
    <p className="flex items-start gap-2 text-xs text-muted-foreground">
      <Info className="mt-px size-3.5 shrink-0" aria-hidden />
      <span>
        {before > 0 && `${before} observation${before === 1 ? " was" : "s were"} charted before ICU admission (shown once available, marked "before admission"). `}
        {after > 0 && `${after} observation${after === 1 ? "" : "s"} only became available after discharge and ${after === 1 ? "is" : "are"} outside this replay. `}
        {o.treatments_available_after_discharge > 0 &&
          `${o.treatments_available_after_discharge} infusion segment(s) became available after discharge.`}
      </span>
    </p>
  );
}

function Player({ metadata, initialElapsed }: { metadata: ReplayMetadata; initialElapsed: number }) {
  const playback = useReplayPlayback(
    metadata.stay_id,
    metadata.duration_seconds,
    Math.min(Math.max(initialElapsed, 0), metadata.duration_seconds),
  );
  const snapshot = playback.snapshot;

  return (
    <div className="flex flex-col gap-4">
      <Card>
        <CardHeader>
          <CardTitle className="flex flex-wrap items-baseline gap-x-2">
            {metadata.stay_label}
            <span className="text-sm font-normal text-muted-foreground">{metadata.unit_name}</span>
          </CardTitle>
          <CardDescription>
            {metadata.observation_count.toLocaleString()} observations ·{" "}
            {metadata.treatment_segment_count} infusion segments
            {metadata.medications.length > 0 && ` (${metadata.medications.join(", ")})`}
          </CardDescription>
          <AskAssistantLink href={assistantHref.replay(metadata.stay_id, playback.elapsed)}>
            Ask the assistant about this moment
          </AskAssistantLink>
        </CardHeader>
        <CardContent className="flex flex-col gap-3">
          <ReplayControls
            metadata={metadata}
            elapsed={playback.elapsed}
            playing={playback.playing}
            speed={playback.speed}
            busy={playback.status === "loading"}
            onPlay={playback.play}
            onPause={playback.pause}
            onRestart={playback.restart}
            onSpeed={playback.setSpeed}
            onSeek={playback.seek}
          />
          <OutOfStayNote metadata={metadata} />
          {playback.status === "error" && (
            <div role="alert" className="flex flex-wrap items-center gap-2 rounded-md border border-destructive/30 bg-destructive/5 px-3 py-2 text-sm">
              <CloudOff className="size-4 text-destructive" aria-hidden />
              <span className="text-destructive">
                Replay paused: {playback.error?.message ?? "the snapshot could not be loaded."}
              </span>
              <Button size="xs" variant="outline" className="ml-auto" onClick={playback.retry}>
                Retry
              </Button>
            </div>
          )}
          {snapshot?.is_end && (
            <p className="text-xs font-medium text-muted-foreground">
              End of ICU stay reached (discharge). Playback stopped.
            </p>
          )}
        </CardContent>
      </Card>

      {!snapshot ? (
        playback.status === "error" ? null : <SessionSkeleton />
      ) : (
        <div className="flex flex-col gap-4">
          <RiskModelStatusCard />
          <Card className="min-w-0">
            <CardHeader>
              <CardTitle>Data reliability</CardTitle>
              <CardDescription>
                Quality of the recorded data available at {formatElapsed(snapshot.elapsed_seconds)}.
                This is separate from clinical risk.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <DataQualityPanel quality={snapshot.data_quality} />
            </CardContent>
          </Card>
          <Card className="min-w-0">
            <CardHeader>
              <CardTitle>Alerts at {formatElapsed(snapshot.elapsed_seconds)}</CardTitle>
              <CardDescription>
                What the experimental alert rules would have shown, using only data available by
                then. Software review prompts, not diagnoses or triage.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <ReplayAlertsPanel
                alerts={snapshot.alerts}
                askHref={(episode) =>
                  assistantHref.replay(metadata.stay_id, snapshot.elapsed_seconds, episode)
                }
              />
            </CardContent>
          </Card>
          <Card className="min-w-0">
            <CardHeader>
              <CardTitle>Latest available values</CardTitle>
              <CardDescription>
                {snapshot.available_observation_count.toLocaleString()} observations available by
                this time. Values from different measurement methods are shown separately.
              </CardDescription>
            </CardHeader>
            <CardContent>
              <LatestValuesPanel
                latest={snapshot.latest}
                freshIds={playback.freshIds}
                quality={snapshot.data_quality.measurements}
              />
            </CardContent>
          </Card>
          <div className="grid items-start gap-4 lg:grid-cols-2">
            <Card className="min-w-0">
              <CardHeader>
                <CardTitle>New this step</CardTitle>
              </CardHeader>
              <CardContent>
                <NewObservationsFeed
                  items={snapshot.new_observations}
                  total={snapshot.new_observation_count}
                  truncated={snapshot.new_observations_truncated}
                  since={snapshot.since_seconds}
                  until={snapshot.elapsed_seconds}
                />
              </CardContent>
            </Card>
            <Card className="min-w-0">
              <CardHeader>
                <CardTitle>Infusions</CardTitle>
                <CardDescription>Vasopressor rate segments as recorded.</CardDescription>
              </CardHeader>
              <CardContent>
                <TreatmentPanel treatments={snapshot.treatments} />
              </CardContent>
            </Card>
          </div>
        </div>
      )}
    </div>
  );
}

export function ReplaySession({
  stayId,
  initialElapsed = 0,
}: {
  stayId: string;
  initialElapsed?: number;
}) {
  const metadata = useAsyncResource(stayId, (signal) => getReplayMetadata(stayId, signal));
  return (
    <div className="flex flex-col gap-4">
      <ReplayBanner
        source={metadata.data ? SOURCE_LABEL[metadata.data.source_dataset] : undefined}
      />
      {metadata.status === "error" && !metadata.data ? (
        <Card>
          <CardContent>
            <EmptyState
              icon={CloudOff}
              title="Replay could not be loaded"
              description={metadata.error.message}
            >
              <Button size="sm" onClick={metadata.retry}>
                Retry
              </Button>
            </EmptyState>
          </CardContent>
        </Card>
      ) : !metadata.data || metadata.data.stay_id !== stayId ? (
        <SessionSkeleton />
      ) : (
        <Player
          key={metadata.data.stay_id}
          metadata={metadata.data}
          initialElapsed={initialElapsed}
        />
      )}
    </div>
  );
}
