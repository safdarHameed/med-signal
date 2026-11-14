"use client";

import { Bar, BarChart, CartesianGrid, XAxis, YAxis } from "recharts";

import {
  ChartContainer,
  ChartLegend,
  ChartLegendContent,
  ChartTooltip,
  ChartTooltipContent,
  type ChartConfig,
} from "@/components/ui/chart";
import { ALERT_CATEGORIES, ALERT_CATEGORY_META } from "@/features/alerts/alert-category";
import { formatUtcWeekday } from "@/lib/format";
import type { AlertTrendPoint } from "@/types/dashboard";

const chartConfig = Object.fromEntries(
  ALERT_CATEGORIES.map((c) => [
    c,
    { label: ALERT_CATEGORY_META[c].shortLabel, color: ALERT_CATEGORY_META[c].chartColor },
  ]),
) satisfies ChartConfig;

export function AlertActivityChart({ data }: { data: readonly AlertTrendPoint[] }) {
  const rows = data.map((p) => ({ label: formatUtcWeekday(p.day), day: p.day, ...p.by_type }));
  const total = data.reduce((sum, p) => sum + p.total, 0);

  return (
    <div className="relative">
      <ChartContainer
        config={chartConfig}
        className="aspect-auto h-[260px] w-full"
        role="img"
        aria-label={`Stacked bar chart of alerts triggered per day over the last ${data.length} days, by category. ${total} alerts in total.`}
      >
        <BarChart data={rows} margin={{ top: 8, right: 8, left: -12, bottom: 0 }} barCategoryGap="28%">
          <CartesianGrid vertical={false} strokeDasharray="3 3" />
          <XAxis dataKey="label" tickLine={false} axisLine={false} tickMargin={8} />
          <YAxis
            allowDecimals={false}
            tickLine={false}
            axisLine={false}
            width={40}
            label={{
              value: "Alerts",
              angle: -90,
              position: "insideLeft",
              offset: 18,
              className: "fill-muted-foreground text-[11px]",
            }}
          />
          <ChartTooltip
            cursor={{ fillOpacity: 0.5 }}
            content={
              <ChartTooltipContent
                labelFormatter={(_, payload) => {
                  const day = (payload?.[0]?.payload as { day?: string } | undefined)?.day;
                  return day ? `${formatUtcWeekday(day)} ${day} (UTC)` : "";
                }}
              />
            }
          />
          <ChartLegend content={<ChartLegendContent />} />
          {ALERT_CATEGORIES.map((c, i) => (
            <Bar
              key={c}
              dataKey={c}
              stackId="alerts"
              isAnimationActive={false}
              fill={`var(--color-${c})`}
              radius={i === ALERT_CATEGORIES.length - 1 ? [3, 3, 0, 0] : 0}
            />
          ))}
        </BarChart>
      </ChartContainer>
      {total === 0 && (
        <p className="pointer-events-none absolute inset-x-0 top-1/3 text-center text-sm text-muted-foreground">
          No alerts were triggered in this period.
        </p>
      )}
    </div>
  );
}
