/** Display formatting helpers shared across features. */

export function formatRelativeMinutes(minutes: number): string {
  if (minutes < 1) return "Just now";
  if (minutes < 60) return `${minutes} min ago`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} h ago`;
  const days = Math.floor(hours / 24);
  return `${days} d ago`;
}

export function formatBloodPressure(systolic: number | null, diastolic: number | null): string | null {
  if (systolic == null || diastolic == null) return null;
  return `${systolic}/${diastolic}`;
}

/**
 * Relative time between an ISO timestamp and a reference time (default: now).
 * Passing the server's `generated_at` keeps labels consistent with the data snapshot.
 */
export function formatRelativeTime(iso: string, reference: string | Date = new Date()): string {
  const ref = typeof reference === "string" ? new Date(reference) : reference;
  const minutes = Math.max(0, Math.floor((ref.getTime() - new Date(iso).getTime()) / 60_000));
  return formatRelativeMinutes(minutes);
}

/** Local clock time, e.g. "14:05". */
export function formatClockTime(iso: string): string {
  return new Date(iso).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
}

/** Short weekday for a UTC calendar day (YYYY-MM-DD), e.g. "Mon". */
export function formatUtcWeekday(day: string): string {
  return new Date(`${day}T00:00:00Z`).toLocaleDateString("en-US", {
    weekday: "short",
    timeZone: "UTC",
  });
}

export function formatVitalValue(value: number): string {
  return Number.isInteger(value) ? String(value) : value.toFixed(1);
}

/** Elapsed replay time, e.g. "T+27:14:05" (hours may exceed 24). Negative shows "T−". */
export function formatElapsed(seconds: number): string {
  const sign = seconds < 0 ? "T−" : "T+";
  const abs = Math.abs(Math.trunc(seconds));
  const h = Math.floor(abs / 3600);
  const m = Math.floor((abs % 3600) / 60);
  const s = abs % 60;
  return `${sign}${String(h).padStart(2, "0")}:${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}

/** Compact duration, e.g. "2d 3h", "4h 12m", "45m". */
export function formatDuration(seconds: number): string {
  const abs = Math.abs(Math.round(seconds));
  const d = Math.floor(abs / 86400);
  const h = Math.floor((abs % 86400) / 3600);
  const m = Math.floor((abs % 3600) / 60);
  if (d) return `${d}d ${h}h`;
  if (h) return `${h}h ${m}m`;
  return `${m}m`;
}
