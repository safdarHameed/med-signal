import type { SourceDataset } from "@/types/clinical";

/** Mirrors backend app/ai_assistant/schemas.py. */
export type AssistantMode = "LIVE" | "REPLAY" | "GENERAL";

export interface AssistantContextRequest {
  mode: AssistantMode;
  stay_id?: string;
  elapsed_seconds?: number;
  alert_id?: string;
  episode_id?: string;
  lookback_minutes?: number;
}

export interface AskRequest {
  question: string;
  session_id?: string;
  context: AssistantContextRequest;
}

export type EvidenceKind =
  | "stay"
  | "observation"
  | "change"
  | "alert"
  | "quality"
  | "treatment"
  | "rule"
  | "model_status"
  | "platform";

export interface EvidenceLink {
  target: "alert" | "replay" | "live" | "rules" | "risk_model";
  alert_id: string | null;
  stay_id: string | null;
  elapsed_seconds: number | null;
  observation_id: string | null;
  rule_id: string | null;
}

export interface EvidenceItem {
  ref: string;
  kind: EvidenceKind;
  title: string;
  detail: string;
  time_label: string | null;
  elapsed_seconds: number | null;
  source_dataset: SourceDataset | null;
  link: EvidenceLink | null;
  cited: boolean;
}

export type PointKind = "FACT" | "INTERPRETATION" | "UNAVAILABLE" | "UNSUPPORTED";

export interface AnswerPoint {
  kind: PointKind;
  text: string;
  refs: string[];
  note: string | null;
}

export type UnavailableReason =
  | "PROVIDER_NOT_CONFIGURED"
  | "PRIVACY_POLICY"
  | "PROVIDER_TIMEOUT"
  | "PROVIDER_ERROR"
  | "INVALID_PROVIDER_RESPONSE"
  | "OUTPUT_WITHHELD";

export interface AssistantAnswer {
  session_id: string;
  turn: number;
  question: string;
  created_at: string;
  status: "ANSWERED" | "EVIDENCE_ONLY" | "DECLINED";
  answer_source: "LANGUAGE_MODEL" | "MEDSIGNAL";
  unavailable_reason: UnavailableReason | null;
  message: string | null;
  intents: string[];
  /** Stated by MedSignal from its own records (deterministic, not AI-generated). */
  key_facts: AnswerPoint[];
  /** AI explanation (validated); null when none is shown. */
  answer: string | null;
  points: AnswerPoint[];
  missing_information: string[];
  evidence: EvidenceItem[];
  safety_notes: string[];
  time_context: {
    mode: AssistantMode;
    evaluated_elapsed_seconds: number | null;
    as_of: string | null;
    lookback_seconds: number | null;
    description: string;
  };
  privacy: {
    source_dataset: SourceDataset | null;
    simulated: boolean;
    sent_to_provider: boolean;
    provider_locality: string | null;
    policy: string;
  };
  validation: {
    unsupported_points: number;
    removed_references: number;
    withheld: boolean;
    notes: string[];
  };
  disclaimer: string;
}

export interface AssistantStatus {
  available: boolean;
  provider: string;
  model: string | null;
  locality: string;
  unavailable_reason: string | null;
  external_data_policy: string;
  datasets_permitted: SourceDataset[];
  max_question_chars: number;
  max_turns_per_session: number;
  session_ttl_seconds: number;
  disclaimer: string;
}
