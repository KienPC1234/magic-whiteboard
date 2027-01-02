import { useEffect, useRef, useState } from "react";
import Matter from "matter-js";
import { Pause, Play, RotateCcw, StepForward } from "lucide-react";
import { finiteParam, type SimulationParams, useSimulationParams } from "./useSimulationParams";

interface BodySpec {
  id?: string;
  shape: "circle" | "rect" | "polygon";
  x: number;
  y: number;
  radius?: number;
  w?: number;
  h?: number;
  sides?: number;
  angle?: number;
  mass?: number;
  friction?: number;
  frictionAir?: number;
  restitution?: number;
  vx?: number;
  vy?: number;
  isStatic?: boolean;
  color?: string;
  label?: string;
}

interface ConstraintSpec {
  bodyA?: string;
  pointA?: [number, number];
  bodyB?: string;
  pointB?: [number, number];
  length?: number;
  stiffness?: number;
  damping?: number;
  kind?: "rod" | "spring";
  color?: string;
}

type MatterSceneState = SimulationParams & {
  title: string;
  gravity: number;
  running: boolean;
  walls: boolean;
  showVectors: boolean;
  showEnergy: boolean;
  bodies: BodySpec[];
  constraints: ConstraintSpec[];
};

const STEP_MS = 1000 / 60;
const PIXELS_PER_METER = 60;
const LOGICAL_W = 640;
const LOGICAL_H = 360;

const DEFAULTS: MatterSceneState = {
  title: "",
  gravity: 9.8,
  running: true,
  walls: true,
  showVectors: true,
  showEnergy: true,
  bodies: [],
  constraints: [],
};

function apply(current: MatterSceneState, patch: SimulationParams): MatterSceneState {
  return {
    title: typeof patch.title === "string" ? patch.title : current.title,
    gravity: finiteParam(patch.gravity, current.gravity, 0, 20),
    running:
      typeof patch.running === "boolean"
        ? patch.running
        : typeof patch.playing === "boolean"
          ? patch.playing
          : current.running,
    walls: typeof patch.walls === "boolean" ? patch.walls : current.walls,
    showVectors: typeof patch.showVectors === "boolean" ? patch.showVectors : current.showVectors,
    showEnergy: typeof patch.showEnergy === "boolean" ? patch.showEnergy : current.showEnergy,
    bodies: Array.isArray(patch.bodies) ? (patch.bodies as BodySpec[]).slice(0, 32) : current.bodies,
    constraints: Array.isArray(patch.constraints) ? (patch.constraints as ConstraintSpec[]).slice(0, 24) : current.constraints,
  };
}

function drawArrow(
  ctx: CanvasRenderingContext2D,
  x0: number,
  y0: number,
  x1: number,
  y1: number,
  color: string
) {
  const dx = x1 - x0;
  const dy = y1 - y0;
  const len = Math.hypot(dx, dy);
  if (len < 6) return;
  const angle = Math.atan2(dy, dx);
  const head = Math.min(9, Math.max(5, len * 0.3));
  ctx.save();
  ctx.strokeStyle = color;
  ctx.fillStyle = color;
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(x0, y0);
  ctx.lineTo(x1, y1);
  ctx.stroke();
  ctx.beginPath();
  ctx.moveTo(x1, y1);
  ctx.lineTo(x1 - head * Math.cos(angle - Math.PI / 6), y1 - head * Math.sin(angle - Math.PI / 6));
  ctx.lineTo(x1 - head * Math.cos(angle + Math.PI / 6), y1 - head * Math.sin(angle + Math.PI / 6));
  ctx.closePath();
  ctx.fill();
  ctx.restore();
}

function drawSpring(
  ctx: CanvasRenderingContext2D,
  x0: number,
  y0: number,
  x1: number,
  y1: number,
  color: string
) {
  const dx = x1 - x0;
  const dy = y1 - y0;
  const len = Math.hypot(dx, dy);
  if (len < 8) return;
  const coils = Math.max(6, Math.min(14, Math.round(len / 14)));
  const amp = 6;
  const ux = dx / len;
  const uy = dy / len;
  const nx = -uy;
  const ny = ux;
  ctx.save();
  ctx.strokeStyle = color;
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(x0, y0);
  const lead = 0.1;
  ctx.lineTo(x0 + dx * lead, y0 + dy * lead);
  for (let i = 1; i < coils; i += 1) {
    const t = lead + ((1 - 2 * lead) * i) / coils;
    const sign = i % 2 === 0 ? -1 : 1;
    ctx.lineTo(x0 + dx * t + nx * amp * sign, y0 + dy * t + ny * amp * sign);
  }
  ctx.lineTo(x0 + dx * (1 - lead), y0 + dy * (1 - lead));
  ctx.lineTo(x1, y1);
  ctx.stroke();
  ctx.restore();
}

interface MatterSceneWidgetProps {
  dark: boolean;
  externalState?: SimulationParams;
  initialState?: SimulationParams;
  onStateChange?: (state: Record<string, unknown>) => void;
  onRendered?: () => void;
  onFailed?: (error: string) => void;
}

export function MatterSceneWidget({ dark, externalState, initialState, onStateChange, onRendered, onFailed }: MatterSceneWidgetProps) {
  const [params, setParams] = useSimulationParams(DEFAULTS, apply, initialState, externalState, onStateChange);
  const { title, gravity, running, walls, showVectors, showEnergy, bodies, constraints } = params;
  const [resetTick, setResetTick] = useState(0);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const runningRef = useRef(running);
  const gravityRef = useRef(gravity);
  const darkRef = useRef(dark);
  const showVectorsRef = useRef(showVectors);
  const showEnergyRef = useRef(showEnergy);
  const stepRef = useRef(false);

  runningRef.current = running;
  gravityRef.current = gravity;
  darkRef.current = dark;
  showVectorsRef.current = showVectors;
  showEnergyRef.current = showEnergy;

  const update = (patch: Partial<MatterSceneState>) => setParams((cur) => apply(cur, patch));

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      onFailed?.("Không mở được canvas 2D cho mô phỏng Matter.js.");
      return;
    }

    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = LOGICAL_W * dpr;
    canvas.height = LOGICAL_H * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const engine = Matter.Engine.create({
      gravity: { x: 0, y: gravityRef.current, scale: PIXELS_PER_METER / 1_000_000 },
    });
    const world = engine.world;

    const palette = ["#2563eb", "#ea580c", "#059669", "#7c3aed", "#db2777"];
    const bodyMap = new Map<string, Matter.Body>();
    const metaMap = new Map<number, { color: string; label?: string }>();
    const constraintKinds: Array<{ c: Matter.Constraint; kind: "rod" | "spring"; color: string }> = [];

    if (walls) {
      const wallOpts = { isStatic: true, friction: 0.25, restitution: 0.2 };
      const floor = Matter.Bodies.rectangle(LOGICAL_W / 2, LOGICAL_H - 12, LOGICAL_W + 40, 24, wallOpts);
      const left = Matter.Bodies.rectangle(-12, LOGICAL_H / 2, 24, LOGICAL_H, wallOpts);
      const right = Matter.Bodies.rectangle(LOGICAL_W + 12, LOGICAL_H / 2, 24, LOGICAL_H, wallOpts);
      Matter.Composite.add(world, [floor, left, right]);
    }

    bodies.forEach((spec, idx) => {
      const px = Number(spec.x);
      const py = Number(spec.y);
      const x = Number.isFinite(px) ? px : LOGICAL_W / 2;
      const y = Number.isFinite(py) ? py : LOGICAL_H / 2;
      const opts: Matter.IChamferableBodyDefinition = {
        isStatic: Boolean(spec.isStatic),
        friction: spec.friction ?? 0.1,
        frictionAir: spec.frictionAir ?? 0.002,
        restitution: spec.restitution ?? 0.8,
        angle: ((spec.angle ?? 0) * Math.PI) / 180,
      };
      let body: Matter.Body;
      if (spec.shape === "rect") {
        body = Matter.Bodies.rectangle(x, y, Math.max(8, spec.w ?? 60), Math.max(8, spec.h ?? 36), opts);
      } else if (spec.shape === "polygon") {
        const sides = Math.max(3, Math.min(10, Math.round(spec.sides ?? 5)));
        body = Matter.Bodies.polygon(x, y, sides, Math.max(8, spec.radius ?? 24), opts);
      } else {
        body = Matter.Bodies.circle(x, y, Math.max(6, spec.radius ?? 20), opts);
      }
      if (!spec.isStatic && spec.mass && spec.mass > 0) {
        Matter.Body.setMass(body, spec.mass);
      }
      if (!spec.isStatic && (spec.vx || spec.vy)) {
        Matter.Body.setVelocity(body, {
          x: ((spec.vx ?? 0) * PIXELS_PER_METER * STEP_MS) / 1000,
          y: ((spec.vy ?? 0) * PIXELS_PER_METER * STEP_MS) / 1000,
        });
      }
      const color = spec.color || (spec.isStatic ? "#64748b" : palette[idx % palette.length]);
      metaMap.set(body.id, { color, label: spec.label });
      if (spec.id) bodyMap.set(spec.id, body);
      Matter.Composite.add(world, body);
    });

    constraints.forEach((cs) => {
      const bA = cs.bodyA ? bodyMap.get(cs.bodyA) : undefined;
      const bB = cs.bodyB ? bodyMap.get(cs.bodyB) : undefined;
      if (!bA && !cs.pointA) return;
      if (!bB && !cs.pointB) return;
      const kind = cs.kind || ((cs.stiffness ?? 0.9) < 0.2 ? "spring" : "rod");
      const cOpts: Matter.IConstraintDefinition = {
        stiffness: cs.stiffness ?? (kind === "spring" ? 0.04 : 0.98),
        damping: cs.damping ?? (kind === "spring" ? 0.02 : 0.0),
      };
      if (bA) cOpts.bodyA = bA;
      else if (cs.pointA) cOpts.pointA = { x: cs.pointA[0], y: cs.pointA[1] };
      if (bB) cOpts.bodyB = bB;
      else if (cs.pointB) cOpts.pointB = { x: cs.pointB[0], y: cs.pointB[1] };
      if (typeof cs.length === "number" && Number.isFinite(cs.length)) {
        cOpts.length = cs.length;
      }
      const constraint = Matter.Constraint.create(cOpts);
      constraintKinds.push({ c: constraint, kind, color: cs.color || (kind === "spring" ? "#f59e0b" : "#64748b") });
      Matter.Composite.add(world, constraint);
    });

    // Direct mouse/touch dragging & throwing
    const mouse = Matter.Mouse.create(canvas);
    const scaleX = () => LOGICAL_W / Math.max(1, canvas.clientWidth);
    const scaleY = () => LOGICAL_H / Math.max(1, canvas.clientHeight);
    mouse.pixelRatio = 1;
    const syncMouseScale = () => {
      Matter.Mouse.setScale(mouse, { x: scaleX(), y: scaleY() });
    };
    syncMouseScale();
    const mouseConstraint = Matter.MouseConstraint.create(engine, {
      mouse,
      constraint: { stiffness: 0.2, render: { visible: false } },
    });
    Matter.Composite.add(world, mouseConstraint);

    let collisionCount = 0;
    const flashes: Array<{ x: number; y: number; ttl: number }> = [];
    Matter.Events.on(engine, "collisionStart", (evt) => {
      for (const pair of evt.pairs) {
        if (pair.bodyA.isStatic && pair.bodyB.isStatic) continue;
        collisionCount += 1;
        const sup = pair.collision.supports?.[0];
        if (sup) flashes.push({ x: sup.x, y: sup.y, ttl: 18 });
      }
    });

    const resizeObserver = new ResizeObserver(syncMouseScale);
    resizeObserver.observe(canvas);

    let rafId = 0;
    let lastTime = performance.now();
    let accumulated = 0;

    const advance = () => {
      Matter.Engine.update(engine, STEP_MS);
      for (let i = flashes.length - 1; i >= 0; i -= 1) {
        flashes[i].ttl -= 1;
        if (flashes[i].ttl <= 0) flashes.splice(i, 1);
      }
    };

    const draw = (now: number) => {
      const elapsed = Math.min(STEP_MS * 4, now - lastTime);
      lastTime = now;
      engine.gravity.y = gravityRef.current;

      if (runningRef.current) {
        accumulated += elapsed;
        while (accumulated >= STEP_MS) {
          advance();
          accumulated -= STEP_MS;
        }
      } else {
        accumulated = 0;
        if (stepRef.current) advance();
      }
      stepRef.current = false;

      const isDark = darkRef.current;
      ctx.clearRect(0, 0, LOGICAL_W, LOGICAL_H);
      ctx.fillStyle = isDark ? "#0f172a" : "#faf9f2";
      ctx.fillRect(0, 0, LOGICAL_W, LOGICAL_H);

      // Grid
      ctx.strokeStyle = isDark ? "rgba(148,163,184,0.12)" : "rgba(15,23,42,0.07)";
      ctx.lineWidth = 1;
      for (let gx = 0; gx <= LOGICAL_W; gx += 40) {
        ctx.beginPath();
        ctx.moveTo(gx, 0);
        ctx.lineTo(gx, LOGICAL_H);
        ctx.stroke();
      }
      for (let gy = 0; gy <= LOGICAL_H; gy += 40) {
        ctx.beginPath();
        ctx.moveTo(0, gy);
        ctx.lineTo(LOGICAL_W, gy);
        ctx.stroke();
      }

      if (walls) {
        ctx.fillStyle = isDark ? "#334155" : "#cbd5e1";
        ctx.fillRect(0, LOGICAL_H - 24, LOGICAL_W, 24);
      }

      // Constraints (rods & springs)
      for (const item of constraintKinds) {
        const pA = Matter.Constraint.pointAWorld(item.c);
        const pB = Matter.Constraint.pointBWorld(item.c);
        if (item.kind === "spring") {
          drawSpring(ctx, pA.x, pA.y, pB.x, pB.y, item.color);
        } else {
          ctx.strokeStyle = isDark ? "#94a3b8" : item.color;
          ctx.lineWidth = 2.5;
          ctx.beginPath();
          ctx.moveTo(pA.x, pA.y);
          ctx.lineTo(pB.x, pB.y);
          ctx.stroke();
        }
        ctx.fillStyle = isDark ? "#e2e8f0" : "#1e293b";
        if (!item.c.bodyA) {
          ctx.beginPath();
          ctx.arc(pA.x, pA.y, 4, 0, Math.PI * 2);
          ctx.fill();
        }
        if (!item.c.bodyB) {
          ctx.beginPath();
          ctx.arc(pB.x, pB.y, 4, 0, Math.PI * 2);
          ctx.fill();
        }
      }

      // Bodies
      let keTotal = 0;
      let peTotal = 0;
      const g = gravityRef.current;

      for (const b of Matter.Composite.allBodies(world)) {
        const meta = metaMap.get(b.id);
        if (!meta && b.isStatic) continue;
        const fill = meta?.color || (b.isStatic ? "#64748b" : "#2563eb");

        ctx.save();
        ctx.beginPath();
        ctx.moveTo(b.vertices[0].x, b.vertices[0].y);
        for (let i = 1; i < b.vertices.length; i += 1) {
          ctx.lineTo(b.vertices[i].x, b.vertices[i].y);
        }
        ctx.closePath();
        ctx.fillStyle = fill;
        ctx.fill();
        ctx.lineWidth = 1.5;
        ctx.strokeStyle = isDark ? "#e2e8f0" : "#ffffff";
        ctx.stroke();

        if (meta?.label) {
          ctx.fillStyle = "#ffffff";
          ctx.font = "600 11px system-ui, sans-serif";
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.fillText(meta.label, b.position.x, b.position.y);
        }
        ctx.restore();

        if (!b.isStatic) {
          const vMsX = (b.velocity.x * 1000) / (STEP_MS * PIXELS_PER_METER);
          const vMsY = (b.velocity.y * 1000) / (STEP_MS * PIXELS_PER_METER);
          const speedSq = vMsX * vMsX + vMsY * vMsY;
          const hMeters = Math.max(0, (LOGICAL_H - 24 - b.position.y) / PIXELS_PER_METER);
          keTotal += 0.5 * b.mass * speedSq;
          peTotal += b.mass * g * hMeters;

          if (showVectorsRef.current) {
            drawArrow(ctx, b.position.x, b.position.y, b.position.x + b.velocity.x * 4.5, b.position.y + b.velocity.y * 4.5, "#16a34a");
          }
        }
      }

      // Collision impact rings
      for (const fl of flashes) {
        const r = 6 + (18 - fl.ttl) * 0.9;
        ctx.save();
        ctx.strokeStyle = `rgba(249, 115, 22, ${fl.ttl / 18})`;
        ctx.lineWidth = 2;
        ctx.beginPath();
        ctx.arc(fl.x, fl.y, r, 0, Math.PI * 2);
        ctx.stroke();
        ctx.restore();
      }

      // HUD readout
      if (showEnergyRef.current) {
        ctx.fillStyle = isDark ? "#cbd5e1" : "#334155";
        ctx.font = "11px ui-monospace, SFMono-Regular, Menlo, monospace";
        ctx.fillText(
          `Wđ ${keTotal.toFixed(1)} · Wt ${peTotal.toFixed(1)} · W ${(keTotal + peTotal).toFixed(1)} (mô hình) · Va chạm ${collisionCount}`,
          12,
          18
        );
      }

      rafId = window.requestAnimationFrame(draw);
    };

    rafId = window.requestAnimationFrame((now) => {
      try {
        draw(now);
        onRendered?.();
      } catch (error) {
        onFailed?.(error instanceof Error ? error.message : "Không vẽ được cảnh Matter.js.");
      }
    });
    return () => {
      window.cancelAnimationFrame(rafId);
      resizeObserver.disconnect();
      Matter.World.clear(world, false);
      Matter.Engine.clear(engine);
    };
  }, [bodies, constraints, walls, resetTick]);

  return (
    <section className="studio-native" aria-label={title || "Matter.js Scene"}>
      <div className="studio-native-bar">
        <div className="text-xs font-semibold truncate text-slate-900 dark:text-slate-100">
          {title || "Cảnh cơ học tương tác (kéo thả trực tiếp)"}
        </div>
        <div className="studio-native-actions">
          <button type="button" className="studio-button" onClick={() => update({ running: !running })}>
            {running ? <Pause size={14} /> : <Play size={14} />}
            {running ? "Tạm dừng" : "Chạy"}
          </button>
          <button
            type="button"
            disabled={running}
            className="studio-icon"
            title="Tiến một bước"
            aria-label="Tiến một bước"
            onClick={() => { stepRef.current = true; }}
          >
            <StepForward size={16} />
          </button>
          <button
            type="button"
            className="studio-icon"
            title="Chạy lại từ đầu"
            aria-label="Chạy lại từ đầu"
            onClick={() => setResetTick((t) => t + 1)}
          >
            <RotateCcw size={16} />
          </button>
        </div>
      </div>
      <div className="studio-native-stage studio-matter-stage">
        <canvas ref={canvasRef} role="img" aria-label={title || "Mô phỏng cơ học Matter.js"} className="cursor-grab active:cursor-grabbing" />
      </div>
      <div className="studio-native-controls">
        <label>
          <span>Trọng lực</span>
          <output>{gravity.toFixed(1)} m/s²</output>
          <input
            type="range"
            aria-label="Trọng lực"
            min={0}
            max={20}
            step={0.2}
            value={gravity}
            onChange={(e) => update({ gravity: Number(e.target.value) })}
          />
        </label>
        <label className="inline-flex items-center gap-1.5 text-xs cursor-pointer">
          <input type="checkbox" checked={showVectors} onChange={(e) => update({ showVectors: e.target.checked })} />
          <span>Vector vận tốc</span>
        </label>
        <label className="inline-flex items-center gap-1.5 text-xs cursor-pointer">
          <input type="checkbox" checked={showEnergy} onChange={(e) => update({ showEnergy: e.target.checked })} />
          <span>Năng lượng</span>
        </label>
      </div>
    </section>
  );
}
