/** Mirrors backend `app/risk_prediction/status.py`. No risk scores exist. */
export interface RiskModelStatus {
  available: boolean;
  status: "NOT_AVAILABLE";
  message: string;
  explanation: string;
  candidate_outcome: string;
  outcome_definition_id: string;
  feasibility: {
    dataset: string;
    run_date: string;
    independent_events: number;
    required_events: number;
    gate_passed: boolean;
  };
  documentation: string;
}
