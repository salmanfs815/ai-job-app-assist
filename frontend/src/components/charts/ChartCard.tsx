import type { ReactNode } from "react";
import { Bar, BarChart, CartesianGrid, LabelList, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";

import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { cn } from "@/lib/utils";

export interface ChartRow {
  label: string;
  value: number;
}

const TICK = { fill: "var(--muted-foreground)", fontSize: 12 };
const TOOLTIP = {
  cursor: { fill: "var(--muted)" },
  contentStyle: {
    background: "var(--popover)",
    border: "1px solid var(--border)",
    borderRadius: "var(--radius-md)",
    color: "var(--popover-foreground)",
    fontSize: 12,
  },
  itemStyle: { color: "var(--popover-foreground)" },
  isAnimationActive: false,
};

/** One headline number. Goes directly inside a `<dl>`. */
export function Stat({ label, value, note }: { label: string; value: string; note: string }) {
  return (
    // One plain element: a <dl> allows only a single wrapper around each term and its value.
    <div className="rounded-xl border bg-card p-5 text-card-foreground shadow-xs sm:p-6">
      <dt className="text-sm text-muted-foreground">{label}</dt>
      <dd className="mt-1">
        <span className="block text-3xl font-semibold">{value}</span>
        <span className="mt-1 block text-sm text-muted-foreground">{note}</span>
      </dd>
    </div>
  );
}

/** Values over time: one column per row. Whole numbers, unless `format` says how to show others. */
export function ColumnChart({
  rows,
  unit,
  format,
}: {
  rows: ChartRow[];
  unit: string;
  format?: (value: number) => string;
}) {
  if (rows.every((row) => row.value === 0)) {
    // Axes around no data would show a scale that means nothing.
    return (
      <p className="flex h-[220px] items-center justify-center rounded-md border border-dashed text-sm text-muted-foreground">
        None in this period
      </p>
    );
  }
  return (
    <ResponsiveContainer width="100%" height={220}>
      <BarChart data={rows} accessibilityLayer={false} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
        <CartesianGrid vertical={false} stroke="var(--border)" />
        <XAxis dataKey="label" tick={TICK} tickLine={false} axisLine={{ stroke: "var(--border)" }} minTickGap={12} />
        <YAxis
          allowDecimals={format !== undefined}
          tickFormatter={format}
          width={format ? 60 : 32}
          tick={TICK}
          tickLine={false}
          axisLine={false}
        />
        <Tooltip {...TOOLTIP} formatter={format ? (value) => format(Number(value)) : undefined} />
        <Bar
          dataKey="value"
          name={unit}
          fill="var(--primary)"
          maxBarSize={24}
          radius={[4, 4, 0, 0]}
          isAnimationActive={false}
        />
      </BarChart>
    </ResponsiveContainer>
  );
}

/** Values by name: one horizontal bar per row, with the value at its end. */
export function RankedBars({ rows, unit }: { rows: ChartRow[]; unit: string }) {
  return (
    <ResponsiveContainer width="100%" height={rows.length * 34 + 8}>
      <BarChart
        data={rows}
        layout="vertical"
        accessibilityLayer={false}
        margin={{ top: 4, right: 40, bottom: 4, left: 0 }}
      >
        <XAxis type="number" hide domain={[0, "dataMax"]} />
        <YAxis
          type="category"
          dataKey="label"
          width={130}
          interval={0}
          tickLine={false}
          axisLine={{ stroke: "var(--border)" }}
          tick={TICK}
          // Long names wrap to two lines; the table and tooltip have them in full.
          tickFormatter={(label: string) => (label.length > 30 ? `${label.slice(0, 29)}…` : label)}
        />
        <Tooltip {...TOOLTIP} />
        <Bar
          dataKey="value"
          name={unit}
          fill="var(--primary)"
          maxBarSize={18}
          radius={[0, 4, 4, 0]}
          isAnimationActive={false}
        >
          <LabelList dataKey="value" position="right" fill="var(--foreground)" fontSize={12} />
        </Bar>
      </BarChart>
    </ResponsiveContainer>
  );
}

/**
 * A chart with the same numbers as a table. The drawing is hidden from assistive technology
 * because the table says everything it does, exactly.
 */
export function ChartCard({
  title,
  description,
  columns,
  rows,
  className,
  children,
}: {
  title: string;
  description: string;
  columns: string[];
  rows: (string | number)[][];
  className?: string;
  children: ReactNode;
}) {
  return (
    <Card className={cn("min-w-0", className)}>
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <CardDescription>{description}</CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        <div aria-hidden="true">{children}</div>
        <details>
          <summary className="w-fit text-sm text-muted-foreground underline-offset-4 hover:underline">
            Show as a table<span className="sr-only">: {title}</span>
          </summary>
          <table className="mt-2 w-full text-sm">
            <caption className="sr-only">{title}</caption>
            <thead>
              <tr className="border-b text-left">
                {columns.map((column, index) => (
                  <th key={column} scope="col" className={index ? "py-1.5 text-right" : "py-1.5"}>
                    {column}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map(([name, ...values]) => (
                <tr key={name} className="border-b last:border-0">
                  <th scope="row" className="py-1.5 text-left font-normal">
                    {name}
                  </th>
                  {values.map((value, index) => (
                    <td key={columns[index + 1]} className="py-1.5 text-right tabular-nums">
                      {value}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      </CardContent>
    </Card>
  );
}
