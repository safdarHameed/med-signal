"use client";

import { Pause, Play, RotateCcw } from "lucide-react";
import { useMemo, useState } from "react";

import { Button } from "@/components/ui/button";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { formatDuration, formatElapsed } from "@/lib/format";
import { cn } from "@/lib/utils";
import type { ReplayMetadata } from "@/types/replay";

import { SPEEDS, type Speed } from "../use-replay-playback";

export function ReplayControls({
  metadata,
  elapsed,
  playing,
  speed,
  busy,
  onPlay,
  onPause,
  onRestart,
  onSpeed,
  onSeek,
}: {
  metadata: ReplayMetadata;
  elapsed: number;
  playing: boolean;
  speed: Speed;
  busy: boolean;
  onPlay: () => void;
  onPause: () => void;
  onRestart: () => void;
  onSpeed: (speed: Speed) => void;
  onSeek: (t: number) => void;
}) {
  const duration = metadata.duration_seconds;
  const [draft, setDraft] = useState<number | null>(null);
  const shown = draft ?? elapsed;
  const atEnd = elapsed >= duration;
  const progress = duration ? (shown / duration) * 100 : 0;

  const density = useMemo(() => {
    const max = Math.max(1, ...metadata.availability_density.map((b) => b.observations));
    return metadata.availability_density.map((b) => ({
      ...b,
      height: b.observations ? Math.max(12, (b.observations / max) * 100) : 0,
    }));
  }, [metadata.availability_density]);

  const commit = () => {
    if (draft !== null) {
      onSeek(draft);
      setDraft(null);
    }
  };

  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex items-center gap-1.5">
          {playing ? (
            <Button size="sm" onClick={onPause} aria-label="Pause replay">
              <Pause /> Pause
            </Button>
          ) : (
            <Button size="sm" onClick={onPlay} disabled={atEnd} aria-label="Play replay">
              <Play /> Play
            </Button>
          )}
          <Button
            size="icon-sm"
            variant="outline"
            onClick={onRestart}
            aria-label="Restart from admission"
            title="Restart from admission"
          >
            <RotateCcw />
          </Button>
        </div>
        <ToggleGroup
          aria-label="Playback speed"
          variant="outline"
          size="sm"
          spacing={0}
          value={[String(speed)]}
          onValueChange={(v: string[]) => v[0] && onSpeed(Number(v[0]) as Speed)}
        >
          {SPEEDS.map((s) => (
            <ToggleGroupItem
              key={s}
              value={String(s)}
              className="tabular px-2.5 text-xs data-pressed:bg-brand-navy data-pressed:text-white dark:data-pressed:bg-primary dark:data-pressed:text-primary-foreground"
            >
              {s}×
            </ToggleGroupItem>
          ))}
        </ToggleGroup>
        <span className="text-[11px] text-muted-foreground">1× = 1 simulated minute per second</span>
        <div className="ml-auto flex items-baseline gap-2" aria-live="polite">
          <span className="tabular text-lg font-semibold text-foreground">
            {formatElapsed(shown)}
          </span>
          <span className="tabular text-xs text-muted-foreground">
            of {formatElapsed(duration)} ({formatDuration(duration)})
          </span>
          {busy && <span className="size-1.5 animate-pulse rounded-full bg-brand-teal" aria-hidden />}
        </div>
      </div>

      <div className="flex flex-col gap-1">
        {/* Availability density: where records become available (whole-stay overview). */}
        <div
          className="flex h-8 items-end gap-px overflow-hidden rounded-sm bg-surface"
          aria-hidden
        >
          {density.map((b) => (
            <span
              key={b.start_seconds}
              className={cn(
                "min-w-px flex-1 rounded-t-[1px]",
                b.start_seconds <= shown ? "bg-brand-teal" : "bg-brand-teal/25",
              )}
              style={{ height: `${b.height}%` }}
            />
          ))}
        </div>
        <input
          type="range"
          min={0}
          max={duration}
          step={60}
          value={shown}
          onChange={(e) => setDraft(Number(e.target.value))}
          onPointerUp={commit}
          onKeyUp={commit}
          onBlur={commit}
          aria-label="Replay position"
          aria-valuetext={`${formatElapsed(shown)} since ICU admission`}
          className="w-full accent-brand-teal"
          style={{
            background: `linear-gradient(to right, var(--brand-teal) ${progress}%, transparent ${progress}%)`,
          }}
        />
        <div className="tabular flex justify-between text-[11px] text-muted-foreground">
          <span>Admission T+00:00:00</span>
          <span>Discharge {formatElapsed(duration)}</span>
        </div>
      </div>
    </div>
  );
}
