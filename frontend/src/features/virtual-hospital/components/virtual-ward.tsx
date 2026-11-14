"use client";

import { BedDouble, CloudOff, Hospital } from "lucide-react";
import { useSearchParams } from "next/navigation";
import { useCallback, useState } from "react";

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
import { usePolling } from "@/hooks/use-polling";
import { formatDuration, formatElapsed } from "@/lib/format";
import { cn } from "@/lib/utils";
import {
  getVirtualHospitalFeed,
  listVirtualStays,
} from "@/services/virtual-hospital";
import type { VirtualStay } from "@/types/virtual-hospital";

import { FeedStatusCard } from "./feed-status-card";
import { LiveStayPanel } from "./live-stay-panel";
import { VirtualHospitalBanner } from "./virtual-hospital-banner";

const POLL_MS = 10_000;

function BedButton({
  stay,
  selected,
  onSelect,
}: {
  stay: VirtualStay;
  selected: boolean;
  onSelect: () => void;
}) {
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={selected}
      className={cn(
        "flex w-full flex-col gap-0.5 rounded-lg border px-3 py-2 text-left transition-colors",
        selected
          ? "border-brand-teal bg-brand-teal-soft"
          : "bg-background hover:bg-surface",
      )}
    >
      <span className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-1.5 text-sm font-semibold text-foreground">
          <BedDouble className="size-4 text-muted-foreground" aria-hidden />
          {stay.patient_display_identifier}
        </span>
        <span
          className={cn(
            "rounded px-1.5 py-px text-[10px] font-semibold uppercase",
            stay.is_active
              ? "bg-status-ok-soft text-status-ok-foreground"
              : "bg-status-neutral-soft text-status-neutral-foreground",
          )}
        >
          {stay.is_active ? "Active" : "Discharged"}
        </span>
      </span>
      <span className="tabular text-[11px] text-muted-foreground">
        {formatElapsed(stay.elapsed_seconds)} ·{" "}
        {stay.available_observation_count} values
        {stay.seconds_since_last_observation !== null &&
          ` · last ${formatDuration(stay.seconds_since_last_observation)} ago`}
      </span>
    </button>
  );
}

/** Simulated ward: beds on the left, the selected bed's live state on the right. */
export function VirtualWard() {
  const stays = usePolling(
    useCallback((s: AbortSignal) => listVirtualStays(s), []),
    POLL_MS,
  );
  const feed = usePolling(
    useCallback((s: AbortSignal) => getVirtualHospitalFeed(s), []),
    POLL_MS,
  );
  const params = useSearchParams();
  const [selectedId, setSelectedId] = useState<string | null>(() => params.get("stay"));

  const list = stays.data ?? [];
  const selected =
    list.find((s) => s.stay_id === selectedId) ?? list[0] ?? null;

  return (
    <div className="flex flex-col gap-4">
      <VirtualHospitalBanner />
      <div className="grid gap-4 lg:grid-cols-[18rem_minmax(0,1fr)]">
        <div className="flex min-w-0 flex-col gap-4">
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2">
                <Hospital className="size-4 text-brand-teal" aria-hidden />{" "}
                Virtual ICU
              </CardTitle>
              <CardDescription>
                Fictional beds. Refreshed every 10 s.
              </CardDescription>
            </CardHeader>
            <CardContent className="flex flex-col gap-2">
              {stays.status === "loading" && (
                <Skeleton className="h-40 w-full" />
              )}
              {stays.status === "error" && !stays.data && (
                <EmptyState
                  icon={CloudOff}
                  title="Could not load the virtual ward"
                  description={stays.error.message}
                  className="py-6"
                >
                  <Button variant="outline" size="sm" onClick={stays.refresh}>
                    Retry
                  </Button>
                </EmptyState>
              )}
              {stays.data && list.length === 0 && (
                <EmptyState
                  icon={BedDouble}
                  title="No virtual patients yet"
                  description="Start the local FHIR server and run the Virtual Hospital demo (see docs/VIRTUAL_HOSPITAL_FHIR_GUIDE.md)."
                  className="py-6"
                />
              )}
              <ul className="flex flex-col gap-2" aria-label="Virtual beds">
                {list.map((s) => (
                  <li key={s.stay_id}>
                    <BedButton
                      stay={s}
                      selected={selected?.stay_id === s.stay_id}
                      onSelect={() => setSelectedId(s.stay_id)}
                    />
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
          <FeedStatusCard feed={feed.data} error={feed.error} />
        </div>
        <div className="min-w-0">
          {selected ? (
            <LiveStayPanel key={selected.stay_id} stay={selected} />
          ) : (
            stays.status !== "loading" && (
              <Card>
                <CardContent>
                  <EmptyState
                    icon={Hospital}
                    title="Select a bed"
                    description="Choose a virtual patient to see what MedSignal has received."
                  />
                </CardContent>
              </Card>
            )
          )}
        </div>
      </div>
    </div>
  );
}
