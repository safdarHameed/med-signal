"use client";

import { useState } from "react";
import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from "recharts";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import {
  ChartContainer,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { DataOverview } from "@/types/analytics";

import { formatAxis, formatCount, formatMinutes, formatRate } from "../format";
import { BarList, Explainer, KeyValue, Metric, Note, SectionTitle } from "./bits";

const toggleClass =
  "text-xs data-pressed:bg-brand-navy data-pressed:text-white dark:data-pressed:bg-primary dark:data-pressed:text-primary-foreground";

type Basis = "availability" | "charted";

const chartConfig = {
  value: { label: "Observations", color: "var(--chart-2)" },
} satisfies ChartConfig;

function VolumeChart({ data, basis }: { data: DataOverview; basis: Basis }) {
  const rows = data.volume.map((b) => ({
    label: b.open_ended ? `${b.label}+` : b.label,
    value: basis === "availability" ? b.by_availability : b.by_charted_time,
    exposure: b.exposure_stay_hours,
  }));
  const total = rows.reduce((s, r) => s + r.value, 0);
  const replay = data.scope.mode === "REPLAY_HORIZON";
  return (
    <div className="relative">
      <ChartContainer
        config={chartConfig}
        className="aspect-auto h-[220px] w-full"
        role="img"
        aria-label={`Bar chart of ${total} observations by ${basis === "availability" ? "availability" : "charted"} time, in ${formatMinutes(data.bucket_minutes)} buckets.`}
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
                  const prefix = replay ? "Elapsed since admission" : "Window bucket (UTC)";
                  return `${prefix}: ${label} · ${formatRate(exposure ?? 0)} stay-hours in ICU`;
                }}
              />
            }
          />
          <Bar dataKey="value" fill="var(--color-value)" radius={[3, 3, 0, 0]} isAnimationActive={false} />
        </BarChart>
      </ChartContainer>
      {total === 0 && (
        <p className="pointer-events-none absolute inset-x-0 top-1/3 text-center text-sm text-muted-foreground">
          No observations in this scope.
        </p>
      )}
    </div>
  );
}

export function OverviewSection({ data }: { data: DataOverview }) {
  const [basis, setBasis] = useState<Basis>("availability");
  const replay = data.scope.mode === "REPLAY_HORIZON";
  return (
    <Card className="min-w-0">
      <CardHeader>
        <CardTitle>Data received</CardTitle>
        <CardDescription>
          Observations MedSignal could see inside this scope (replay availability rule).
        </CardDescription>
      </CardHeader>
      <CardContent className="flex flex-col gap-5">
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
          <KeyValue label="Observations per stay-day" hint="Observations ÷ ICU stay-days in scope">
            <Metric id="overview.observations_per_stay_day" value={data.observations_per_stay_day}>
              {formatRate(data.observations_per_stay_day)}
            </Metric>
          </KeyValue>
          <KeyValue
            label="Excluded: available later"
            hint={replay ? "Became visible after the horizon or discharge" : "Received after discharge"}
          >
            <Metric
              id="overview.excluded_available_after_cutoff"
              value={data.excluded_available_after_cutoff}
            >
              {formatCount(data.excluded_available_after_cutoff)}
            </Metric>
          </KeyValue>
          <KeyValue
            label={replay ? "Charted before admission" : "Charted before window"}
            hint="Included; counted by availability"
          >
            <Metric id="overview.charted_before_origin" value={data.charted_before_origin}>
              {formatCount(data.charted_before_origin)}
            </Metric>
          </KeyValue>
        </div>

        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap items-end justify-between gap-2">
            <SectionTitle
              hint={
                replay
                  ? `Elapsed time since each stay's ICU admission, ${formatMinutes(data.bucket_minutes)} buckets.`
                  : `Wall-clock time (UTC) in the window, ${formatMinutes(data.bucket_minutes)} buckets.`
              }
            >
              Observation volume over {replay ? "replay time" : "time"}
            </SectionTitle>
            <ToggleGroup
              value={[basis]}
              onValueChange={(v) => v[0] && setBasis(v[0] as Basis)}
              variant="outline"
              size="sm"
              aria-label="Count observations by"
            >
              <ToggleGroupItem value="availability" className={toggleClass}>
                When available
              </ToggleGroupItem>
              <ToggleGroupItem value="charted" className={toggleClass}>
                When charted
              </ToggleGroupItem>
            </ToggleGroup>
          </div>
          <VolumeChart data={data} basis={basis} />
          <Explainer>
            <strong className="font-medium text-foreground">Charted time</strong> is when a
            measurement was taken. <strong className="font-medium text-foreground">Available</strong>{" "}
            is when MedSignal could first see it (the later of charted, recorded and received
            time). Replay never shows a value before it was available.
          </Explainer>
        </div>

        <div className="grid gap-5 sm:grid-cols-2">
          <div className="flex flex-col gap-2">
            <SectionTitle hint="Share of observations in scope.">By measurement</SectionTitle>
            <BarList
              items={data.by_type.items}
              metricPrefix="overview.by_type"
              empty="No observations in this scope."
            />
          </div>
          <div className="flex flex-col gap-2">
            <SectionTitle hint="Method as stated by the source; never inferred.">
              By measurement method
            </SectionTitle>
            <BarList items={data.by_method.items} metricPrefix="overview.by_method" barClass="bg-brand-navy/50 dark:bg-primary/60" empty="No observations in this scope." />
            <div className="mt-2 flex flex-col gap-1">
              <span className="text-[11px] font-medium text-muted-foreground">Feed</span>
              {data.by_source_feed.items.length ? (
                data.by_source_feed.items.map((f) => (
                  <span key={f.key} className="text-xs text-foreground/90">
                    {f.label} · {formatCount(f.count)}
                  </span>
                ))
              ) : (
                <span className="text-xs text-muted-foreground">—</span>
              )}
            </div>
          </div>
        </div>
        {data.notes.slice(2).map((n) => (
          <Note key={n}>{n}</Note>
        ))}
      </CardContent>
    </Card>
  );
}
