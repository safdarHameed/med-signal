import { Ban, CircleCheck, CircleMinus, TriangleAlert } from "lucide-react";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import type { EvaluationSummary } from "@/types/analytics";

import { Note } from "./bits";

export function EvaluationSection({ data }: { data: EvaluationSummary }) {
  const observations = data.statements.filter((s) => s.kind === "OBSERVATION");
  const limitations = data.statements.filter((s) => s.kind === "LIMITATION");
  const f = data.risk_model.feasibility;
  return (
    <Card className="min-w-0">
      <CardHeader>
        <CardTitle>System evaluation summary</CardTitle>
        <CardDescription>
          What the figures above say about MedSignal&apos;s behaviour. Each statement names the
          metric or document it comes from.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-6 lg:grid-cols-2">
        <section className="flex flex-col gap-3" aria-labelledby="eval-observed">
          <h3 id="eval-observed" className="text-sm font-semibold">
            Observed
          </h3>
          <ul className="flex flex-col gap-2.5">
            {observations.map((s) => (
              <li key={s.id} className="flex gap-2 text-sm" data-statement={s.id}>
                <CircleCheck className="mt-0.5 size-4 shrink-0 text-brand-teal" aria-hidden />
                <span className="min-w-0">
                  {s.text}
                  <span className="mt-0.5 block font-mono text-[10px] text-muted-foreground">
                    from {s.basis.join(", ")}
                  </span>
                </span>
              </li>
            ))}
          </ul>
          <h3 className="mt-2 text-sm font-semibold">Limitations</h3>
          <ul className="flex flex-col gap-2.5">
            {limitations.map((s) => (
              <li key={s.id} className="flex gap-2 text-sm" data-statement={s.id}>
                <TriangleAlert
                  className="mt-0.5 size-4 shrink-0 text-status-warning-foreground"
                  aria-hidden
                />
                <span className="min-w-0">
                  {s.text}
                  <span className="mt-0.5 block font-mono text-[10px] text-muted-foreground">
                    from {s.basis.join(", ")}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        </section>
        <section className="flex flex-col gap-3" aria-labelledby="eval-not-measured">
          <div className="rounded-md border border-l-4 border-l-brand-navy bg-surface/60 px-3 py-2.5 dark:border-l-primary">
            <p className="flex items-center gap-1.5 text-sm font-semibold">
              <Ban className="size-4" aria-hidden /> {data.risk_model.message}
            </p>
            <p className="mt-1 text-xs text-muted-foreground">
              Task 10 feasibility: {f.independent_events} independent outcome events in the
              MIMIC-IV Demo; at least {f.required_events} are needed. No model was trained and no
              risk score is produced. See{" "}
              <code className="font-mono text-[11px]">{data.risk_model.documentation}</code>.
            </p>
          </div>
          <h3 id="eval-not-measured" className="text-sm font-semibold">
            Not measured, and why
          </h3>
          <ul className="flex flex-col divide-y rounded-md border">
            {data.not_measured.map((u) => (
              <li key={u.metric} className="flex gap-2 px-3 py-2 text-sm">
                <CircleMinus className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                <span className="min-w-0">
                  <span className="font-medium">{u.metric}</span>
                  <span className="block text-xs text-muted-foreground">{u.reason}</span>
                </span>
              </li>
            ))}
          </ul>
          <Note>{data.disclaimer}</Note>
        </section>
      </CardContent>
    </Card>
  );
}
