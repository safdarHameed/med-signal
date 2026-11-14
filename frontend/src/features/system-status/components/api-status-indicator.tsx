"use client";

import Link from "next/link";

import { usePolling } from "@/hooks/use-polling";
import { cn } from "@/lib/utils";
import { getHealth } from "@/services/health";

const POLL_INTERVAL_MS = 30_000;

/**
 * Compact API connectivity pill for the header. Failures only change the
 * indicator, so an unavailable API never blocks the rest of the dashboard.
 */
export function ApiStatusIndicator() {
  const { status } = usePolling(getHealth, POLL_INTERVAL_MS);

  const { label, dot } =
    status === "success"
      ? { label: "API online", dot: "bg-status-ok" }
      : status === "error"
        ? { label: "API offline", dot: "bg-status-critical" }
        : { label: "Checking API", dot: "bg-status-neutral animate-pulse" };

  return (
    <Link
      href="/settings"
      className="hidden h-8 items-center gap-2 rounded-md border bg-background px-2.5 text-xs text-muted-foreground transition-colors hover:bg-muted lg:inline-flex"
      title="Backend connectivity. Open Settings for details."
      aria-label={`${label}. Open system status in Settings.`}
    >
      <span className={cn("size-2 rounded-full", dot)} aria-hidden />
      <span role="status">{label}</span>
    </Link>
  );
}
