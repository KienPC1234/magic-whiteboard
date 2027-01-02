import { useEffect, useMemo, useRef, useState } from "react";
import { Circle, Coordinates, Line, Mafs, MovablePoint, Plot, Point, Text, Vector } from "mafs";
import "mafs/core.css";
import { compileMathExpression } from "./safeMath";
import { type SimulationParams, useSimulationParams } from "./useSimulationParams";

interface CurveSpec {
  fn: string;
  color?: string;
  style?: "solid" | "dashed";
  weight?: number;
  label?: string;
}

interface VectorSpec {
  from?: [number, number];
  to: [number, number];
  color?: string;
  label?: string;
}

interface PointSpec {
  id?: string;
  x: number;
  y: number;
  color?: string;
  label?: string;
  movable?: boolean;
}

interface SegmentSpec {
  from: [number, number];
  to: [number, number];
  color?: string;
  style?: "solid" | "dashed";
  weight?: number;
}

interface CircleSpec {
  center: [number, number];
  radius: number;
  color?: string;
  fillOpacity?: number;
}

interface ViewBoxSpec {
  x?: [number, number];
  y?: [number, number];
}

type MafsSceneState = SimulationParams & {
  title: string;
  caption: string;
  viewBox: ViewBoxSpec;
  curves: CurveSpec[];
  vectors: VectorSpec[];
  points: PointSpec[];
  segments: SegmentSpec[];
  circles: CircleSpec[];
  zoom: boolean;
};

const DEFAULTS: MafsSceneState = {
  title: "",
  caption: "",
  viewBox: { x: [-5, 5], y: [-4, 4] },
  curves: [],
  vectors: [],
  points: [],
  segments: [],
  circles: [],
  zoom: true,
};

function isPair(value: unknown): value is [number, number] {
  return Array.isArray(value) && value.length >= 2 && Number.isFinite(Number(value[0])) && Number.isFinite(Number(value[1]));
}

function toPair(value: unknown, fallback: [number, number]): [number, number] {
  return isPair(value) ? [Number(value[0]), Number(value[1])] : fallback;
}

function apply(current: MafsSceneState, patch: SimulationParams): MafsSceneState {
  return {
    title: typeof patch.title === "string" ? patch.title : current.title,
    caption: typeof patch.caption === "string" ? patch.caption : current.caption,
    viewBox: patch.viewBox && typeof patch.viewBox === "object"
      ? {
          x: toPair((patch.viewBox as ViewBoxSpec).x, current.viewBox.x ?? [-5, 5]),
          y: toPair((patch.viewBox as ViewBoxSpec).y, current.viewBox.y ?? [-4, 4]),
        }
      : current.viewBox,
    curves: Array.isArray(patch.curves) ? (patch.curves as CurveSpec[]).slice(0, 12) : current.curves,
    vectors: Array.isArray(patch.vectors) ? (patch.vectors as VectorSpec[]).slice(0, 16) : current.vectors,
    points: Array.isArray(patch.points) ? (patch.points as PointSpec[]).slice(0, 24) : current.points,
    segments: Array.isArray(patch.segments) ? (patch.segments as SegmentSpec[]).slice(0, 24) : current.segments,
    circles: Array.isArray(patch.circles) ? (patch.circles as CircleSpec[]).slice(0, 12) : current.circles,
    zoom: typeof patch.zoom === "boolean" ? patch.zoom : current.zoom,
  };
}

interface MafsSceneWidgetProps {
  dark: boolean;
  externalState?: SimulationParams;
  initialState?: SimulationParams;
  onStateChange?: (state: Record<string, unknown>) => void;
  onRendered?: () => void;
  onFailed?: (error: string) => void;
}

export function MafsSceneWidget({ dark, externalState, initialState, onStateChange, onRendered, onFailed }: MafsSceneWidgetProps) {
  const [params, setParams] = useSimulationParams(DEFAULTS, apply, initialState, externalState, onStateChange);
  const stageRef = useRef<HTMLDivElement>(null);
  const [size, setSize] = useState({ width: 0, height: 280 });

  useEffect(() => {
    const stage = stageRef.current;
    if (!stage) return;
    const observer = new ResizeObserver(([entry]) => {
      const width = Math.floor(entry.contentRect.width);
      const height = Math.max(180, Math.floor(entry.contentRect.height));
      setSize((previous) => previous.width === width && previous.height === height ? previous : { width, height });
    });
    observer.observe(stage);
    return () => observer.disconnect();
  }, []);

  const compiledCurves = useMemo(
    () =>
      params.curves.map((curve) => ({
        ...curve,
        evaluate: compileMathExpression(curve.fn, ["x"]),
      })),
    [params.curves]
  );

  useEffect(() => {
    if (size.width <= 0) return;
    const frame = window.requestAnimationFrame(() => {
      if (compiledCurves.some((curve) => !curve.evaluate)) {
        onFailed?.("Có biểu thức Mafs không hợp lệ.");
      } else if (stageRef.current?.querySelector("svg")) {
        onRendered?.();
      } else {
        onFailed?.("Mafs chưa tạo được hệ tọa độ.");
      }
    });
    return () => window.cancelAnimationFrame(frame);
  }, [compiledCurves, size]);

  const palette = dark
    ? ["#60a5fa", "#fb923c", "#34d399", "#c084fc", "#f472b6"]
    : ["#2563eb", "#ea580c", "#059669", "#7c3aed", "#db2777"];

  const movePoint = (idx: number, next: [number, number]) => {
    setParams((current) => ({
      ...current,
      points: current.points.map((pt, i) =>
        i === idx ? { ...pt, x: Math.round(next[0] * 100) / 100, y: Math.round(next[1] * 100) / 100 } : pt
      ),
    }));
  };

  return (
    <section className="studio-native flex flex-col h-full min-h-0" aria-label={params.title || "Mafs"}>
      {(params.title || params.caption) && (
        <div className="px-3 py-1.5 border-b border-slate-200 dark:border-slate-700/70 flex flex-wrap items-baseline justify-between gap-2 text-xs">
          {params.title && <span className="font-semibold text-slate-900 dark:text-slate-100">{params.title}</span>}
          {params.caption && <span className="text-slate-600 dark:text-slate-300">{params.caption}</span>}
        </div>
      )}
      <div
        ref={stageRef}
        className="flex-1 min-h-[200px] w-full overflow-hidden"
        style={{ background: dark ? "#0f172a" : "#ffffff" }}
      >
        <Mafs
          width={size.width}
          height={size.height}
          viewBox={{ x: params.viewBox.x ?? [-5, 5], y: params.viewBox.y ?? [-4, 4] }}
          zoom={params.zoom}
        >
          <Coordinates.Cartesian />
          {params.circles.map((c, idx) => (
            <Circle
              key={`c-${idx}`}
              center={toPair(c.center, [0, 0])}
              radius={Math.max(0.05, Number(c.radius) || 1)}
              color={c.color || palette[idx % palette.length]}
              fillOpacity={c.fillOpacity ?? 0.12}
            />
          ))}
          {compiledCurves.map((curve, idx) =>
            curve.evaluate ? (
              <Plot.OfX
                key={`f-${idx}`}
                y={(x) => curve.evaluate?.({ x }) ?? NaN}
                color={curve.color || palette[idx % palette.length]}
                style={curve.style === "dashed" ? "dashed" : "solid"}
                weight={curve.weight ?? 2.5}
              />
            ) : null
          )}
          {params.segments.map((seg, idx) => (
            <Line.Segment
              key={`s-${idx}`}
              point1={toPair(seg.from, [0, 0])}
              point2={toPair(seg.to, [1, 1])}
              color={seg.color || palette[idx % palette.length]}
              style={seg.style === "dashed" ? "dashed" : "solid"}
              weight={seg.weight ?? 2}
            />
          ))}
          {params.vectors.map((vec, idx) => {
            const tail = toPair(vec.from, [0, 0]);
            const tip = toPair(vec.to, [1, 1]);
            const color = vec.color || palette[idx % palette.length];
            return (
              <g key={`v-${idx}`}>
                <Vector tail={tail} tip={tip} color={color} />
                {vec.label && (
                  <Text x={(tail[0] + tip[0]) / 2} y={(tail[1] + tip[1]) / 2 + 0.35} color={color} size={13}>
                    {vec.label}
                  </Text>
                )}
              </g>
            );
          })}
          {params.points.map((pt, idx) => {
            const color = pt.color || palette[idx % palette.length];
            const pos: [number, number] = [Number(pt.x) || 0, Number(pt.y) || 0];
            return (
              <g key={pt.id || `p-${idx}`}>
                {pt.movable ? (
                  <MovablePoint point={pos} color={color} onMove={(next) => movePoint(idx, next)} />
                ) : (
                  <Point x={pos[0]} y={pos[1]} color={color} />
                )}
                {pt.label && (
                  <Text x={pos[0] + 0.25} y={pos[1] + 0.35} color={color} size={13}>
                    {pt.label}
                  </Text>
                )}
              </g>
            );
          })}
        </Mafs>
      </div>
    </section>
  );
}
