import { Select } from "../ui";
import { useEffect, useRef, useState } from "react";
import { Coordinates, Mafs, MovablePoint, Plot, Point, Vector } from "mafs";
import "mafs/core.css";
import { Pause, Play, RotateCcw } from "lucide-react";
import { finiteParam, type SimulationParams, useSimulationParams } from "./useSimulationParams";

type MafsMode = "harmonic" | "wave" | "vector-sum" | "function";

const FUNCTIONS = {
  linear: { label: "Đường thẳng", formula: "x", evaluate: (x: number) => x },
  quadratic: { label: "Parabol", formula: "x²", evaluate: (x: number) => x * x },
  absolute: { label: "Giá trị tuyệt đối", formula: "|x|", evaluate: Math.abs },
  sine: { label: "Hàm sin", formula: "sin(x)", evaluate: Math.sin },
  exponential: { label: "Hàm mũ", formula: "eˣ", evaluate: Math.exp },
};
type FunctionKey = keyof typeof FUNCTIONS;

interface MafsWaveWidgetProps {
  dark: boolean;
  externalState?: SimulationParams;
  initialState?: SimulationParams;
  onStateChange?: (state: Record<string, unknown>) => void;
}

const MODE_LABELS: Record<MafsMode, string> = {
  harmonic: "Dao động",
  wave: "Sóng cơ",
  "vector-sum": "Cộng vector",
  function: "Hàm số",
};

const DEFAULTS = {
  mode: "harmonic" as MafsMode, amplitude: 1.8, omega: 2.2, phase: 0, running: true,
  family: "quadratic" as FunctionKey, a: 1, h: 0, k: 0,
};
const isFunctionKey = (value: unknown): value is FunctionKey =>
  typeof value === "string" && Object.prototype.hasOwnProperty.call(FUNCTIONS, value);
const apply = (current: typeof DEFAULTS, values: SimulationParams): typeof DEFAULTS => ({
  mode: typeof values.mode === "string" && Object.prototype.hasOwnProperty.call(MODE_LABELS, values.mode)
    ? values.mode as MafsMode : current.mode,
  family: isFunctionKey(values.family) ? values.family : current.family,
  a: finiteParam(values.a, current.a, -3, 3),
  h: finiteParam(values.h, current.h, -4, 4),
  k: finiteParam(values.k, current.k, -4, 4),
  amplitude: finiteParam(values.amplitude, current.amplitude, 0.4, 2.5),
  omega: finiteParam(values.omega, current.omega, 0.5, 5),
  phase: finiteParam(values.phase, current.phase, -Math.PI, Math.PI),
  running: typeof values.running === "boolean" ? values.running : typeof values.playing === "boolean" ? values.playing : current.running,
});

const vector = (length: number, angle: number): [number, number] => [length * Math.cos(angle), length * Math.sin(angle)];

export function MafsWaveWidget({ dark, externalState, initialState, onStateChange }: MafsWaveWidgetProps) {
  const [params, setParams] = useSimulationParams(DEFAULTS, apply, initialState, externalState, onStateChange);
  const { mode, running, amplitude, omega, phase, family, a, h, k } = params;
  const animates = mode === "harmonic" || mode === "wave";
  const [time, setTime] = useState(0);
  const stageRef = useRef<HTMLDivElement>(null);
  const [height, setHeight] = useState(255);

  useEffect(() => {
    const stage = stageRef.current;
    if (!stage) return;
    const observer = new ResizeObserver(([entry]) => setHeight(Math.max(175, Math.floor(entry.contentRect.height))));
    observer.observe(stage);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!running || !animates) return;
    let frame: number;
    let last = performance.now();
    const tick = (now: number) => {
      const elapsed = Math.min(0.05, (now - last) / 1000);
      last = now;
      setTime((previous) => previous + elapsed);
      frame = window.requestAnimationFrame(tick);
    };
    frame = window.requestAnimationFrame(tick);
    return () => window.cancelAnimationFrame(frame);
  }, [running, animates]);

  const update = (patch: Partial<typeof DEFAULTS>) => setParams((current) => apply(current, patch));
  const blue = dark ? "#8cbcff" : "#215fb1";
  const orange = dark ? "#ffb683" : "#ae4d26";
  const green = dark ? "#a2e7ba" : "#187451";
  const v1 = vector(amplitude, phase);
  const v2 = vector(1.6, phase + omega * 0.6);
  const sum: [number, number] = [v1[0] + v2[0], v1[1] + v2[1]];
  const harmonicTime = time % 8;
  const displacement = (t: number) => amplitude * Math.cos(omega * t + phase);
  const wave = (x: number) => amplitude * Math.sin(omega * x - 2.5 * time + phase);

  return (
    <section className="studio-native" aria-label="Mafs">
      <div className="studio-native-bar">
        <div className="studio-native-modes" aria-label="Chế độ trực quan hóa">
          {Object.entries(MODE_LABELS).map(([value, label]) => (
            <button type="button" key={value} className="studio-button" aria-pressed={mode === value}
              onClick={() => { setTime(0); update({ mode: value as MafsMode }); }}>{label}</button>
          ))}
        </div>
        {animates && (
          <div className="studio-native-actions">
            <button type="button" className="studio-button" onClick={() => update({ running: !running })}>
              {running ? <Pause size={14} /> : <Play size={14} />}{running ? "Tạm dừng" : "Chạy"}
            </button>
            <button type="button" className="studio-icon" title="Đặt thời gian về 0" aria-label="Đặt thời gian về 0"
              onClick={() => setTime(0)}><RotateCcw size={16} /></button>
          </div>
        )}
      </div>
      <div className="studio-native-stage studio-mafs-stage" ref={stageRef}>
        <Mafs key={mode} height={height} zoom={{ min: 0.65, max: 2.5 }}
          viewBox={mode === "harmonic" ? { x: [0, 8], y: [-3, 3] } : { x: [-4.8, 4.8], y: [-4.4, 4.4] }}
          preserveAspectRatio={mode === "vector-sum" ? "contain" : false}>
          <Coordinates.Cartesian />
          {mode === "function" && (
            <>
              <Plot.OfX y={FUNCTIONS[family].evaluate} color={orange} opacity={0.6} style="dashed" />
              <Plot.OfX y={(x) => a * FUNCTIONS[family].evaluate(x - h) + k} color={blue} />
            </>
          )}
          {mode === "harmonic" && (
            <>
              <Plot.OfX y={displacement} color={blue} />
              <Point x={harmonicTime} y={displacement(harmonicTime)} color={orange} />
            </>
          )}
          {mode === "wave" && (
            <>
              <Plot.OfX y={wave} color={blue} />
              <Point x={0} y={wave(0)} color={orange} />
              <Point x={1.5} y={wave(1.5)} color={green} />
            </>
          )}
          {mode === "vector-sum" && (
            <>
              <Vector tail={[0, 0]} tip={v1} color={blue} />
              <Vector tail={[0, 0]} tip={v2} color={orange} />
              <Vector tail={v1} tip={sum} color={orange} opacity={0.45} />
              <Vector tail={[0, 0]} tip={sum} color={green} />
              <MovablePoint point={v1} color={blue} onMove={([x, y]) => update({ amplitude: Math.hypot(x, y), phase: Math.atan2(y, x) })} />
            </>
          )}
        </Mafs>
      </div>
      <p className="studio-native-caption">
        {mode === "function" ? `Nét đứt: f(x) = ${FUNCTIONS[family].formula}. Nét liền: y = a·f(x − h) + k.`
          : mode === "harmonic" ? "Ly độ theo thời gian t (s) · x(t) = A cos(ωt + φ)"
          : mode === "wave" ? "Ly độ theo vị trí x (m), tại cùng một thời điểm"
          : "Kéo đầu vector xanh dương để thay đổi tổng (mũi tên xanh lá)."}
      </p>
      {mode === "function" ? (
        <div className="studio-native-controls">
          <div className="studio-function-family"><span>Hàm gốc</span>
            <Select
              label="Hàm gốc"
              value={family}
              size="sm"
              onValueChange={(value) => { if (isFunctionKey(value)) update({ family: value }); }}
              options={Object.entries(FUNCTIONS).map(([value, item]) => ({ value, label: item.label }))}
            />
          </div>
          {([
            ["a", "Hệ số dọc a", -3, 3],
            ["h", "Dịch ngang h", -4, 4],
            ["k", "Dịch dọc k", -4, 4],
          ] as const).map(([key, label, min, max]) => (
            <label key={key}><span>{label}</span><output>{params[key].toFixed(1)}</output>
              <input type="range" aria-label={label} min={min} max={max} step={0.1} value={params[key]}
                onChange={(event) => update({ [key]: Number(event.target.value) })} />
            </label>
          ))}
        </div>
      ) : <div className="studio-native-controls">
        <label><span>{mode === "vector-sum" ? "Độ dài vector" : "Biên độ A"}</span><output>{amplitude.toFixed(1)}{mode !== "vector-sum" && " m"}</output>
          <input type="range" min={0.4} max={2.5} step={0.1} value={amplitude}
            onChange={(event) => update({ amplitude: Number(event.target.value) })} />
        </label>
        <label><span>{mode === "vector-sum" ? "Góc giữa hai vector" : mode === "wave" ? "Số sóng k" : "Tần số góc ω"}</span>
          <output>{mode === "vector-sum" ? (omega * 0.6).toFixed(2) : omega.toFixed(1)} {mode === "wave" ? "rad/m" : mode === "harmonic" ? "rad/s" : "rad"}</output>
          <input type="range" min={0.5} max={5.0} step={0.1} value={omega} onChange={(event) => update({ omega: Number(event.target.value) })} />
        </label>
        <label><span>{mode === "vector-sum" ? "Hướng vector" : "Pha φ"}</span><output>{phase.toFixed(2)} rad</output>
          <input type="range" min={-Math.PI} max={Math.PI} step={0.01} value={phase}
            onChange={(event) => update({ phase: Number(event.target.value) })} />
        </label>
      </div>}
    </section>
  );
}
