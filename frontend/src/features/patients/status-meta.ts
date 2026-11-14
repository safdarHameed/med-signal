import {
  CircleDashed,
  Clock3,
  ScanSearch,
  ShieldCheck,
  ShieldQuestion,
  type LucideIcon,
} from "lucide-react";

import type { DataReliability } from "@/types/clinical";

export interface StatusMeta {
  label: string;
  icon: LucideIcon;
  className: string;
  description: string;
}

export const RELIABILITY_META: Record<DataReliability, StatusMeta> = {
  RELIABLE: {
    label: "Reliable",
    icon: ShieldCheck,
    className: "text-status-ok-foreground",
    description: "Latest data-quality assessment passed all assessed checks.",
  },
  INCOMPLETE: {
    label: "Incomplete",
    icon: CircleDashed,
    className: "text-status-warning-foreground",
    description: "Latest assessment flags missing expected measurements.",
  },
  STALE: {
    label: "Stale",
    icon: Clock3,
    className: "text-status-neutral-foreground",
    description: "Latest assessment flags observations as out of date.",
  },
  UNVERIFIED: {
    label: "Needs verification",
    icon: ScanSearch,
    className: "text-status-warning-foreground",
    description: "Latest assessment flags plausibility or consistency issues.",
  },
  NOT_ASSESSED: {
    label: "Not assessed",
    icon: ShieldQuestion,
    className: "text-muted-foreground",
    description: "No data-quality assessment is available.",
  },
};
