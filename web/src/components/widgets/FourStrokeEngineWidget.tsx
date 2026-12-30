import React from "react";

export interface FourStrokeState {
  theta?: number;
  speed?: number;
  playing?: boolean;
  stroke?: number;
}

interface FourStrokeEngineWidgetProps {
  dark: boolean;
  initialState?: Partial<FourStrokeState>;
  externalState?: Partial<FourStrokeState>;
  onStateChange?: (state: { theta: number; speed: number; playing: boolean; stroke: number }) => void;
}

const STROKES = [
  { name: "Kỳ 1: Nạp", color: "#3b82f6", desc: "Van nạp mở, piston đi xuống hút hỗn hợp xăng và không khí vào xi lanh." },
  { name: "Kỳ 2: Nén", color: "#f59e0b", desc: "Hai van đóng, piston đi lên nén khí làm áp suất và nhiệt độ tăng cao." },
  { name: "Kỳ 3: Cháy & Giãn nở", color: "#ef4444", desc: "Bugi đánh lửa, khí cháy giãn nở đẩy piston đi xuống sinh công cơ học." },
  { name: "Kỳ 4: Thải", color: "#64748b", desc: "Van thải mở, piston đi lên đẩy khí thải ra ngoài." },
];

function getCyclePoint(deg: number) {
  const th = (deg * Math.PI) / 180;
  const strokeFrac = (1 - Math.cos(th)) / 2;
  const V = 1 + 7 * strokeFrac;
  let P = 1.0;
  if (deg < 180) {
    P = 0.85;
  } else if (deg < 360) {
    P = 0.9 * Math.pow(8 / V, 1.3);
  } else if (deg < 540) {
    const sparkBoost = deg < 385 ? 1 + ((deg - 360) / 25) * 2.2 : 3.2;
    P = sparkBoost * Math.pow(8 / V, 1.28) * 0.55;
  } else {
    P = 1.15;
  }
  return { V, P };
}

export const FourStrokeEngineWidget: React.FC<FourStrokeEngineWidgetProps> = ({
  dark,
  initialState,
  externalState,
  onStateChange,
}) => {
  const seed = externalState || initialState;
  const [thetaDeg, setThetaDeg] = React.useState(seed?.theta ?? 40);
  const [speed, setSpeed] = React.useState(seed?.speed ?? 1.0);
  const [playing, setPlaying] = React.useState(seed?.playing ?? true);
  const [showLabels, setShowLabels] = React.useState(true);

  const engineRef = React.useRef<HTMLCanvasElement>(null);
  const pvRef = React.useRef<HTMLCanvasElement>(null);
  const refState = React.useRef({ thetaDeg: 40, speed: 1.0, playing: true, showLabels: true });

  refState.current.speed = speed;
  refState.current.playing = playing;
  refState.current.showLabels = showLabels;

  React.useEffect(() => {
    if (!externalState) return;
    if (typeof externalState.stroke === "number") {
      const idx = Math.max(0, Math.min(3, externalState.stroke));
      const nextTheta = idx * 180 + 40;
      refState.current.thetaDeg = nextTheta;
      refState.current.playing = false;
      setThetaDeg(nextTheta);
      setPlaying(false);
      return;
    }
    if (typeof externalState.theta === "number") {
      const nextTheta = ((externalState.theta % 720) + 720) % 720;
      refState.current.thetaDeg = nextTheta;
      setThetaDeg(nextTheta);
    }
    if (typeof externalState.playing === "boolean") setPlaying(externalState.playing);
  }, [externalState]);

  React.useEffect(() => {
    const eng = engineRef.current;
    const pv = pvRef.current;
    if (!eng || !pv) return;
    const eCtx = eng.getContext("2d");
    const pCtx = pv.getContext("2d");
    if (!eCtx || !pCtx) return;

    const resize = () => {
      const dpr = window.devicePixelRatio || 1;
      [eng, pv].forEach((c) => {
        const r = c.getBoundingClientRect();
        c.width = Math.max(1, Math.round(r.width * dpr));
        c.height = Math.max(1, Math.round(r.height * dpr));
        c.getContext("2d")?.setTransform(dpr, 0, 0, dpr, 0, 0);
      });
    };
    resize();
    const ro = new ResizeObserver(resize);
    ro.observe(eng);
    ro.observe(pv);

    const drawEngine = (deg: number) => {
      const w = eng.clientWidth;
      const h = eng.clientHeight;
      eCtx.clearRect(0, 0, w, h);

      const cx = w * 0.5;
      const crankY = h * 0.74;
      const crankR = Math.min(44, h * 0.12);
      const rodL = crankR * 2.55;
      const cylW = Math.min(130, w * 0.48);
      const th = (deg * Math.PI) / 180;
      const strokeIdx = Math.min(3, Math.floor(deg / 180));

      const pinX = cx + crankR * Math.sin(th);
      const pinY = crankY - crankR * Math.cos(th);
      const dy = Math.sqrt(Math.max(0, rodL * rodL - (pinX - cx) * (pinX - cx)));
      const pistonPinY = pinY - dy;
      const pistonH = 26;
      const pistonTop = pistonPinY - pistonH * 0.65;
      const cylTop = crankY - (crankR + rodL) - pistonH * 0.65 - 32;

      const gasColors = ["rgba(59,130,246,0.28)", "rgba(245,158,11,0.34)", "rgba(239,68,68,0.42)", "rgba(100,116,139,0.26)"];
      eCtx.fillStyle = gasColors[strokeIdx];
      eCtx.fillRect(cx - cylW / 2 + 3, cylTop + 3, cylW - 6, Math.max(0, pistonTop - cylTop - 3));

      // Spark flash at TDC start of stroke 3
      if (deg >= 352 && deg <= 388) {
        eCtx.fillStyle = "#facc15";
        eCtx.beginPath();
        eCtx.arc(cx, cylTop + 14, 12, 0, Math.PI * 2);
        eCtx.fill();
      }

      // Cylinder walls
      eCtx.strokeStyle = dark ? "#94a3b8" : "#334155";
      eCtx.lineWidth = 4;
      eCtx.beginPath();
      eCtx.moveTo(cx - cylW / 2, crankY - 22);
      eCtx.lineTo(cx - cylW / 2, cylTop);
      eCtx.lineTo(cx + cylW / 2, cylTop);
      eCtx.lineTo(cx + cylW / 2, crankY - 22);
      eCtx.stroke();

      // Intake & exhaust valves
      const inOpen = strokeIdx === 0 ? 11 : 0;
      const exOpen = strokeIdx === 3 ? 11 : 0;
      eCtx.strokeStyle = "#3b82f6";
      eCtx.lineWidth = 4;
      eCtx.beginPath();
      eCtx.moveTo(cx - cylW * 0.28, cylTop - 16);
      eCtx.lineTo(cx - cylW * 0.28, cylTop + inOpen);
      eCtx.stroke();
      eCtx.fillStyle = "#3b82f6";
      eCtx.fillRect(cx - cylW * 0.28 - 11, cylTop + inOpen, 22, 4);

      eCtx.strokeStyle = "#64748b";
      eCtx.beginPath();
      eCtx.moveTo(cx + cylW * 0.28, cylTop - 16);
      eCtx.lineTo(cx + cylW * 0.28, cylTop + exOpen);
      eCtx.stroke();
      eCtx.fillStyle = "#64748b";
      eCtx.fillRect(cx + cylW * 0.28 - 11, cylTop + exOpen, 22, 4);

      // Connecting rod & crank
      eCtx.strokeStyle = dark ? "#cbd5e1" : "#475569";
      eCtx.lineWidth = 7;
      eCtx.lineCap = "round";
      eCtx.beginPath();
      eCtx.moveTo(cx, pistonPinY);
      eCtx.lineTo(pinX, pinY);
      eCtx.stroke();

      eCtx.strokeStyle = dark ? "#334155" : "#cbd5e1";
      eCtx.lineWidth = 2.5;
      eCtx.beginPath();
      eCtx.arc(cx, crankY, crankR, 0, Math.PI * 2);
      eCtx.stroke();

      eCtx.strokeStyle = dark ? "#e2e8f0" : "#1e293b";
      eCtx.lineWidth = 7;
      eCtx.beginPath();
      eCtx.moveTo(cx, crankY);
      eCtx.lineTo(pinX, pinY);
      eCtx.stroke();

      // Piston
      eCtx.fillStyle = dark ? "#64748b" : "#475569";
      eCtx.fillRect(cx - cylW / 2 + 4, pistonTop, cylW - 8, pistonH);
      eCtx.fillStyle = "#f59e0b";
      eCtx.beginPath();
      eCtx.arc(pinX, pinY, 5, 0, Math.PI * 2);
      eCtx.fill();

      if (refState.current.showLabels) {
        eCtx.fillStyle = dark ? "#cbd5e1" : "#334155";
        eCtx.font = "600 10.5px system-ui, sans-serif";
        eCtx.textAlign = "center";
        eCtx.fillText("Nạp", cx - cylW * 0.28, cylTop - 22);
        eCtx.fillText("Bugi", cx, cylTop - 8);
        eCtx.fillText("Thải", cx + cylW * 0.28, cylTop - 22);
      }
    };

    const drawPV = (deg: number) => {
      const w = pv.clientWidth;
      const h = pv.clientHeight;
      pCtx.clearRect(0, 0, w, h);

      const pad = { l: 34, r: 14, t: 18, b: 26 };
      const pw = w - pad.l - pad.r;
      const ph = h - pad.t - pad.b;

      const toX = (V: number) => pad.l + ((V - 0.5) / 8.2) * pw;
      const toY = (P: number) => pad.t + ph - (P / 18) * ph;

      pCtx.strokeStyle = dark ? "#475569" : "#94a3b8";
      pCtx.lineWidth = 1.4;
      pCtx.beginPath();
      pCtx.moveTo(pad.l, pad.t);
      pCtx.lineTo(pad.l, h - pad.b);
      pCtx.lineTo(w - pad.r, h - pad.b);
      pCtx.stroke();

      pCtx.fillStyle = dark ? "#cbd5e1" : "#334155";
      pCtx.font = "600 10.5px system-ui, sans-serif";
      pCtx.textAlign = "left";
      pCtx.fillText("p", pad.l + 4, pad.t + 8);
      pCtx.textAlign = "right";
      pCtx.fillText("V", w - pad.r, h - 8);

      // Draw full cycle curve
      for (let d = 0; d < 720; d += 4) {
        const p1 = getCyclePoint(d);
        const p2 = getCyclePoint(d + 4);
        const idx = Math.min(3, Math.floor(d / 180));
        pCtx.strokeStyle = STROKES[idx].color;
        pCtx.lineWidth = 2;
        pCtx.beginPath();
        pCtx.moveTo(toX(p1.V), toY(p1.P));
        pCtx.lineTo(toX(p2.V), toY(p2.P));
        pCtx.stroke();
      }

      const cur = getCyclePoint(deg);
      pCtx.fillStyle = "#ef4444";
      pCtx.beginPath();
      pCtx.arc(toX(cur.V), toY(cur.P), 5.5, 0, Math.PI * 2);
      pCtx.fill();
      pCtx.strokeStyle = "#fff";
      pCtx.lineWidth = 2;
      pCtx.stroke();

      pCtx.fillStyle = dark ? "#94a3b8" : "#64748b";
      pCtx.font = "10px system-ui, sans-serif";
      pCtx.textAlign = "right";
      pCtx.fillText("Đồ thị p–V lý tưởng", w - pad.r, pad.t + 6);
    };

    let raf = 0;
    let last = performance.now();
    let lastUi = 0;

    const frame = (now: number) => {
      const dt = Math.min((now - last) / 1000, 0.04);
      last = now;
      if (refState.current.playing) {
        refState.current.thetaDeg = (refState.current.thetaDeg + dt * 95 * refState.current.speed) % 720;
        if (now - lastUi > 90) {
          lastUi = now;
          setThetaDeg(Math.round(refState.current.thetaDeg));
        }
      }
      drawEngine(refState.current.thetaDeg);
      drawPV(refState.current.thetaDeg);
      raf = requestAnimationFrame(frame);
    };

    raf = requestAnimationFrame(frame);
    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
    };
  }, [dark]);

  const strokeIdx = Math.min(3, Math.floor((thetaDeg % 720) / 180));
  const strokeInfo = STROKES[strokeIdx];
  const cardCls = dark ? "bg-slate-900 border-slate-700 text-slate-100" : "bg-slate-50 border-slate-200 text-slate-900";
  const btnCls = dark
    ? "bg-slate-800 border-slate-700 text-slate-200 hover:bg-slate-700"
    : "bg-white border-slate-300 text-slate-700 hover:bg-slate-100";

  const emit = (nextTheta: number, nextSpeed = speed, nextPlaying = playing) => {
    onStateChange?.({
      theta: Math.round(nextTheta),
      speed: nextSpeed,
      playing: nextPlaying,
      stroke: Math.min(3, Math.floor((nextTheta % 720) / 180)),
    });
  };

  const jumpStroke = (idx: number) => {
    const nextTheta = idx * 180 + 40;
    refState.current.thetaDeg = nextTheta;
    refState.current.playing = false;
    setThetaDeg(nextTheta);
    setPlaying(false);
    emit(nextTheta, speed, false);
  };

  return (
    <div className={`w-full h-full overflow-auto p-3 grid grid-cols-1 md:grid-cols-12 gap-3 text-xs ${dark ? "bg-slate-950 text-slate-100" : "bg-white text-slate-900"}`}>
      <div className={`md:col-span-6 rounded-xl border p-1.5 min-h-[260px] ${cardCls}`}>
        <canvas ref={engineRef} className="w-full h-full min-h-[250px] block" />
      </div>

      <div className="md:col-span-6 flex flex-col gap-2">
        <div className={`rounded-xl border p-1.5 h-[180px] ${cardCls}`}>
          <canvas ref={pvRef} className="w-full h-full block" />
        </div>

        <div className="flex flex-wrap gap-1">
          <button
            onClick={() => { const np = !playing; setPlaying(np); refState.current.playing = np; emit(thetaDeg, speed, np); }}
            className="px-2.5 py-1 rounded-md bg-blue-600 text-white font-medium hover:bg-blue-700"
          >
            {playing ? "Tạm dừng" : "Chạy"}
          </button>
          {["1. Nạp", "2. Nén", "3. Cháy–Nở", "4. Thải"].map((label, idx) => (
            <button
              key={label}
              onClick={() => jumpStroke(idx)}
              className={`px-2 py-1 rounded-md border text-[11px] font-medium ${strokeIdx === idx ? "bg-blue-600/15 border-blue-500 text-blue-500" : btnCls}`}
            >
              {label}
            </button>
          ))}
        </div>

        <div className={`rounded-xl border p-2.5 space-y-2 ${cardCls}`}>
          <label className="block">
            <div className="flex justify-between mb-0.5"><span className="font-medium">Góc trục khuỷu θ</span><span className="font-mono font-bold">{thetaDeg}°</span></div>
            <input
              type="range" min={0} max={720} step={1} value={thetaDeg}
              onChange={(e) => {
                const v = Number(e.target.value);
                refState.current.thetaDeg = v; refState.current.playing = false;
                setThetaDeg(v); setPlaying(false); emit(v, speed, false);
              }}
              className="w-full accent-blue-500"
            />
          </label>
          <div className="flex items-center justify-between gap-2">
            <label className="flex-1 flex items-center gap-2">
              <span className="shrink-0 font-medium">Tốc độ {speed.toFixed(1)}x</span>
              <input type="range" min={0.2} max={2.5} step={0.1} value={speed} onChange={(e) => { const v = Number(e.target.value); setSpeed(v); emit(thetaDeg, v, playing); }} className="w-full accent-blue-500" />
            </label>
            <label className="inline-flex items-center gap-1 shrink-0"><input type="checkbox" checked={showLabels} onChange={(e) => setShowLabels(e.target.checked)} /> Nhãn</label>
          </div>
        </div>

        <div className={`rounded-lg border-l-4 px-2.5 py-2 text-[11px] ${dark ? "bg-slate-900 border-blue-500 text-slate-200" : "bg-blue-50 border-blue-600 text-slate-800"}`}>
          <strong>{strokeInfo.name}:</strong> {strokeInfo.desc}
        </div>
      </div>
    </div>
  );
};
