import { cn } from "@/lib/utils";
import type { DataReliability } from "@/types/clinical";

import { RELIABILITY_META } from "../status-meta";

export function ReliabilityBadge({
  status,
  className,
}: {
  status: DataReliability;
  className?: string;
}) {
  const meta = RELIABILITY_META[status];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 text-sm whitespace-nowrap",
        meta.className,
        className,
      )}
      title={meta.description}
    >
      <meta.icon className="size-4" aria-hidden />
      <span className="font-medium">{meta.label}</span>
    </span>
  );
}
