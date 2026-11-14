import {
  ClipboardClock,
  HeartPulse,
  Info,
  ScanSearch,
  Siren,
  type LucideIcon,
} from "lucide-react";

import { ALERT_TYPES, type AlertType } from "@/types/clinical";

export interface AlertCategoryMeta {
  label: string;
  shortLabel: string;
  icon: LucideIcon;
  /** Clinical alerts vs data-quality alerts are visually distinct. */
  kind: "clinical" | "data";
  iconClass: string;
  tileClass: string;
  badgeClass: string;
  chartColor: string;
}

export const ALERT_CATEGORY_META: Record<AlertType, AlertCategoryMeta> = {
  URGENT_CLINICAL_REVIEW: {
    label: "Urgent Clinical Review",
    shortLabel: "Urgent review",
    icon: Siren,
    kind: "clinical",
    iconClass: "text-status-critical",
    tileClass: "bg-status-critical-soft text-status-critical-foreground",
    badgeClass:
      "border-status-critical/25 bg-status-critical-soft text-status-critical-foreground",
    chartColor: "var(--status-critical)",
  },
  OBSERVATION_REVIEW: {
    label: "Observation Review",
    shortLabel: "Observation review",
    icon: HeartPulse,
    kind: "clinical",
    iconClass: "text-status-critical",
    tileClass: "bg-status-critical-soft text-status-critical-foreground",
    badgeClass:
      "border-status-critical/25 bg-status-critical-soft text-status-critical-foreground",
    chartColor: "var(--status-critical)",
  },
  MEASUREMENT_VERIFICATION: {
    label: "Measurement Verification",
    shortLabel: "Verification",
    icon: ScanSearch,
    kind: "data",
    iconClass: "text-status-warning-foreground",
    tileClass: "bg-status-warning-soft text-status-warning-foreground",
    badgeClass:
      "border-status-warning/35 bg-status-warning-soft text-status-warning-foreground",
    chartColor: "var(--status-warning)",
  },
  OBSERVATION_UPDATE_REQUIRED: {
    label: "Observation Update Required",
    shortLabel: "Update required",
    icon: ClipboardClock,
    kind: "data",
    iconClass: "text-status-neutral-foreground",
    tileClass: "bg-status-neutral-soft text-status-neutral-foreground",
    badgeClass:
      "border-status-neutral/30 bg-status-neutral-soft text-status-neutral-foreground",
    chartColor: "var(--chart-3)",
  },
  INFORMATIONAL: {
    label: "Informational",
    shortLabel: "Informational",
    icon: Info,
    kind: "data",
    iconClass: "text-muted-foreground",
    tileClass: "bg-muted text-muted-foreground",
    badgeClass: "border-border bg-muted text-muted-foreground",
    chartColor: "var(--chart-4)",
  },
};

export const ALERT_CATEGORIES: readonly AlertType[] = ALERT_TYPES;
