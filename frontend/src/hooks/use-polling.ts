"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export type PollingState<T> =
  | { status: "loading"; data: undefined; error: undefined }
  | { status: "success"; data: T; error: undefined }
  /** On error the last successful data (if any) is kept, never replaced by fallbacks. */
  | { status: "error"; data: T | undefined; error: Error };

export type PollingResult<T> = PollingState<T> & {
  /** True while any request (initial, interval or manual) is in flight. */
  isFetching: boolean;
  refresh: () => void;
};

/**
 * Periodically runs an async fetcher and returns the latest state plus a manual refresh.
 *
 * - An interval tick is skipped while a request is still in flight, so a response slower
 *   than the interval is awaited instead of being aborted and restarted forever.
 * - Polling pauses while the tab is hidden and refreshes once when it becomes visible.
 * - A manual refresh replaces the in-flight request; unmount aborts it.
 */
export function usePolling<T>(
  fetcher: (signal: AbortSignal) => Promise<T>,
  intervalMs: number,
): PollingResult<T> {
  const [state, setState] = useState<PollingState<T>>({
    status: "loading",
    data: undefined,
    error: undefined,
  });
  const [isFetching, setIsFetching] = useState(false);
  const fetcherRef = useRef(fetcher);
  const controllerRef = useRef<AbortController | null>(null);

  useEffect(() => {
    fetcherRef.current = fetcher;
  }, [fetcher]);

  const run = useCallback(async () => {
    controllerRef.current?.abort();
    const controller = new AbortController();
    controllerRef.current = controller;
    setIsFetching(true);
    try {
      const data = await fetcherRef.current(controller.signal);
      if (!controller.signal.aborted) setState({ status: "success", data, error: undefined });
    } catch (error) {
      if (controller.signal.aborted) return;
      setState((prev) => ({
        status: "error",
        data: prev.data,
        error: error instanceof Error ? error : new Error(String(error)),
      }));
    } finally {
      if (controllerRef.current === controller) {
        controllerRef.current = null;
        setIsFetching(false);
      }
    }
  }, []);

  useEffect(() => {
    // Initial poll, then on an interval. setState happens asynchronously after the fetch.
    const tick = () => {
      if (document.hidden || controllerRef.current) return;
      void run();
    };
    const initial = setTimeout(tick, 0);
    const id = setInterval(tick, intervalMs);
    document.addEventListener("visibilitychange", tick);
    return () => {
      clearTimeout(initial);
      clearInterval(id);
      document.removeEventListener("visibilitychange", tick);
      controllerRef.current?.abort();
      controllerRef.current = null;
    };
  }, [run, intervalMs]);

  return { ...state, isFetching, refresh: run };
}
