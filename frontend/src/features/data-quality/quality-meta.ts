import {
  ShieldAlert,
  ShieldCheck,
  ShieldMinus,
  ShieldQuestion,
  ShieldX,
  type LucideIcon,
} from "lucide-react";

import type { QualityLevel } from "@/types/data-quality";

/**
 * Data-quality presentation. Shield icons are reserved for data reliability so it is
 * never confused with clinical-risk indicators (octagon / triangle icons).
 */
export const QUALITY_META: Record<
  QualityLevel,
  { label: string; icon: LucideIcon; className: string; tone: string }
> = {
  GOOD: {
    label: "Reliable",
    icon: ShieldCheck,
    className: "text-status-ok-foreground",
    tone: "border-status-ok/25 bg-status-ok-soft text-status-ok-foreground",
  },
  WARNING: {
    label: "Check data",
    icon: ShieldAlert,
    className: "text-status-warning-foreground",
    tone: "border-status-warning/35 bg-status-warning-soft text-status-warning-foreground",
  },
  FAIL: {
    label: "Data problem",
    icon: ShieldX,
    className: "text-status-critical-foreground",
    tone: "border-status-critical/25 bg-status-critical-soft text-status-critical-foreground",
  },
  INSUFFICIENT_DATA: {
    label: "Insufficient data",
    icon: ShieldQuestion,
    className: "text-muted-foreground",
    tone: "border-dashed border-border bg-transparent text-muted-foreground",
  },
  NOT_ASSESSED: {
    label: "Not assessed",
    icon: ShieldMinus,
    className: "text-muted-foreground",
    tone: "border-dashed border-border bg-transparent text-muted-foreground",
  },
};

export const DIMENSION_LABEL: Record<string, { label: string; question: string }> = {
  freshness: { label: "Freshness", question: "Are the latest values recent enough?" },
  completeness: { label: "Completeness", question: "Were the expected measurements charted?" },
  plausibility: { label: "Plausibility", question: "Could each value be a valid recording?" },
  consistency: { label: "Consistency", question: "Do related measurements agree?" },
  provenance: { label: "Provenance", question: "Is source, unit and timing information complete?" },
};
