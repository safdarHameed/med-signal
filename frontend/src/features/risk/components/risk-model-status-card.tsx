"use client";

import { CircleSlash } from "lucide-react";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { useAsyncResource } from "@/hooks/use-async-resource";
import { getRiskModelStatus } from "@/services/risk-model";

const FALLBACK = "Clinical prediction model not available — insufficient validated training data.";

/**
 * Honest clinical-risk state. MedSignal has no validated prediction model, so no risk score
 * is ever shown; this card says so and explains why. Deliberately separate from (and never
 * derived from) the data-reliability card.
 */
export function RiskModelStatusCard() {
  const status = useAsyncResource("risk-model-status", (signal) => getRiskModelStatus(signal));
  const s = status.data;
  return (
    <Card className="min-w-0 border-dashed">
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <CircleSlash className="size-4 text-muted-foreground" aria-hidden />
          Clinical risk
        </CardTitle>
        <CardDescription>{s?.message ?? FALLBACK}</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-1.5 text-xs text-muted-foreground">
        {s ? (
          <>
            <p>{s.explanation}</p>
            <p>
              Candidate outcome studied: {s.candidate_outcome}. Feasibility ({s.feasibility.dataset}
              ): {s.feasibility.independent_events} independent events of{" "}
              {s.feasibility.required_events} required. See {s.documentation}.
            </p>
          </>
        ) : (
          <p>
            No risk score is calculated. Data reliability describes measurements, not the
            patient&apos;s risk.
          </p>
        )}
      </CardContent>
    </Card>
  );
}
