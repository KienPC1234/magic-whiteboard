import React, { useMemo, useState } from "react";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceArea,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { RenderCommit } from "./RenderCommit";

export interface PlotSeries {
  key: string;
  label: string;
  color: string;
  strokeWidth?: number;
  dashed?: boolean;
}

export interface PlotReferenceLine {
  x?: number | string;
  y?: number;
  label?: string;
  color?: string;
  dashed?: boolean;
}

export interface PlotReferenceArea {
  x1?: number | string;
  x2?: number | string;
  y1?: number;
  y2?: number;
  label?: string;
  color?: string;
  opacity?: number;
}

export interface PlotSpec {
  kind: "line" | "area" | "bar" | "scatter";
  title: string;
  xKey: string;
  xLabel?: string;
  yLabel?: string;
  xDomain?: [number | "auto" | "dataMin" | "dataMax", number | "auto" | "dataMin" | "dataMax"];
  yDomain?: [number | "auto" | "dataMin" | "dataMax", number | "auto" | "dataMin" | "dataMax"];
  series: PlotSeries[];
  data: Array<Record<string, any>>;
  referenceLines?: PlotReferenceLine[];
  referenceAreas?: PlotReferenceArea[];
  note?: string;
}

interface PlotWidgetProps {
  spec: PlotSpec;
  dark: boolean;
  revision?: number;
  onRendered?: () => void;
}

export const PlotWidget: React.FC<PlotWidgetProps> = ({ spec, dark, revision, onRendered }) => {
  const [hiddenKeys, setHiddenKeys] = useState<Record<string, boolean>>({});
  const gridColor = dark ? "#334155" : "#e2e8f0";
  const axisColor = dark ? "#94a3b8" : "#475569";
  const xKey = spec.xKey || "x";
  const showObservations = spec.data.length <= 12;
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

  const isNumericX = useMemo(() => {
    if (spec.kind === "scatter") return true;
    const sample = spec.data.find((row) => row?.[xKey] !== null && row?.[xKey] !== undefined);
    return sample ? typeof sample[xKey] === "number" && Number.isFinite(sample[xKey]) : true;
  }, [spec.data, spec.kind, xKey]);

  const refLines = (spec.referenceLines || []).map((ref, idx) => (
    <ReferenceLine
      key={`ref-${idx}`}
      x={ref.x}
      y={ref.y}
      stroke={ref.color || (dark ? "#fbbf24" : "#d97706")}
      strokeDasharray={ref.dashed === false ? undefined : "5 4"}
      label={ref.label ? { value: ref.label, fill: ref.color || (dark ? "#fde68a" : "#92400e"), fontSize: 10 } : undefined}
    />
  ));

  const refAreas = (spec.referenceAreas || []).map((area, idx) => (
    <ReferenceArea
      key={`area-${idx}`}
      x1={area.x1}
      x2={area.x2}
      y1={area.y1}
      y2={area.y2}
      fill={area.color || (dark ? "#38bdf8" : "#0284c7")}
      fillOpacity={area.opacity ?? 0.14}
      label={area.label ? { value: area.label, fill: dark ? "#e0f2fe" : "#0c4a6e", fontSize: 10 } : undefined}
    />
  ));

  const legend = (
    <Legend
      wrapperStyle={{ fontSize: 11, cursor: "pointer" }}
      onClick={(e: any) => {
        if (e?.dataKey) toggleSeries(String(e.dataKey));
      }}
    />
  );

  const commonAxes = (
    <>
      <CartesianGrid strokeDasharray="3 3" stroke={gridColor} />
      <XAxis
        dataKey={spec.kind === "scatter" ? "x" : xKey}
        type={isNumericX ? "number" : "category"}
        domain={isNumericX ? (spec.xDomain ?? ["auto", "auto"]) : undefined}
        allowDataOverflow={Boolean(spec.xDomain)}
        tick={{ fill: axisColor, fontSize: 11 }}
        stroke={axisColor}
        label={spec.xLabel ? { value: spec.xLabel, position: "insideBottomRight", offset: -4, fill: axisColor, fontSize: 11 } : undefined}
      />
      <YAxis
        dataKey={spec.kind === "scatter" ? "y" : undefined}
        type="number"
        domain={spec.yDomain ?? ["auto", "auto"]}
        allowDataOverflow={Boolean(spec.yDomain)}
        tick={{ fill: axisColor, fontSize: 11 }}
        stroke={axisColor}
        width={48}
        label={spec.yLabel ? { value: spec.yLabel, angle: -90, position: "insideLeft", fill: axisColor, fontSize: 11 } : undefined}
      />
      <Tooltip contentStyle={tooltipStyle} />
      {legend}
      {refAreas}
      {refLines}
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
              <XAxis
                dataKey={xKey}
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
              {legend}
              {refAreas}
              {refLines}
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
                  data={spec.data
                    .map((row) => ({ x: Number(row[xKey]), y: Number(row[s.key]) }))
                    .filter((pt) => Number.isFinite(pt.x) && Number.isFinite(pt.y))}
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
                  type={showObservations ? "linear" : "monotone"}
                  dataKey={s.key}
                  name={s.label}
                  stroke={s.color}
                  strokeWidth={s.strokeWidth ?? 2.4}
                  strokeDasharray={s.dashed ? "6 4" : undefined}
                  hide={Boolean(hiddenKeys[s.key])}
                  dot={showObservations ? { r: 3 } : false}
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
      <RenderCommit revision={revision} onRendered={onRendered} />
    </div>
  );
};
