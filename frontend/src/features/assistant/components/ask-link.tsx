import { BrainCircuit } from "lucide-react";
import Link from "next/link";

import { cn } from "@/lib/utils";

/** Deep links into the assistant with an inherited context (never auto-submits). */
export const assistantHref = {
  live: (stayId: string, alertId?: string | null) =>
    `/assistant?${new URLSearchParams({
      mode: "LIVE",
      stay: stayId,
      ...(alertId ? { alert: alertId } : {}),
    }).toString()}`,
  replay: (stayId: string, t: number, episodeId?: string | null) =>
    `/assistant?${new URLSearchParams({
      mode: "REPLAY",
      stay: stayId,
      t: String(Math.round(t)),
      ...(episodeId ? { episode: episodeId } : {}),
    }).toString()}`,
};

export function AskAssistantLink({
  href,
  children = "Ask the assistant",
  className,
}: {
  href: string;
  children?: React.ReactNode;
  className?: string;
}) {
  return (
    <Link
      href={href}
      className={cn(
        "inline-flex items-center gap-1 text-xs font-medium text-brand-teal hover:underline",
        className,
      )}
    >
      <BrainCircuit className="size-3.5" aria-hidden />
      {children}
    </Link>
  );
}
