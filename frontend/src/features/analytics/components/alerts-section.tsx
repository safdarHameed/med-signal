"use client";

import { FlaskConical, HeartPulse, ShieldQuestion } from "lucide-react";
import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from "recharts";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  ChartContainer,
  ChartLegend,
  ChartLegendContent,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import { CATEGORY_META, PRIORITY_META } from "@/features/alerts/engine-meta";
import { cn } from "@/lib/utils";
import type { AlertAnalytics } from "@/types/analytics";
import type { AlertPriority } from "@/types/clinical";

import { formatAxis, formatCount, formatMinutes, formatRate, formatShare } from "../format";
import { BarList, Explainer, KeyValue, Metric, Note, SectionTitle } from "./bits";

const chartConfig = {
  clinical: { label: "Clinical observation", color: "var(--status-critical)" },
  verification: { label: "Data verification", color: "var(--status-warning)" },
} satisfies ChartConfig;

function TrendChart({ data }: { data: AlertAnalytics }) {
  const replay = data.scope.mode === "REPLAY_HORIZON";
  const rows = data.trend.map((b) => ({
    label: b.open_ended ? `${b.label}+` : b.label,
    clinical: b.clinical,
    verification: b.verification,
    exposure: b.exposure_stay_hours,
  }));
  return (
    <div className="relative">
      <ChartContainer
        config={chartConfig}
        className="aspect-auto h-[240px] w-full"
        role="img"
        aria-label={`Stacked bar chart of ${data.total} alerts by ${replay ? "elapsed replay time" : "time"} and category.`}
      >
        <BarChart data={rows} margin={{ top: 8, right: 8, left: -12, bottom: 0 }} barCategoryGap="18%">
          <CartesianGrid vertical={false} strokeDasharray="3 3" />
          <XAxis dataKey="label" tickLine={false} axisLine={false} tickMargin={8} minTickGap={16} />
          <YAxis allowDecimals={false} tickLine={false} axisLine={false} width={48} tickFormatter={formatAxis} />
          <ChartTooltip
            cursor={{ fillOpacity: 0.4 }}
            content={
              <ChartTooltipContent
                labelFormatter={(label, payload) => {
                  const exposure = (payload?.[0]?.payload as { exposure?: number } | undefined)
                    ?.exposure;
                  return `${label} · ${formatRate(exposure ?? 0)} stay-hours in ICU`;
                }}
              />
            }
          />
          <ChartLegend content={<ChartLegendContent />} />
          <Bar dataKey="clinical" stackId="a" fill="var(--color-clinical)" isAnimationActive={false} />
          <Bar
            dataKey="verification"
            stackId="a"
            fill="var(--color-verification)"
            radius={[3, 3, 0, 0]}
            isAnimationActive={false}
          />
        </BarChart>
      </ChartContainer>
      {data.total === 0 && (
        <p className="pointer-events-none absolute inset-x-0 top-1/3 text-center text-sm text-muted-foreground">
          No alerts were raised in this scope.
        </p>
      )}
    </div>
  );
}

const PRIORITIES: AlertPriority[] = ["CRITICAL", "HIGH", "MEDIUM", "LOW"];

function CategoryPriorityTable({ data }: { data: AlertAnalytics }) {
  const cell = (cat: string, p: AlertPriority) =>
    data.by_category_priority.find((i) => i.key === `${cat}:${p}`)?.count ?? 0;
  const priorities = PRIORITIES.filter(
    (p) => p !== "CRITICAL" || data.by_priority.items.some((i) => i.key === p && i.count > 0),
  );
  const categories = data.by_category.items;
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[340px] text-sm">
        <thead className="text-xs text-muted-foreground">
          <tr className="border-b text-left">
            <th className="py-1.5 pr-2 font-medium">Category</th>
            {priorities.map((p) => (
              <th key={p} className="py-1.5 pr-2 text-right font-medium">
                <span className="inline-flex items-center gap-1">
                  <span className={cn("size-1.5 rounded-full", PRIORITY_META[p].dot)} aria-hidden />
                  {p.charAt(0) + p.slice(1).toLowerCase()}
                </span>
              </th>
            ))}
            <th className="py-1.5 text-right font-medium">Total</th>
          </tr>
        </thead>
        <tbody>
          {categories.map((c) => {
            const meta = CATEGORY_META[c.key as keyof typeof CATEGORY_META];
            const Icon = c.key === "CLINICAL_OBSERVATION" ? HeartPulse : ShieldQuestion;
            return (
              <tr key={c.key} className="border-b last:border-0">
                <td className="py-1.5 pr-2">
                  <span className="inline-flex items-center gap-1.5">
                    <Icon className="size-3.5 text-muted-foreground" aria-hidden />
                    {meta?.label ?? c.label}
                  </span>
                </td>
                {priorities.map((p) => (
                  <td key={p} className="py-1.5 pr-2 text-right tabular">
                    <Metric id={`alerts.cell.${c.key}.${p}`} value={cell(c.key, p)}>
                      {formatCount(cell(c.key, p))}
                    </Metric>
                  </td>
                ))}
                <td className="py-1.5 text-right font-medium tabular">
                  <Metric id={`alerts.category.${c.key}`} value={c.count}>
                    {formatCount(c.count)}
                  </Metric>{" "}
                  <span className="text-xs font-normal text-muted-foreground">
                    ({formatShare(c.share)})
                  </span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

export function AlertsSection({ data }: { data: AlertAnalytics }) {
  const replay = data.basis === "RECONSTRUCTED_REPLAY";
  const lc = data.lifecycle;
  return (
    <Card className="min-w-0">
      <CardHeader>
        <CardTitle className="flex flex-wrap items-center gap-2">
          Alert activity
          <span className="inline-flex items-center gap-1 rounded-full border border-status-warning/50 bg-status-warning-soft px-2 py-0.5 text-[11px] font-medium text-status-warning-foreground">
            <FlaskConical className="size-3" aria-hidden /> Experimental rules · {data.ruleset_version}
          </span>
        </CardTitle>
        <CardDescription>{data.basis_explanation}</CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-5">
        <div className="grid grid-cols-2 gap-2 lg:grid-cols-4">
          <KeyValue label="Alerts raised" hint={replay ? "Raised by each stay's cutoff" : "Raised inside the window"}>
            <Metric id="alerts.total" value={data.total}>
              {formatCount(data.total)}
            </Metric>
          </KeyValue>
          <KeyValue label="Per ICU stay-day" hint="Alerts ÷ stay-days in scope">
            <Metric id="alerts.per_stay_day" value={data.per_stay_day}>
              {formatRate(data.per_stay_day, 2)}
            </Metric>
          </KeyValue>
          <KeyValue label="Stays with an alert" hint={`of ${formatCount(data.scope.stays_included)} stays`}>
            <Metric id="alerts.stays_with_alerts" value={data.stays_with_alerts}>
              {formatCount(data.stays_with_alerts)}
            </Metric>
          </KeyValue>
          <KeyValue
            label="Repeat episodes"
            hint={`Same rule and measurement again, in ${formatCount(data.stays_with_recurrence)} stays`}
          >
            <Metric id="alerts.recurrences" value={data.recurrences}>
              {formatCount(data.recurrences)}
            </Metric>
          </KeyValue>
        </div>

        <div className="flex flex-col gap-2">
          <SectionTitle
            hint={
              replay
                ? `Alerts by elapsed time since admission when raised, ${formatMinutes(data.bucket_minutes)} buckets. Later buckets include fewer stays (shorter stays have ended).`
                : `Alerts by time raised (UTC), ${formatMinutes(data.bucket_minutes)} buckets.`
            }
          >
            Alerts over {replay ? "replay time" : "time"}
          </SectionTitle>
          <TrendChart data={data} />
        </div>

        <div className="grid gap-5 lg:grid-cols-2">
          <div className="flex flex-col gap-2">
            <SectionTitle hint="Priority is software review order when raised, not clinical triage. Data-verification alerts are never high priority.">
              Category and priority
            </SectionTitle>
            <CategoryPriorityTable data={data} />
            <Explainer>
              Clinical observation alerts mean a measurement met an experimental rule. Data
              verification alerts mean a measurement or data stream needs checking; they say
              nothing about the patient&apos;s condition.
            </Explainer>
          </div>
          <div className="flex flex-col gap-2">
            <SectionTitle hint={`Rate per stay-day in brackets.`}>Most frequent rules</SectionTitle>
            <BarList
              items={data.by_rule.slice(0, 7).map((r) => ({
                key: r.rule_id,
                label: (
                  <>
                    <span className="font-mono text-[11px]">{r.rule_id}</span>
                    <span className="text-muted-foreground"> ({formatRate(r.per_stay_day, 2)}/day)</span>
                  </>
                ),
                count: r.count,
                barClass:
                  r.category === "CLINICAL_OBSERVATION" ? "bg-status-critical/70" : "bg-status-warning/80",
              }))}
              metricPrefix="alerts.rule"
              showShare={false}
              empty="No alerts in this scope."
            />
          </div>
        </div>

        <div className="grid gap-5 lg:grid-cols-2">
          <div className="flex flex-col gap-2">
            <SectionTitle hint="How far the data behind each alert can be relied on, labelled by the engine.">
              Evidence state
            </SectionTitle>
            <BarList
              items={data.by_evidence_state.items.filter((i) => i.count > 0)}
              metricPrefix="alerts.evidence"
              barClass="bg-brand-navy/50 dark:bg-primary/60"
              empty="No alerts in this scope."
            />
          </div>
          <div className="flex flex-col gap-2">
            <SectionTitle hint={replay ? "As of each stay's cutoff." : "Latest persisted state."}>
              Rule condition
            </SectionTitle>
            <BarList
              items={data.condition_state.items}
              metricPrefix="alerts.condition"
              barClass="bg-status-neutral/70"
              empty="No alerts in this scope."
            />
            <Explainer>
              Median time from raise to the condition clearing:{" "}
              <span className="font-medium text-foreground">
                {formatMinutes(data.condition_duration.median_minutes)}
              </span>{" "}
              (90th pct {formatMinutes(data.condition_duration.p90_minutes)}). This describes the
              data, not a response time.
              {data.suppressed_transient !== null && (
                <>
                  {" "}
                  <Metric id="alerts.suppressed_transient" value={data.suppressed_transient}>
                    {formatCount(data.suppressed_transient)}
                  </Metric>{" "}
                  transient conditions cleared before the rule&apos;s minimum duration and never
                  became alerts.
                </>
              )}
            </Explainer>
          </div>
        </div>

        <div
          className={cn(
            "flex flex-col gap-2 rounded-md border px-3 py-2.5",
            lc.available ? "bg-surface/50" : "border-dashed bg-muted/40",
          )}
        >
          <SectionTitle>Acknowledgement and resolution</SectionTitle>
          <p className="text-xs leading-relaxed text-muted-foreground">{lc.explanation}</p>
          {lc.available && (
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {lc.statuses.map((s) => (
                <KeyValue key={s.key} label={s.label}>
                  <Metric id={`alerts.status.${s.key}`} value={s.count}>
                    {formatCount(s.count)}
                  </Metric>
                </KeyValue>
              ))}
              <KeyValue label="Time to acknowledge" hint={`median of ${formatCount(lc.acknowledged)}`}>
                {formatMinutes(lc.time_to_acknowledge?.median_minutes)}
              </KeyValue>
              <KeyValue label="Time to resolve" hint={`median of ${formatCount(lc.resolved)}`}>
                {formatMinutes(lc.time_to_resolve?.median_minutes)}
              </KeyValue>
            </div>
          )}
        </div>

        <div className="flex flex-col gap-1.5 border-t pt-3">
          {data.notes.map((n) => (
            <Note key={n}>{n}</Note>
          ))}
        </div>
      </CardContent>
    </Card>
  );
}
