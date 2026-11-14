"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export type AsyncState<T> =
  | { status: "loading"; data: T | undefined; error: undefined }
  | { status: "success"; data: T; error: undefined }
  | { status: "error"; data: T | undefined; error: Error };

/**
 * Fetch once per `key` (re-fetches when the key changes), aborting stale requests.
 * Previous data is kept while a new key loads, so lists do not flash empty.
 */
export function useAsyncResource<T>(
  key: string,
  fetcher: (signal: AbortSignal) => Promise<T>,
): AsyncState<T> & { retry: () => void } {
  const [state, setState] = useState<AsyncState<T>>({
    status: "loading",
    data: undefined,
    error: undefined,
  });
  const [attempt, setAttempt] = useState(0);
  const fetcherRef = useRef(fetcher);

  useEffect(() => {
    fetcherRef.current = fetcher;
  }, [fetcher]);

  useEffect(() => {
    const controller = new AbortController();
    const timer = setTimeout(() => {
      setState((prev) => ({ status: "loading", data: prev.data, error: undefined }));
      fetcherRef.current(controller.signal).then(
        (data) => {
          if (!controller.signal.aborted) setState({ status: "success", data, error: undefined });
        },
        (error: unknown) => {
          if (controller.signal.aborted) return;
          setState((prev) => ({
            status: "error",
            data: prev.data,
            error: error instanceof Error ? error : new Error(String(error)),
          }));
        },
      );
    }, 0);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [key, attempt]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);
  return { ...state, retry };
}
