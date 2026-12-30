import React from "react";

export interface HeatEnginePistonState {
  temperature: number;
  mode: "heat" | "hold" | "cool";
  speed?: number;
  playing?: boolean;
}

interface HeatEnginePistonWidgetProps {
  dark: boolean;
  initialState?: Partial<HeatEnginePistonState>;
  externalState?: Partial<HeatEnginePistonState>;
  onStateChange?: (state: HeatEnginePistonState & { relativeVolume: number }) => void;
}

interface Particle {
  nx: number;
  ny: number;
  vx: number;
  vy: number;
}

function makeParticles(count = 42): Particle[] {
  return Array.from({ length: count }, () => {
    const ang = Math.random() * Math.PI * 2;
    return {
      nx: Math.random() * 0.9 + 0.05,
      ny: Math.random() * 0.88 + 0.06,
      vx: Math.cos(ang),
      vy: Math.sin(ang),
    };
  });
}

export const HeatEnginePistonWidget: React.FC<HeatEnginePistonWidgetProps> = ({
  dark,
  initialState,
  externalState,
  onStateChange,
}) => {
  const seed = externalState || initialState;
  const [T, setT] = React.useState(seed?.temperature ?? 350);
  const [mode, setMode] = React.useState<"heat" | "hold" | "cool">(seed?.mode ?? "hold");
  const [speed, setSpeed] = React.useState(seed?.speed ?? 1.0);
  const [playing, setPlaying] = React.useState(seed?.playing ?? true);
  const [showParticles, setShowParticles] = React.useState(true);
  const [showForce, setShowForce] = React.useState(true);

  const canvasRef = React.useRef<HTMLCanvasElement>(null);
  const simRef = React.useRef({ T: 350, mode: "hold" as "heat" | "hold" | "cool", speed: 1.0, playing: true, pistonRatio: 0.45, particles: makeParticles() });

  simRef.current.mode = mode;
  simRef.current.speed = speed;
  simRef.current.playing = playing;

  React.useEffect(() => {
    if (!externalState) return;
    if (typeof externalState.temperature === "number") {
      const clamped = Math.max(220, Math.min(800, externalState.temperature));
      setT(clamped);
      simRef.current.T = clamped;
    }
    if (externalState.mode === "heat" || externalState.mode === "hold" || externalState.mode === "cool") {
      setMode(externalState.mode);
      simRef.current.mode = externalState.mode;
    }
    if (typeof externalState.playing === "boolean") setPlaying(externalState.playing);
  }, [externalState]);

  React.useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    let raf = 0;
    let last = performance.now();

    const resize = () => {
      const dpr = window.devicePixelRatio || 1;
      const r = canvas.getBoundingClientRect();
      canvas.width = Math.max(1, Math.round(r.width * dpr));
      canvas.height = Math.max(1, Math.round(r.height * dpr));
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(canvas);

    let lastUiSync = 0;

    const frame = (now: number) => {
      const dt = Math.min((now - last) / 1000, 0.04);
      last = now;
      const s = simRef.current;

      if (s.playing) {
        if (s.mode === "heat") s.T = Math.min(800, s.T + dt * 65);
        if (s.mode === "cool") s.T = Math.max(220, s.T - dt * 65);
        const targetRatio = 0.24 + ((s.T - 220) / (800 - 220)) * 0.62;
        s.pistonRatio += (targetRatio - s.pistonRatio) * Math.min(1, dt * 3.8);
        const vel = Math.sqrt(s.T / 300) * 0.56 * s.speed;
        for (const p of s.particles) {
          p.nx += p.vx * vel * dt;
          p.ny += p.vy * vel * dt;
          if (p.nx < 0.03) { p.nx = 0.03; p.vx = Math.abs(p.vx); }
          if (p.nx > 0.97) { p.nx = 0.97; p.vx = -Math.abs(p.vx); }
          if (p.ny < 0.04) { p.ny = 0.04; p.vy = Math.abs(p.vy); }
          if (p.ny > 0.96) { p.ny = 0.96; p.vy = -Math.abs(p.vy); }
        }
        if (now - lastUiSync > 120) {
          lastUiSync = now;
          setT(Math.round(s.T));
        }
      }

      const w = canvas.clientWidth;
      const h = canvas.clientHeight;
      ctx.clearRect(0, 0, w, h);

      const cylW = Math.min(230, w * 0.58);
      const cylX = w / 2 - cylW / 2;
      const cylBot = h - 46;
      const maxH = h - 86;
      const gasH = maxH * s.pistonRatio;
      const pistonY = cylBot - gasH;

      const ratioT = (s.T - 220) / 580;
      const rCol = Math.round(59 + ratioT * 185);
      const bCol = Math.round(235 - ratioT * 190);
      ctx.fillStyle = `rgba(${rCol}, 130, ${bCol}, ${dark ? 0.3 : 0.22})`;
      ctx.fillRect(cylX + 3, pistonY, cylW - 6, gasH);

      ctx.strokeStyle = dark ? "#94a3b8" : "#334155";
      ctx.lineWidth = 3.5;
      ctx.beginPath();
      ctx.moveTo(cylX, cylBot - maxH - 10);
      ctx.lineTo(cylX, cylBot);
      ctx.lineTo(cylX + cylW, cylBot);
      ctx.lineTo(cylX + cylW, cylBot - maxH - 10);
      ctx.stroke();

      if (showParticles) {
        ctx.fillStyle = `rgb(${rCol}, ${dark ? 110 : 70}, ${bCol})`;
        for (const p of s.particles) {
          const px = cylX + 6 + p.nx * (cylW - 12);
          const py = pistonY + 6 + p.ny * (gasH - 12);
          ctx.beginPath();
          ctx.arc(px, py, 3.6, 0, Math.PI * 2);
          ctx.fill();
        }
      }

      ctx.fillStyle = dark ? "#64748b" : "#475569";
      ctx.fillRect(cylX + 2, pistonY - 16, cylW - 4, 16);
      ctx.fillStyle = dark ? "#475569" : "#334155";
      ctx.fillRect(w / 2 - 8, 8, 16, Math.max(0, pistonY - 24));

      if (showForce) {
        const len = 18 + ratioT * 40;
        const ax = w / 2;
        const ay = pistonY + 22;
        ctx.strokeStyle = "#16a34a";
        ctx.fillStyle = "#16a34a";
        ctx.lineWidth = 3;
        ctx.beginPath();
        ctx.moveTo(ax, ay);
        ctx.lineTo(ax, ay - len);
        ctx.stroke();
        ctx.beginPath();
        ctx.moveTo(ax, ay - len - 8);
        ctx.lineTo(ax - 7, ay - len + 4);
        ctx.lineTo(ax + 7, ay - len + 4);
        ctx.closePath();
        ctx.fill();
        ctx.font = "700 11.5px system-ui, sans-serif";
        ctx.textAlign = "left";
        ctx.fillText("F = p·S", ax + 10, ay - len / 2);
      }

      ctx.font = "700 12px system-ui, sans-serif";
      ctx.textAlign = "center";
      if (s.mode === "heat") {
        ctx.fillStyle = "#ef4444";
        ctx.fillText("Đang cấp nhiệt (+Q)", w / 2, h - 16);
      } else if (s.mode === "cool") {
        ctx.fillStyle = "#3b82f6";
        ctx.fillText("Đang làm lạnh (−Q)", w / 2, h - 16);
      } else {
        ctx.fillStyle = dark ? "#94a3b8" : "#64748b";
        ctx.fillText("Giữ nhiệt độ ổn định", w / 2, h - 16);
      }

      raf = requestAnimationFrame(frame);
    };

    raf = requestAnimationFrame(frame);
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
    };
  }, [dark, showParticles, showForce]);

  const emit = (nextT: number, nextMode: "heat" | "hold" | "cool", nextSpeed = speed, nextPlaying = playing) => {
    onStateChange?.({
      temperature: Math.round(nextT),
      mode: nextMode,
      speed: nextSpeed,
      playing: nextPlaying,
      relativeVolume: Number((nextT / 300).toFixed(2)),
    });
  };

  const cardCls = dark ? "bg-slate-900 border-slate-700 text-slate-100" : "bg-slate-50 border-slate-200 text-slate-900";
  const btnCls = dark
    ? "bg-slate-800 border-slate-700 text-slate-200 hover:bg-slate-700"
    : "bg-white border-slate-300 text-slate-700 hover:bg-slate-100";

  return (
    <div className={`w-full h-full overflow-auto p-3 grid grid-cols-1 md:grid-cols-12 gap-3 text-xs ${dark ? "bg-slate-950 text-slate-100" : "bg-white text-slate-900"}`}>
      <div className={`md:col-span-7 rounded-xl border p-1.5 flex items-center justify-center min-h-[260px] ${cardCls}`}>
        <canvas ref={canvasRef} className="w-full h-full min-h-[250px] block" />
      </div>

      <div className="md:col-span-5 flex flex-col gap-2.5">
        <div className="flex flex-wrap gap-1.5">
          <button
            onClick={() => { setMode("heat"); simRef.current.mode = "heat"; emit(simRef.current.T, "heat"); }}
            className="px-2.5 py-1.5 rounded-lg border border-red-500/60 bg-red-500/15 text-red-600 dark:text-red-300 font-semibold hover:bg-red-500/25"
          >
            Cấp nhiệt (+Q)
          </button>
          <button
            onClick={() => { setMode("hold"); simRef.current.mode = "hold"; emit(simRef.current.T, "hold"); }}
            className={`px-2.5 py-1.5 rounded-lg border font-medium ${btnCls}`}
          >
            Giữ nhiệt
          </button>
          <button
            onClick={() => { setMode("cool"); simRef.current.mode = "cool"; emit(simRef.current.T, "cool"); }}
            className="px-2.5 py-1.5 rounded-lg border border-blue-500/60 bg-blue-500/15 text-blue-600 dark:text-blue-300 font-semibold hover:bg-blue-500/25"
          >
            Làm lạnh (−Q)
          </button>
        </div>

        <div className={`rounded-xl border p-2.5 space-y-2 ${cardCls}`}>
          <label className="block">
            <div className="flex justify-between mb-0.5"><span className="font-medium">Nhiệt độ T</span><span className="font-mono font-bold">{T} K</span></div>
            <input
              type="range" min={220} max={800} step={5} value={T}
              onChange={(e) => {
                const v = Number(e.target.value);
                setT(v); setMode("hold"); simRef.current.T = v; simRef.current.mode = "hold"; emit(v, "hold");
              }}
              className="w-full accent-blue-500"
            />
          </label>
          <label className="block">
            <div className="flex justify-between mb-0.5"><span className="font-medium">Tốc độ</span><span className="font-mono font-bold">{speed.toFixed(1)}x</span></div>
            <input
              type="range" min={0.2} max={2.5} step={0.1} value={speed}
              onChange={(e) => { const v = Number(e.target.value); setSpeed(v); emit(simRef.current.T, mode, v); }}
              className="w-full accent-blue-500"
            />
          </label>
          <div className="flex gap-3 text-[11px] pt-0.5">
            <label className="inline-flex items-center gap-1"><input type="checkbox" checked={showParticles} onChange={(e) => setShowParticles(e.target.checked)} /> Phân tử khí</label>
            <label className="inline-flex items-center gap-1"><input type="checkbox" checked={showForce} onChange={(e) => setShowForce(e.target.checked)} /> Vector lực</label>
          </div>
          <div className="flex gap-1.5 pt-1">
            <button onClick={() => { setPlaying((v) => !v); emit(simRef.current.T, mode, speed, !playing); }} className="px-3 py-1 rounded-md bg-blue-600 text-white font-medium hover:bg-blue-700">
              {playing ? "Tạm dừng" : "Chạy tiếp"}
            </button>
            <button
              onClick={() => {
                setT(350); setMode("hold"); setSpeed(1.0);
                simRef.current.T = 350; simRef.current.mode = "hold"; simRef.current.particles = makeParticles();
                emit(350, "hold", 1.0, playing);
              }}
              className={`px-3 py-1 rounded-md border font-medium ${btnCls}`}
            >
              Đặt lại
            </button>
          </div>
        </div>

        <div className="grid grid-cols-2 gap-1.5">
          <div className={`rounded-lg border p-2 ${cardCls}`}>
            <div className="text-[10px] opacity-65">Nhiệt độ T</div>
            <div className="text-sm font-bold font-mono">{T} K</div>
          </div>
          <div className={`rounded-lg border p-2 ${cardCls}`}>
            <div className="text-[10px] opacity-65">Thể tích V/V₀</div>
            <div className="text-sm font-bold font-mono">{(T / 300).toFixed(2)}</div>
          </div>
        </div>
      </div>
    </div>
  );
};
