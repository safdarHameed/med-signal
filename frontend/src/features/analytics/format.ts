/**
 * Pure display helpers for analytics values. They only format numbers the API computed;
 * they never derive new metrics. No imports, so `node --test` can run them directly.
 */

/** Share (0..1) as a percentage; null (no denominator) is shown as an em dash. */
export function formatShare(share: number | null | undefined, digits = 1): string {
  if (share === null || share === undefined || Number.isNaN(share)) return "—";
  return `${(share * 100).toFixed(digits)}%`;
}

export function formatCount(n: number | null | undefined): string {
  if (n === null || n === undefined) return "—";
  return n.toLocaleString("en-US");
}

/** A rate the API returned (e.g. alerts per stay-day); null means no denominator. */
export function formatRate(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined) return "—";
  return value.toLocaleString("en-US", {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

/** Minutes as "45 min", "2 h 05 min" or "3 d 4 h"; null as an em dash. */
export function formatMinutes(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined) return "—";
  if (minutes < 1) return `${Math.round(minutes * 60)} s`;
  if (minutes < 60) return `${Math.round(minutes)} min`;
  const total = Math.round(minutes);
  const days = Math.floor(total / 1440);
  const hours = Math.floor((total % 1440) / 60);
  const mins = total % 60;
  if (days) return `${days} d ${hours} h`;
  return `${hours} h ${String(mins).padStart(2, "0")} min`;
}

/** Stay-days, with stay-hours below one day. */
export function formatStayDays(days: number): string {
  if (days < 1) return `${formatRate(days * 24)} stay-hours`;
  return `${formatRate(days)} stay-days`;
}

export function windowLabel(window: string, replay: boolean): string {
  if (window === "full") return "Full stay";
  const n = window.replace(/[hd]$/, "");
  const unit = window.endsWith("d") ? "days" : "h";
  const span = unit === "days" ? `${n} days` : `${n} h`;
  return replay ? `First ${span}` : `Last ${span}`;
}

/** Compact axis tick, e.g. 12000 -> "12k". */
export function formatAxis(n: number): string {
  if (Math.abs(n) >= 1000) return `${Number((n / 1000).toFixed(1))}k`;
  return String(n);
}
