import type {
  AssistantAnswer,
  EvidenceItem,
  PointKind,
  UnavailableReason,
} from "@/types/assistant";

export const POINT_META: Record<PointKind, { label: string; className: string }> = {
  FACT: {
    label: "Fact",
    className: "border-brand-teal/40 bg-brand-teal/10 text-foreground",
  },
  INTERPRETATION: {
    label: "Interpretation",
    className: "border-brand-navy/30 bg-brand-navy/5 text-foreground dark:border-primary/40",
  },
  UNAVAILABLE: {
    label: "Not available",
    className: "border-border bg-muted text-muted-foreground",
  },
  UNSUPPORTED: {
    label: "Unsupported",
    className:
      "border-dashed border-status-critical/50 bg-status-critical-soft text-status-critical-foreground",
  },
};

export const STATUS_META: Record<
  AssistantAnswer["status"],
  { label: string; className: string }
> = {
  ANSWERED: {
    label: "MedSignal facts + validated AI explanation",
    className: "border-brand-teal/40 text-foreground",
  },
  EVIDENCE_ONLY: {
    label: "MedSignal facts only · no AI text",
    className: "border-status-warning/50 text-foreground",
  },
  DECLINED: {
    label: "Outside MedSignal's scope",
    className: "border-border text-muted-foreground",
  },
};

export const REASON_TITLE: Record<UnavailableReason, string> = {
  PROVIDER_NOT_CONFIGURED: "AI provider not configured",
  PRIVACY_POLICY: "Kept local by the privacy policy",
  PROVIDER_TIMEOUT: "AI provider timed out",
  PROVIDER_ERROR: "AI provider unavailable",
  INVALID_PROVIDER_RESPONSE: "AI reply could not be validated",
  OUTPUT_WITHHELD: "Generated text withheld",
};

export const KIND_LABEL: Record<EvidenceItem["kind"], string> = {
  stay: "Stay",
  observation: "Observation",
  change: "Change",
  alert: "Alert",
  quality: "Data quality",
  treatment: "Treatment",
  rule: "Alert rule",
  model_status: "Model status",
  platform: "MedSignal",
};

/** Safe in-app link for an evidence item (MedSignal ids only). */
export function evidenceHref(item: EvidenceItem): string | null {
  const link = item.link;
  if (!link) return null;
  const q = (params: Record<string, string | number | null | undefined>) =>
    new URLSearchParams(
      Object.entries(params)
        .filter(([, v]) => v !== null && v !== undefined)
        .map(([k, v]) => [k, String(v)]),
    ).toString();
  switch (link.target) {
    case "alert":
      return link.alert_id ? `/alerts?${q({ alert: link.alert_id })}` : null;
    case "replay":
      return link.stay_id
        ? `/replay?${q({ stay: link.stay_id, t: link.elapsed_seconds })}`
        : null;
    case "live":
      return link.stay_id ? `/virtual-hospital?${q({ stay: link.stay_id })}` : null;
    case "risk_model":
      return "/";
    default:
      return null;
  }
}

export const SUGGESTIONS: Record<"PATIENT" | "ALERT" | "GENERAL", string[]> = {
  PATIENT: [
    "Summarize this patient's recent observations.",
    "What changed during the last hour?",
    "Which measurements need verification?",
    "What information is missing?",
    "Why was this alert generated?",
  ],
  ALERT: [
    "Why was this alert generated?",
    "What happened before this alert?",
    "Does this alert prove the patient is deteriorating?",
    "Which measurements need verification?",
  ],
  GENERAL: [
    "Explain the difference between the clinical alert and data-verification alert.",
    "What data sources does MedSignal use?",
    "Is a clinical prediction model available?",
    "What are MedSignal's limitations?",
  ],
};
