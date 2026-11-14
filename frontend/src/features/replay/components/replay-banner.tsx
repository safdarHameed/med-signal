import { History } from "lucide-react";

/** Unmissable indicator that the screen shows a historical, simulated timeline. */
export function ReplayBanner({ source }: { source?: string }) {
  return (
    <div
      role="note"
      aria-label="Historical replay"
      className="flex flex-col gap-1 rounded-lg border border-status-warning/40 bg-status-warning-soft px-4 py-2.5 text-status-warning-foreground sm:flex-row sm:items-center sm:gap-3"
    >
      <span className="inline-flex items-center gap-2 text-xs font-semibold tracking-wide uppercase">
        <History className="size-4" aria-hidden />
        Historical replay · Simulated timeline
      </span>
      <span className="text-xs text-status-warning-foreground/85">
        Records are shown as they became available, as elapsed time since ICU admission
        (T+hh:mm:ss). MIMIC-IV dates are shifted and not real. Not live monitoring.
        {source ? ` Source: ${source}.` : ""}
      </span>
    </div>
  );
}
