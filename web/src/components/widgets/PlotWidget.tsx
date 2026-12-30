import React, { useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";

export interface PlotSeries {
  key: string;
  label: string;
  color: string;
  strokeWidth?: number;
  dashed?: boolean;
}

export interface PlotSpec {
  kind: "line" | "area" | "bar" | "scatter";
  title: string;
  xKey: string;
  xLabel?: string;
  yLabel?: string;
  series: PlotSeries[];
  data: Array<Record<string, any>>;
  note?: string;
}

interface PlotWidgetProps {
  spec: PlotSpec;
  dark: boolean;
}

export const PlotWidget: React.FC<PlotWidgetProps> = ({ spec, dark }) => {
  const [hiddenKeys, setHiddenKeys] = useState<Record<string, boolean>>({});
  const gridColor = dark ? "#334155" : "#e2e8f0";
  const axisColor = dark ? "#94a3b8" : "#475569";
  const tooltipStyle: React.CSSProperties = {
    backgroundColor: dark ? "#0f172a" : "#ffffff",
    borderColor: dark ? "#334155" : "#cbd5e1",
    borderRadius: 10,
    fontSize: 12,
    color: dark ? "#f1f5f9" : "#0f172a",
  };

  const toggleSeries = (key: string) => {
    setHiddenKeys((prev) => ({ ...prev, [key]: !prev[key] }));
  };

  const commonAxes = (
    <>
      <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
      <XAxis
        dataKey={spec.xKey || "x"}
        type="number"
        domain={["auto", "auto"]}
        tick={{ fill: axisColor, fontSize: 11 }}
        stroke={axisColor}
        label={spec.xLabel ? { value: spec.xLabel, position: "insideBottomRight", offset: -4, fill: axisColor, fontSize: 11 } : undefined}
      />
      <YAxis
        tick={{ fill: axisColor, fontSize: 11 }}
        stroke={axisColor}
        width={48}
        label={spec.yLabel ? { value: spec.yLabel, angle: -90, position: "insideLeft", fill: axisColor, fontSize: 11 } : undefined}
      />
      <Tooltip contentStyle={tooltipStyle} />
      <Legend
        wrapperStyle={{ fontSize: 11, cursor: "pointer" }}
        onClick={(e: any) => {
          if (e?.dataKey) toggleSeries(String(e.dataKey));
        }}
      />
    </>
  );

  return (
    <div className={`w-full h-full flex flex-col p-2.5 ${dark ? "bg-slate-950 text-slate-100" : "bg-white text-slate-900"}`}>
      <div className="flex-1 min-h-[160px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          {spec.kind === "area" ? (
            <AreaChart data={spec.data} margin={{ top: 10, right: 16, left: 0, bottom: 12 }}>
              {commonAxes}
              {spec.series.map((s) => (
                <Area
                  key={s.key}
                  type="monotone"
                  dataKey={s.key}
                  name={s.label}
                  stroke={s.color}
                  fill={s.color}
                  fillOpacity={0.18}
                  strokeWidth={s.strokeWidth ?? 2.2}
                  strokeDasharray={s.dashed ? "6 4" : undefined}
                  hide={Boolean(hiddenKeys[s.key])}
                  dot={false}
                  isAnimationActive={false}
                />
              ))}
            </AreaChart>
          ) : spec.kind === "bar" ? (
            <BarChart data={spec.data} margin={{ top: 10, right: 16, left: 0, bottom: 12 }}>
              <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
              <XAxis dataKey={spec.xKey || "x"} tick={{ fill: axisColor, fontSize: 11 }} stroke={axisColor} />
              <YAxis tick={{ fill: axisColor, fontSize: 11 }} stroke={axisColor} width={48} />
              <Tooltip contentStyle={tooltipStyle} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              {spec.series.map((s) => (
                <Bar
                  key={s.key}
                  dataKey={s.key}
                  name={s.label}
                  fill={s.color}
                  hide={Boolean(hiddenKeys[s.key])}
                  isAnimationActive={false}
                />
              ))}
            </BarChart>
          ) : spec.kind === "scatter" ? (
            <ScatterChart margin={{ top: 10, right: 16, left: 0, bottom: 12 }}>
              {commonAxes}
              {spec.series.map((s) => (
                <Scatter
                  key={s.key}
                  name={s.label}
                  data={spec.data.map((row) => ({ x: row[spec.xKey || "x"], y: row[s.key] }))}
                  fill={s.color}
                  hide={Boolean(hiddenKeys[s.key])}
                  isAnimationActive={false}
                />
              ))}
            </ScatterChart>
          ) : (
            <LineChart data={spec.data} margin={{ top: 10, right: 16, left: 0, bottom: 12 }}>
              {commonAxes}
              {spec.series.map((s) => (
                <Line
                  key={s.key}
                  type="monotone"
                  dataKey={s.key}
                  name={s.label}
                  stroke={s.color}
                  strokeWidth={s.strokeWidth ?? 2.4}
                  strokeDasharray={s.dashed ? "6 4" : undefined}
                  hide={Boolean(hiddenKeys[s.key])}
                  dot={false}
                  isAnimationActive={false}
                  connectNulls={false}
                />
              ))}
            </LineChart>
          )}
        </ResponsiveContainer>
      </div>
      {spec.note && (
        <div className="mt-1 px-2 text-[11px] opacity-70 truncate" title={spec.note}>
          {spec.note}
        </div>
      )}
    </div>
  );
};
