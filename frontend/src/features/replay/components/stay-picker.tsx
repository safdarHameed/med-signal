"use client";

import { ChevronLeft, ChevronRight, CloudOff, Database, Search } from "lucide-react";
import { useDeferredValue, useState } from "react";

import { EmptyState } from "@/components/shared/empty-state";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useAsyncResource } from "@/hooks/use-async-resource";
import { formatDuration } from "@/lib/format";
import { cn } from "@/lib/utils";
import { listReplayStays } from "@/services/replay";
import type { SourceDataset } from "@/types/clinical";
import type { ReplayStaySummary } from "@/types/replay";

const PAGE_SIZE = 12;
type SourceFilter = SourceDataset | "ALL";

export function StayPicker({
  selectedId,
  onSelect,
}: {
  selectedId: string | null;
  onSelect: (stay: ReplayStaySummary) => void;
}) {
  const [source, setSource] = useState<SourceFilter>("MIMIC_IV_DEMO");
  const [search, setSearch] = useState("");
  const [page, setPage] = useState(1);
  const query = useDeferredValue(search.trim());
  const key = `${source}|${query}|${page}`;
  const stays = useAsyncResource(key, (signal) =>
    listReplayStays(
      {
        page,
        page_size: PAGE_SIZE,
        search: query || undefined,
        source_dataset: source === "ALL" ? undefined : source,
      },
      signal,
    ),
  );
  const data = stays.data;

  return (
    <div className="flex flex-col gap-3">
      <div className="relative">
        <Search
          className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground"
          aria-hidden
        />
        <input
          type="search"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPage(1);
          }}
          placeholder="Search patient, stay or unit"
          aria-label="Search replayable ICU stays"
          className="h-8 w-full rounded-md border bg-background pr-3 pl-8 text-sm outline-none placeholder:text-muted-foreground focus-visible:border-ring focus-visible:ring-2 focus-visible:ring-ring/30"
        />
      </div>
      <ToggleGroup
        aria-label="Data source"
        variant="outline"
        size="sm"
        spacing={0}
        value={[source]}
        onValueChange={(v: string[]) => {
          if (v[0]) {
            setSource(v[0] as SourceFilter);
            setPage(1);
          }
        }}
        className="w-full"
      >
        {(
          [
            ["MIMIC_IV_DEMO", "MIMIC"],
            ["SYNTHETIC_DEMO", "Synthetic"],
            ["VIRTUAL_HOSPITAL", "Virtual"],
            ["ALL", "All"],
          ] as const
        ).map(([value, label]) => (
          <ToggleGroupItem
            key={value}
            value={value}
            className="flex-1 text-xs data-pressed:bg-brand-navy data-pressed:text-white dark:data-pressed:bg-primary dark:data-pressed:text-primary-foreground"
          >
            {label}
          </ToggleGroupItem>
        ))}
      </ToggleGroup>

      {stays.status === "error" && !data ? (
        <EmptyState
          icon={CloudOff}
          title="Stays could not be loaded"
          description={stays.error.message}
          className="py-8"
        >
          <Button size="sm" variant="outline" onClick={stays.retry}>
            Retry
          </Button>
        </EmptyState>
      ) : !data ? (
        <div className="flex flex-col gap-2" aria-busy="true" aria-label="Loading stays">
          {Array.from({ length: 6 }, (_, i) => (
            <Skeleton key={i} className="h-14 w-full" />
          ))}
        </div>
      ) : data.items.length === 0 ? (
        <EmptyState
          icon={Database}
          title="No replayable stays"
          description="Replay needs completed ICU stays. Ingest the MIMIC-IV Demo (see docs/INGESTION_GUIDE.md) or change the filter."
          className="py-8"
        />
      ) : (
        <>
          <ul
            className={cn("flex flex-col gap-1.5", stays.status === "loading" && "opacity-60")}
            aria-label="Replayable ICU stays"
          >
            {data.items.map((s) => {
              const selected = s.stay_id === selectedId;
              return (
                <li key={s.stay_id}>
                  <button
                    type="button"
                    onClick={() => onSelect(s)}
                    aria-pressed={selected}
                    className={cn(
                      "flex w-full flex-col gap-0.5 rounded-md border px-3 py-2 text-left transition-colors hover:bg-muted",
                      selected && "border-brand-teal bg-brand-teal-soft/60 hover:bg-brand-teal-soft",
                    )}
                  >
                    <span className="flex items-center justify-between gap-2">
                      <span className="tabular text-sm font-medium text-foreground">
                        {s.stay_label}
                      </span>
                      <span className="tabular text-xs text-muted-foreground">
                        {formatDuration(s.duration_seconds)}
                      </span>
                    </span>
                    <span className="truncate text-xs text-muted-foreground">{s.unit_name}</span>
                    <span className="tabular text-[11px] text-muted-foreground">
                      {s.observation_count.toLocaleString()} observations
                      {s.treatment_segment_count > 0 &&
                        ` · ${s.treatment_segment_count} infusion segments`}
                    </span>
                  </button>
                </li>
              );
            })}
          </ul>
          <div className="flex items-center justify-between text-xs text-muted-foreground">
            <span className="tabular">
              Page {data.page} of {Math.max(data.total_pages, 1)} · {data.total} stays
            </span>
            <span className="flex gap-1">
              <Button
                variant="outline"
                size="icon-sm"
                aria-label="Previous page"
                disabled={page <= 1}
                onClick={() => setPage((p) => p - 1)}
              >
                <ChevronLeft />
              </Button>
              <Button
                variant="outline"
                size="icon-sm"
                aria-label="Next page"
                disabled={page >= data.total_pages}
                onClick={() => setPage((p) => p + 1)}
              >
                <ChevronRight />
              </Button>
            </span>
          </div>
        </>
      )}
    </div>
  );
}
