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
 * Periodically runs an async fetcher, aborting in-flight requests on unmount
 * or when a newer poll starts. Returns the latest state plus a manual refresh.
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
      if (controllerRef.current === controller) setIsFetching(false);
    }
  }, []);

  useEffect(() => {
    // Initial poll, then on an interval. setState happens asynchronously after the fetch.
    const initial = setTimeout(run, 0);
    const id = setInterval(run, intervalMs);
    return () => {
      clearTimeout(initial);
      clearInterval(id);
      controllerRef.current?.abort();
    };
  }, [run, intervalMs]);

  return { ...state, isFetching, refresh: run };
}
