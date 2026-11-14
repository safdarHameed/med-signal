"use client";

import { Hospital, History, Info, X } from "lucide-react";
import { useCallback, useState } from "react";

import { Input } from "@/components/ui/input";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { useAsyncResource } from "@/hooks/use-async-resource";
import { formatElapsed } from "@/lib/format";
import { listReplayStays } from "@/services/replay";
import { listVirtualStays } from "@/services/virtual-hospital";
import type { AssistantMode } from "@/types/assistant";
import type { SourceDataset } from "@/types/clinical";

export interface AssistantScope {
  mode: AssistantMode;
  stayId: string | null;
  /** Replay time in seconds (REPLAY only). */
  t: number;
  alertId: string | null;
  episodeId: string | null;
  /** Display only. */
  label: string | null;
  sourceDataset: SourceDataset | null;
  durationSeconds: number | null;
}

export const GENERAL_SCOPE: AssistantScope = {
  mode: "GENERAL",
  stayId: null,
  t: 0,
  alertId: null,
  episodeId: null,
  label: null,
  sourceDataset: null,
  durationSeconds: null,
};

const selectClass =
  "h-8 w-full rounded-lg border border-input bg-background px-2 text-sm outline-none focus-visible:border-ring focus-visible:ring-3 focus-visible:ring-ring/50";
const toggleClass =
  "text-xs data-pressed:bg-brand-navy data-pressed:text-white dark:data-pressed:bg-primary dark:data-pressed:text-primary-foreground";

function VirtualStayPicker({
  scope,
  onChange,
}: {
  scope: AssistantScope;
  onChange: (s: AssistantScope) => void;
}) {
  const stays = useAsyncResource("assistant:vh-stays", listVirtualStays);
  const list = stays.data ?? [];
  return (
    <label className="flex flex-col gap-1 text-[11px] font-medium text-muted-foreground">
      Simulated bed
      <select
        className={selectClass}
        value={scope.stayId ?? ""}
        onChange={(e) => {
          const s = list.find((x) => x.stay_id === e.target.value);
          onChange({
            ...GENERAL_SCOPE,
            mode: "LIVE",
            stayId: s?.stay_id ?? null,
            label: s ? `${s.patient_display_identifier} · ${s.unit_name}` : null,
            sourceDataset: "VIRTUAL_HOSPITAL",
          });
        }}
      >
        <option value="">
          {stays.status === "loading" ? "Loading…" : list.length ? "Choose a bed" : "No simulated stays"}
        </option>
        {list.map((s) => (
          <option key={s.stay_id} value={s.stay_id}>
            {s.patient_display_identifier} · {s.unit_name}
            {s.is_active ? "" : " (discharged)"}
          </option>
        ))}
      </select>
      {stays.status === "error" && (
        <span className="text-status-critical-foreground">{stays.error.message}</span>
      )}
    </label>
  );
}

function ReplayStayPicker({
  scope,
  onChange,
}: {
  scope: AssistantScope;
  onChange: (s: AssistantScope) => void;
}) {
  const [search, setSearch] = useState("");
  const stays = useAsyncResource(`assistant:replay-stays:${search}`, (signal) =>
    listReplayStays({ page_size: 100, search: search || undefined }, signal),
  );
  const items = stays.data?.items ?? [];
  const duration = scope.durationSeconds ?? 0;
  return (
    <div className="flex flex-col gap-2">
      <label className="flex flex-col gap-1 text-[11px] font-medium text-muted-foreground">
        Find a completed stay
        <Input
          value={search}
          onChange={(e) => setSearch(e.target.value)}
          placeholder="Search by stay or unit"
        />
      </label>
      <label className="flex flex-col gap-1 text-[11px] font-medium text-muted-foreground">
        Stay
        <select
          className={selectClass}
          value={scope.stayId ?? ""}
          onChange={(e) => {
            const s = items.find((x) => x.stay_id === e.target.value);
            onChange({
              ...GENERAL_SCOPE,
              mode: "REPLAY",
              stayId: s?.stay_id ?? null,
              t: s ? Math.min(scope.t, s.duration_seconds) : 0,
              label: s ? `${s.stay_label} · ${s.unit_name}` : null,
              sourceDataset: s?.source_dataset ?? null,
              durationSeconds: s?.duration_seconds ?? null,
            });
          }}
        >
          <option value="">
            {stays.status === "loading" ? "Loading…" : items.length ? "Choose a stay" : "No stays"}
          </option>
          {scope.stayId && !items.some((s) => s.stay_id === scope.stayId) && (
            <option value={scope.stayId}>{scope.label ?? "Selected stay"}</option>
          )}
          {items.map((s) => (
            <option key={s.stay_id} value={s.stay_id}>
              {s.stay_label} · {s.unit_name}
            </option>
          ))}
        </select>
      </label>
      {scope.stayId && (
        <label className="flex flex-col gap-1 text-[11px] font-medium text-muted-foreground">
          <span className="flex justify-between">
            Replay time
            <span className="tabular text-foreground">{formatElapsed(scope.t)}</span>
          </span>
          <input
            type="range"
            min={0}
            max={Math.max(duration, scope.t)}
            step={300}
            value={scope.t}
            disabled={!duration}
            onChange={(e) =>
              onChange({ ...scope, t: Number(e.target.value), episodeId: null })
            }
            className="accent-brand-teal"
            aria-label="Replay time"
          />
          <span className="font-normal">
            Answers use only data available at this time.
          </span>
        </label>
      )}
    </div>
  );
}

/** Choose what the assistant may look at: nothing (general), a simulated bed, or a replay moment. */
export function ContextSelector({
  scope,
  onChange,
}: {
  scope: AssistantScope;
  onChange: (s: AssistantScope) => void;
}) {
  const setMode = useCallback(
    (mode: AssistantMode) =>
      onChange(mode === "GENERAL" ? GENERAL_SCOPE : { ...GENERAL_SCOPE, mode }),
    [onChange],
  );
  return (
    <div className="flex flex-col gap-3">
      <ToggleGroup
        value={[scope.mode]}
        onValueChange={(v) => v[0] && v[0] !== scope.mode && setMode(v[0] as AssistantMode)}
        variant="outline"
        size="sm"
        aria-label="Assistant context"
      >
        <ToggleGroupItem value="GENERAL" className={toggleClass}>
          <Info className="size-3.5" aria-hidden /> General
        </ToggleGroupItem>
        <ToggleGroupItem value="LIVE" className={toggleClass}>
          <Hospital className="size-3.5" aria-hidden /> Virtual
        </ToggleGroupItem>
        <ToggleGroupItem value="REPLAY" className={toggleClass}>
          <History className="size-3.5" aria-hidden /> Replay
        </ToggleGroupItem>
      </ToggleGroup>
      {scope.mode === "LIVE" && <VirtualStayPicker scope={scope} onChange={onChange} />}
      {scope.mode === "REPLAY" && <ReplayStayPicker scope={scope} onChange={onChange} />}
      {(scope.alertId || scope.episodeId) && (
        <span className="inline-flex items-center gap-1 self-start rounded-full border border-status-critical/40 bg-status-critical-soft px-2 py-0.5 text-[11px] font-medium text-status-critical-foreground">
          Focused on one alert
          <button
            type="button"
            className="rounded hover:bg-background/60"
            aria-label="Remove alert focus"
            onClick={() => onChange({ ...scope, alertId: null, episodeId: null })}
          >
            <X className="size-3" aria-hidden />
          </button>
        </span>
      )}
    </div>
  );
}
