import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import type { DelayStats, QualityAnalytics } from "@/types/analytics";
import type { ObservationType } from "@/types/clinical";

import { formatCount, formatMinutes, formatShare } from "../format";
import { BarList, Explainer, KeyValue, Metric, Note, SectionTitle, StatusBar } from "./bits";

const TYPE_LABEL: Record<ObservationType, string> = {
  HEART_RATE: "Heart rate",
  RESPIRATORY_RATE: "Respiratory rate",
  OXYGEN_SATURATION: "SpO2",
  SYSTOLIC_BLOOD_PRESSURE: "Systolic BP",
  DIASTOLIC_BLOOD_PRESSURE: "Diastolic BP",
  MEAN_ARTERIAL_PRESSURE: "Mean arterial pressure",
  TEMPERATURE: "Temperature",
};

const SEVERITY_CLASS = {
  FAIL: "border-status-critical/30 bg-status-critical-soft text-status-critical-foreground",
  WARNING: "border-status-warning/40 bg-status-warning-soft text-status-warning-foreground",
  INFO: "border-border bg-muted text-muted-foreground",
} as const;

function Severity({ value }: { value: keyof typeof SEVERITY_CLASS }) {
  return (
    <span
      className={cn(
        "shrink-0 rounded border px-1 py-px text-[10px] font-semibold tracking-wide uppercase",
        SEVERITY_CLASS[value],
      )}
    >
      {value === "INFO" ? "context" : value.toLowerCase()}
    </span>
  );
}

function delay(d: DelayStats | null) {
  if (!d || d.observations === 0) return "—";
  return `${formatMinutes(d.median_minutes)} median · ${formatMinutes(d.p90_minutes)} p90`;
}

export function QualitySection({ data }: { data: QualityAnalytics }) {
  const n = data.checkpoints;
  return (
    <Card className="min-w-0">
      <CardHeader>
        <CardTitle>Data quality</CardTitle>
        <CardDescription>
          Results of MedSignal&apos;s existing data-quality engine, checked once per stay-hour
          with only the data available at that time.
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-5">
        <div className="flex flex-col gap-2">
          <SectionTitle
            hint={
              <>
                <Metric id="quality.checkpoints" value={n}>
                  {formatCount(n)}
                </Metric>{" "}
                hourly checkpoints. Overall = the most severe status among the assessed
                dimensions.
              </>
            }
          >
            Overall status
          </SectionTitle>
          {n === 0 ? (
            <p className="text-sm text-muted-foreground">
              No whole stay-hour falls inside this scope, so nothing was assessed.
            </p>
          ) : (
            <StatusBar statuses={data.overall} metricPrefix="quality.overall" />
          )}
        </div>

        <div className="flex flex-col gap-2">
          <SectionTitle hint="Share of checkpoints at which each dimension had a WARNING or FAIL finding.">
            By dimension
          </SectionTitle>
          <ul className="flex flex-col divide-y rounded-md border">
            {data.dimensions.map((d) => {
              const top = d.findings.filter((f) => f.severity !== "INFO").slice(0, 2);
              return (
                <li key={d.dimension} className="flex flex-col gap-1 px-3 py-2">
                  <div className="flex items-baseline justify-between gap-3">
                    <span className="text-sm font-medium">{d.label}</span>
                    <span className="shrink-0 text-xs text-muted-foreground">
                      <Metric
                        id={`quality.dimension.${d.dimension}.flagged`}
                        value={d.checkpoints_flagged}
                        className="font-medium text-foreground"
                      >
                        {formatShare(n ? d.checkpoints_flagged / n : null)}
                      </Metric>{" "}
                      flagged
                    </span>
                  </div>
                  <Explainer>{d.description}</Explainer>
                  {top.map((f) => (
                    <span key={f.rule_id} className="flex items-center gap-1.5 text-xs">
                      <Severity value={f.severity} />
                      <span className="min-w-0 truncate">{f.label}</span>
                      <span className="ml-auto shrink-0 text-muted-foreground tabular">
                        {formatCount(f.checkpoints)}
                      </span>
                    </span>
                  ))}
                </li>
              );
            })}
          </ul>
        </div>

        <div className="flex flex-col gap-2">
          <SectionTitle hint="Measurement and reason most often flagged (stay-hours). Findings mark data for review; they do not show a value was wrong.">
            Most frequently flagged
          </SectionTitle>
          <BarList
            items={data.top_flagged.slice(0, 6).map((f) => ({
              key: `${f.observation_type}.${f.rule_id}`,
              label: (
                <>
                  <span className="font-medium">{TYPE_LABEL[f.observation_type]}</span>
                  <span className="text-muted-foreground"> · {f.label}</span>
                </>
              ),
              count: f.checkpoints,
              share: n ? f.checkpoints / n : null,
              barClass: f.severity === "FAIL" ? "bg-status-critical/70" : "bg-status-warning/80",
            }))}
            metricPrefix="quality.top"
            empty="No measurement was flagged in this scope."
          />
        </div>

        <div className="flex flex-col gap-2">
          <SectionTitle hint="Three different clocks, kept separate.">Timing</SectionTitle>
          <div className="grid gap-2 sm:grid-cols-2">
            <KeyValue
              label="Availability delay"
              hint="Charted → first visible to MedSignal"
            >
              {delay(data.timing.availability_delay)}
            </KeyValue>
            <KeyValue
              label="Recording delay"
              hint="Charted → recorded in the source (where the source states it)"
            >
              {delay(data.timing.recording_delay)}
            </KeyValue>
            {data.timing.receipt_delay && (
              <KeyValue label="Receipt delay" hint="Charted → received by MedSignal (live feed)">
                {delay(data.timing.receipt_delay)}
              </KeyValue>
            )}
            <KeyValue
              label="Availability inferred"
              hint="No source recording time; charted time used"
            >
              <Metric id="quality.availability_inferred" value={data.timing.availability_inferred}>
                {formatCount(data.timing.availability_inferred)}
              </Metric>
            </KeyValue>
          </div>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[320px] text-xs">
              <caption className="pb-1 text-left text-[11px] text-muted-foreground">
                Measurement age at checkpoints: time since the freshest value was charted.
              </caption>
              <thead className="text-muted-foreground">
                <tr className="border-b text-left">
                  <th className="py-1 pr-2 font-medium">Measurement</th>
                  <th className="py-1 pr-2 text-right font-medium">Median age</th>
                  <th className="py-1 pr-2 text-right font-medium">90th pct</th>
                  <th className="py-1 text-right font-medium">Checkpoints</th>
                </tr>
              </thead>
              <tbody>
                {data.measurement_age.map((a) => (
                  <tr key={a.observation_type} className="border-b last:border-0">
                    <td className="py-1 pr-2">{TYPE_LABEL[a.observation_type]}</td>
                    <td className="py-1 pr-2 text-right tabular">{formatMinutes(a.median_minutes)}</td>
                    <td className="py-1 pr-2 text-right tabular">{formatMinutes(a.p90_minutes)}</td>
                    <td className="py-1 text-right tabular">{formatCount(a.checkpoints_with_value)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>

        <div className="flex flex-col gap-1">
          <SectionTitle hint="Every observation in scope checked once against the plausibility screening bounds (not clinical ranges).">
            Value screening
          </SectionTitle>
          <p className="text-sm">
            <Metric id="quality.screening.flagged" value={data.screening.flagged} className="font-semibold">
              {formatCount(data.screening.flagged)}
            </Metric>{" "}
            of{" "}
            <Metric id="quality.screening.screened" value={data.screening.screened}>
              {formatCount(data.screening.screened)}
            </Metric>{" "}
            observations flagged for verification (
            {formatShare(data.screening.screened ? data.screening.flagged / data.screening.screened : null, 2)}
            ).
          </p>
          {data.screening.by_rule.length > 0 && (
            <p className="text-xs text-muted-foreground">
              {data.screening.by_rule.map((r) => `${r.label}: ${formatCount(r.count)}`).join(" · ")}
            </p>
          )}
        </div>

        <div className="flex flex-col gap-1.5 border-t pt-3">
          {data.notes.slice(2).map((note) => (
            <Note key={note}>{note}</Note>
          ))}
          {data.not_reported.map((u) => (
            <Note key={u.metric}>
              <span className="font-medium text-foreground">Not reported: {u.metric}.</span>{" "}
              {u.reason}
            </Note>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}
