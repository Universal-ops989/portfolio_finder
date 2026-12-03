"use client";

import { Bar, BarChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { cn } from "@/lib/utils";

interface Datum {
  label: string;
  count: number;
}

/**
 * Ranked horizontal bars with the value written beside each bar.
 * One measure, one hue; rows are optionally clickable to drill into the data.
 */
export function BarList({
  data,
  onSelect,
  unit = "portfolios",
}: {
  data: Datum[];
  onSelect?: (label: string) => void;
  unit?: string;
}) {
  const max = Math.max(1, ...data.map((d) => d.count));
  const total = data.reduce((sum, d) => sum + d.count, 0);
  return (
    <ul className="flex flex-col gap-1.5">
      {data.map((d) => {
        const share = total ? Math.round((100 * d.count) / total) : 0;
        const row = (
          <>
            <span className="w-32 shrink-0 truncate text-left text-xs text-muted-foreground group-hover:text-foreground">{d.label}</span>
            <span className="relative h-4 flex-1">
              <span
                className="absolute inset-y-0 left-0 min-w-0.5 rounded-r-[4px] bg-chart-1 transition-opacity group-hover:opacity-80"
                style={{ width: `${(100 * d.count) / max}%` }}
              />
            </span>
            <span className="w-9 shrink-0 text-right text-xs font-medium tabular-nums">{d.count}</span>
          </>
        );
        const title = `${d.label}: ${d.count} ${unit} (${share}%)`;
        return (
          <li key={d.label}>
            {onSelect ? (
              <button type="button" title={title} onClick={() => onSelect(d.label)} className="group flex w-full items-center gap-2 rounded-sm outline-none focus-visible:ring-2 focus-visible:ring-ring">
                {row}
              </button>
            ) : (
              <div title={title} className="group flex items-center gap-2">
                {row}
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function ChartTooltip({
  active,
  payload,
  label,
  unit,
  formatLabel,
}: {
  active?: boolean;
  payload?: { value?: number }[];
  label?: string;
  unit: string;
  formatLabel?: (label: string) => string;
}) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-md bg-popover px-2.5 py-1.5 text-xs text-popover-foreground shadow-md ring-1 ring-foreground/10">
      <div className="text-muted-foreground">{formatLabel && label ? formatLabel(label) : label}</div>
      <div className="font-medium tabular-nums">
        {payload[0].value} {unit}
      </div>
    </div>
  );
}

const AXIS_TICK = { fontSize: 11, fill: "var(--muted-foreground)" } as const;

function ColumnChart({
  data,
  unit,
  tickFormatter,
  labelFormatter,
  className,
  interval,
}: {
  data: Datum[];
  unit: string;
  tickFormatter?: (label: string) => string;
  labelFormatter?: (label: string) => string;
  className?: string;
  interval?: number;
}) {
  return (
    <div className={cn("h-48 w-full", className)}>
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={data} margin={{ top: 8, right: 4, bottom: 0, left: -18 }} barCategoryGap="22%">
          <CartesianGrid vertical={false} stroke="var(--border)" />
          <XAxis dataKey="label" tickLine={false} axisLine={{ stroke: "var(--border)" }} tick={AXIS_TICK} tickFormatter={tickFormatter} interval={interval ?? 0} />
          <YAxis allowDecimals={false} tickLine={false} axisLine={false} tick={AXIS_TICK} width={44} />
          <Tooltip
            cursor={{ fill: "var(--muted)", opacity: 0.6 }}
            content={<ChartTooltip unit={unit} formatLabel={labelFormatter} />}
            isAnimationActive={false}
          />
          <Bar dataKey="count" fill="var(--chart-1)" radius={[4, 4, 0, 0]} maxBarSize={36} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export function ScoreDistributionChart({ data }: { data: Datum[] }) {
  return (
    <ColumnChart
      data={data}
      unit="sites"
      tickFormatter={(label) => label.replace(/\s*\(.*\)/, "")}
    />
  );
}

export function TimelineChart({ data }: { data: { date: string; count: number }[] }) {
  const format = (iso: string, long = false) => {
    const date = new Date(`${iso}T00:00:00`);
    return date.toLocaleDateString(undefined, long ? { weekday: "short", month: "short", day: "numeric" } : { month: "short", day: "numeric" });
  };
  return (
    <ColumnChart
      data={data.map((d) => ({ label: d.date, count: d.count }))}
      unit="portfolios"
      interval={1}
      tickFormatter={(label) => format(label)}
      labelFormatter={(label) => format(label, true)}
    />
  );
}
