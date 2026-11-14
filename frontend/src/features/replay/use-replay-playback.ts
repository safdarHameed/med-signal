"use client";

import { useCallback, useEffect, useRef, useState } from "react";

import { getReplaySnapshot } from "@/services/replay";
import type { ReplaySnapshot } from "@/types/replay";

/** 1× = one simulated minute per real second; other speeds are multiples of it. */
export const BASE_SIMULATED_SECONDS_PER_TICK = 60;
export const TICK_MS = 1000;
export const SPEEDS = [1, 2, 5, 10] as const;
export type Speed = (typeof SPEEDS)[number];

export interface PlaybackState {
  elapsed: number;
  snapshot: ReplaySnapshot | undefined;
  status: "loading" | "ready" | "error";
  error: Error | undefined;
  playing: boolean;
  speed: Speed;
  /** Observation ids that became available in the most recent step. */
  freshIds: ReadonlySet<string>;
}

/**
 * Drives playback entirely through the backend snapshot API.
 *
 * Every step requests `snapshot(t_next, since=t_prev)`; the backend decides what is
 * available. Steps never overlap: the clock advances only after the previous snapshot
 * arrived, so slow responses slow playback down instead of skipping data.
 */
export function useReplayPlayback(stayId: string, duration: number, initialElapsed = 0) {
  const [state, setState] = useState<PlaybackState>(() => ({
    // Show the requested (deep-linked) position immediately, clamped to the stay.
    elapsed: Math.max(0, Math.min(Math.round(initialElapsed), duration)),
    snapshot: undefined,
    status: "loading",
    error: undefined,
    playing: false,
    speed: 1,
    freshIds: new Set(),
  }));
  const inflight = useRef<AbortController | null>(null);
  const stateRef = useRef(state);
  useEffect(() => {
    stateRef.current = state;
  }, [state]);

  const load = useCallback(
    async (target: number, since: number | null): Promise<boolean> => {
      inflight.current?.abort();
      const controller = new AbortController();
      inflight.current = controller;
      const t = Math.max(0, Math.min(Math.round(target), duration));
      try {
        const snapshot = await getReplaySnapshot(stayId, t, since, controller.signal);
        if (controller.signal.aborted) return false;
        setState((prev) => ({
          ...prev,
          elapsed: t,
          snapshot,
          status: "ready",
          error: undefined,
          freshIds: new Set(snapshot.new_observations.map((o) => o.id)),
          playing: prev.playing && !snapshot.is_end,
        }));
        return true;
      } catch (error) {
        if (controller.signal.aborted) return false;
        setState((prev) => ({
          ...prev,
          status: "error",
          playing: false,
          error: error instanceof Error ? error : new Error(String(error)),
        }));
        return false;
      } finally {
        if (inflight.current === controller) inflight.current = null;
      }
    },
    [stayId, duration],
  );

  // Initial snapshot (admission, or a deep-linked position).
  const initialRef = useRef(initialElapsed);
  useEffect(() => {
    const timer = setTimeout(() => void load(initialRef.current, null), 0);
    return () => {
      clearTimeout(timer);
      inflight.current?.abort();
    };
  }, [load]);

  // Playback clock.
  useEffect(() => {
    if (!state.playing) return;
    const id = setInterval(() => {
      const current = stateRef.current;
      if (inflight.current || current.status !== "ready") return; // never overlap steps
      const next = Math.min(
        current.elapsed + current.speed * BASE_SIMULATED_SECONDS_PER_TICK,
        duration,
      );
      void load(next, current.elapsed);
    }, TICK_MS);
    return () => clearInterval(id);
  }, [state.playing, duration, load]);

  const play = useCallback(() => {
    setState((prev) =>
      prev.elapsed >= duration ? prev : { ...prev, playing: true },
    );
  }, [duration]);
  const pause = useCallback(() => setState((prev) => ({ ...prev, playing: false })), []);
  const setSpeed = useCallback((speed: Speed) => setState((prev) => ({ ...prev, speed })), []);
  /** Jump to a time: a fresh snapshot without a "new since" delta. */
  const seek = useCallback((target: number) => void load(target, null), [load]);
  const retry = useCallback(() => void load(stateRef.current.elapsed, null), [load]);
  const restart = useCallback(() => {
    setState((prev) => ({ ...prev, playing: false }));
    void load(0, null);
  }, [load]);

  return { ...state, play, pause, setSpeed, seek, retry, restart };
}
