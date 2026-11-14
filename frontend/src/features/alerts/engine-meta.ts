import {
  CircleCheck,
  CircleDot,
  CircleHelp,
  HeartPulse,
  ShieldQuestion,
  type LucideIcon,
} from "lucide-react";

import type {
  AlertCategory,
  AlertPriority,
  AlertStatus,
  EvidenceState,
} from "@/types/clinical";

/**
 * Alert-engine presentation. Clinical observation alerts and data-verification alerts use
 * deliberately different visual languages: clinical = heart-pulse icon, solid rose accent;
 * data verification = shield icon, dashed amber/neutral accent (shields are reserved for
 * data reliability across MedSignal).
 */
export const CATEGORY_META: Record<
  AlertCategory,
  {
    label: string;
    short: string;
    icon: LucideIcon;
    accent: string;
    badge: string;
    hint: string;
  }
> = {
  CLINICAL_OBSERVATION: {
    label: "Clinical observation",
    short: "Clinical",
    icon: HeartPulse,
    accent: "border-l-4 border-l-status-critical",
    badge:
      "border-status-critical/30 bg-status-critical-soft text-status-critical-foreground",
    hint: "An available measurement met a configured review rule. Not a diagnosis.",
  },
  DATA_VERIFICATION: {
    label: "Data verification",
    short: "Data",
    icon: ShieldQuestion,
    accent: "border-l-4 border-dashed border-l-status-warning",
    badge:
      "border-dashed border-status-warning/50 bg-status-warning-soft text-status-warning-foreground",
    hint: "A measurement or data stream needs checking. Says nothing about the patient's condition.",
  },
};

/** Software review priority. Not clinical triage. */
export const PRIORITY_META: Record<
  AlertPriority,
  { label: string; dot: string }
> = {
  CRITICAL: {
    label: "Critical (legacy demo label)",
    dot: "bg-status-critical",
  },
  HIGH: { label: "High review priority", dot: "bg-status-critical" },
  MEDIUM: { label: "Moderate review priority", dot: "bg-status-warning" },
  LOW: { label: "Low review priority", dot: "bg-status-neutral" },
};

export const EVIDENCE_META: Record<
  EvidenceState,
  { label: string; detail: string; icon: LucideIcon; tone: string }
> = {
  CLINICAL_CONCERN: {
    label: "Possible concern: review",
    detail: "The triggering values have no data-quality problems.",
    icon: CircleDot,
    tone: "text-status-critical-foreground",
  },
  MEASUREMENT_NEEDS_VERIFICATION: {
    label: "Verify the measurement",
    detail:
      "The rule was met, but the triggering value has a quality issue. Priority is not lowered; confirm the measurement.",
    icon: ShieldQuestion,
    tone: "text-status-warning-foreground",
  },
  INSUFFICIENT_INFORMATION: {
    label: "Insufficient information",
    detail:
      "A triggering value is physiologically implausible, so the data cannot support this conclusion.",
    icon: CircleHelp,
    tone: "text-muted-foreground",
  },
  DATA_PROBLEM: {
    label: "Data problem",
    detail: "About the data, not the patient.",
    icon: ShieldQuestion,
    tone: "text-status-warning-foreground",
  },
};

export const STATUS_META: Record<
  AlertStatus,
  { label: string; className: string }
> = {
  NEW: { label: "New", className: "bg-brand-teal-soft text-foreground" },
  ACKNOWLEDGED: {
    label: "Acknowledged",
    className: "bg-muted text-foreground",
  },
  RESOLVED: {
    label: "Resolved",
    className: "bg-status-ok-soft text-status-ok-foreground",
  },
  DISMISSED: {
    label: "Dismissed",
    className: "bg-muted text-muted-foreground",
  },
};

export const CLEARED_ICON = CircleCheck;

export const SIMULATED_LABEL = "VIRTUAL HOSPITAL · SIMULATED DATA";
