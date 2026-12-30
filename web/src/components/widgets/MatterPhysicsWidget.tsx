import React, { useEffect, useRef, useState } from "react";
import Matter from "matter-js";
import { Pause, Play, RotateCcw, StepForward } from "lucide-react";

import { finiteParam, type SimulationParams, useSimulationParams } from "./useSimulationParams";

export type MatterMode = "pendulum" | "projectile" | "collision";

interface MatterPhysicsWidgetProps {
  dark: boolean;
  externalState?: SimulationParams;
  initialState?: SimulationParams;
  onStateChange?: (state: Record<string, any>) => void;
}

const MODE_LABELS: Record<MatterMode, string> = {
  pendulum: "Con lắc đơn",
  projectile: "Ném xiên",
  collision: "Va chạm 2 vật",
};

const STEP_MS = 1000 / 60;
const PIXELS_PER_METER = 60;
const DEFAULTS = { mode: "pendulum" as MatterMode, gravity: 9.8, restitution: 0.92, angle: 45, speed: 12, running: true };

const apply = (current: typeof DEFAULTS, values: SimulationParams): typeof DEFAULTS => ({
  mode: values.mode === "pendulum" || values.mode === "projectile" || values.mode === "collision" ? values.mode : current.mode,
  gravity: finiteParam(values.gravity, current.gravity, 1.6, 20),
  restitution: finiteParam(values.restitution, current.restitution, 0.2, 1),
  angle: finiteParam(values.angle, current.angle, 10, 80),
  speed: finiteParam(values.speed, current.speed, 4, 22),
  running: typeof values.running === "boolean" ? values.running : typeof values.playing === "boolean" ? values.playing : current.running,
});

export function MatterPhysicsWidget({ dark, externalState, initialState, onStateChange }: MatterPhysicsWidgetProps) {
  const [params, setParams] = useSimulationParams(DEFAULTS, apply, initialState, externalState, onStateChange);
  const { mode, running, gravity, restitution, angle: angleDeg, speed } = params;
  const [resetTick, setResetTick] = useState(0);
  const canvasRef = useRef<HTMLCanvasElement>(null);
  const runningRef = useRef(running);
  const gravityRef = useRef(gravity);
  const darkRef = useRef(dark);
  const stepRef = useRef(false);
  runningRef.current = running;
  gravityRef.current = gravity;
  darkRef.current = dark;

  const update = (patch: Partial<typeof DEFAULTS>) => setParams((current) => apply(current, patch));

  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    if (!ctx) return;

    const width = 640;
    const height = 340;
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    canvas.width = width * dpr;
    canvas.height = height * dpr;
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);

    const engine = Matter.Engine.create({
      gravity: { x: 0, y: gravityRef.current, scale: PIXELS_PER_METER / 1_000_000 },
    });
    const world = engine.world;
    const launchSpeed = speed * PIXELS_PER_METER * STEP_MS / 1000;
    const trail: Array<{ x: number; y: number }> = [];

    const wallOpts = { isStatic: true, friction: 0.1, restitution: 0 };
    const floor = Matter.Bodies.rectangle(width / 2, height - 14, width + 40, 28, wallOpts);
    Matter.Composite.add(world, [floor]);

    let anchorPoint: { x: number; y: number } | null = null;
    let trackedBody: Matter.Body | null = null;

    if (mode === "pendulum") {
      anchorPoint = { x: width / 2, y: 42 };
      const len = 195;
      const rad = (Math.max(10, Math.min(80, angleDeg)) * Math.PI) / 180;
      const bx = anchorPoint.x + len * Math.sin(rad);
      const by = anchorPoint.y + len * Math.cos(rad);
      const bob = Matter.Bodies.circle(bx, by, 22, {
        restitution: 0.95,
        frictionAir: 0.001,
        density: 0.01,
      });
      const rope = Matter.Constraint.create({
        pointA: anchorPoint,
        bodyB: bob,
        length: len,
        stiffness: 0.99,
      });
      Matter.Composite.add(world, [bob, rope]);
      trackedBody = bob;
    } else if (mode === "projectile") {
      const leftWall = Matter.Bodies.rectangle(-14, height / 2, 28, height, wallOpts);
      const rightWall = Matter.Bodies.rectangle(width + 14, height / 2, 28, height, wallOpts);
      Matter.Composite.add(world, [leftWall, rightWall]);
      const rad = (Math.max(10, Math.min(85, angleDeg)) * Math.PI) / 180;
      const ball = Matter.Bodies.circle(56, height - 56, 15, {
        restitution,
        frictionAir: 0.002,
        friction: 0.02,
      });
      Matter.Body.setVelocity(ball, {
        x: Math.cos(rad) * launchSpeed,
        y: -Math.sin(rad) * launchSpeed,
      });
      Matter.Composite.add(world, [ball]);
      trackedBody = ball;
    } else {
      const leftWall = Matter.Bodies.rectangle(10, height / 2, 20, height, wallOpts);
      const rightWall = Matter.Bodies.rectangle(width - 10, height / 2, 20, height, wallOpts);
      const b1 = Matter.Bodies.circle(130, height - 56, 26, {
        restitution,
        friction: 0,
        frictionAir: 0,
        density: 0.006,
      });
      const b2 = Matter.Bodies.circle(470, height - 56, 22, {
        restitution,
        friction: 0,
        frictionAir: 0,
        density: 0.004,
      });
      Matter.Body.setVelocity(b1, { x: launchSpeed, y: 0 });
      Matter.Body.setVelocity(b2, { x: -launchSpeed * 0.6, y: 0 });
      Matter.Composite.add(world, [leftWall, rightWall, b1, b2]);
      trackedBody = b1;
    }

    let rafId = 0;
    let lastTime = performance.now();
    let frameCount = 0;
    let accumulated = 0;

    const advance = () => {
      Matter.Engine.update(engine, STEP_MS);
      frameCount += 1;
      if (trackedBody && frameCount % 2 === 0) {
        trail.push({ x: trackedBody.position.x, y: trackedBody.position.y });
        if (trail.length > 90) trail.shift();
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
      const dark = darkRef.current;

      ctx.clearRect(0, 0, width, height);
      ctx.fillStyle = dark ? "#1b2622" : "#faf9f2";
      ctx.fillRect(0, 0, width, height);

      // Subtle grid
      ctx.strokeStyle = dark ? "#2a3932" : "#dce2d6";
      ctx.lineWidth = 1;
      for (let gx = 0; gx <= width; gx += 40) {
        ctx.beginPath();
        ctx.moveTo(gx, 0);
        ctx.lineTo(gx, height);
        ctx.stroke();
      }
      for (let gy = 0; gy <= height; gy += 40) {
        ctx.beginPath();
        ctx.moveTo(0, gy);
        ctx.lineTo(width, gy);
        ctx.stroke();
      }

      // Floor
      ctx.fillStyle = dark ? "#3b4d44" : "#c7d3c6";
      ctx.fillRect(0, height - 28, width, 28);

      // Motion trail
      if (trail.length > 1) {
        ctx.beginPath();
        ctx.moveTo(trail[0].x, trail[0].y);
        for (let i = 1; i < trail.length; i += 1) {
          ctx.lineTo(trail[i].x, trail[i].y);
        }
        ctx.strokeStyle = dark ? "rgba(96,165,250,0.45)" : "rgba(37,99,235,0.35)";
        ctx.lineWidth = 2;
        ctx.stroke();
      }

      // Pendulum rope & pivot
      if (anchorPoint && trackedBody) {
        ctx.beginPath();
        ctx.moveTo(anchorPoint.x, anchorPoint.y);
        ctx.lineTo(trackedBody.position.x, trackedBody.position.y);
        ctx.strokeStyle = dark ? "#94a3b8" : "#475569";
        ctx.lineWidth = 2.5;
        ctx.stroke();

        ctx.beginPath();
        ctx.arc(anchorPoint.x, anchorPoint.y, 5, 0, Math.PI * 2);
        ctx.fillStyle = dark ? "#e2e8f0" : "#1e293b";
        ctx.fill();
      }

      // Bodies
      const bodies = Matter.Composite.allBodies(world);
      bodies.forEach((b, idx) => {
        if (b.isStatic) return;
        ctx.save();
        ctx.translate(b.position.x, b.position.y);
        ctx.rotate(b.angle);
        const r = b.circleRadius || 16;
        ctx.beginPath();
        ctx.arc(0, 0, r, 0, Math.PI * 2);
        const fill = idx % 2 === 0 ? "#2563eb" : "#ea580c";
        ctx.fillStyle = fill;
        ctx.fill();
        ctx.lineWidth = 2;
        ctx.strokeStyle = dark ? "#e2e8f0" : "#ffffff";
        ctx.stroke();

        // Velocity vector arrow
        const vx = b.velocity.x * 4;
        const vy = b.velocity.y * 4;
        if (Math.hypot(vx, vy) > 4) {
          ctx.rotate(-b.angle);
          ctx.beginPath();
          ctx.moveTo(0, 0);
          ctx.lineTo(vx, vy);
          ctx.strokeStyle = "#16a34a";
          ctx.lineWidth = 2;
          ctx.stroke();
        }
        ctx.restore();
      });

      // Live HUD readout (drawn directly on canvas, zero React state churn)
      if (trackedBody) {
        const v = Math.hypot(trackedBody.velocity.x, trackedBody.velocity.y) * 1000 / (STEP_MS * PIXELS_PER_METER);
        ctx.fillStyle = dark ? "#cbd5e1" : "#334155";
        ctx.font = "12px ui-monospace, SFMono-Regular, Menlo, monospace";
        ctx.fillText(
          `Độ cao ${((height - 28 - trackedBody.position.y) / PIXELS_PER_METER).toFixed(2)} m  ·  Tốc độ ${v.toFixed(2)} m/s`,
          12,
          22
        );
      }

      rafId = window.requestAnimationFrame(draw);
    };

    rafId = window.requestAnimationFrame(draw);
    return () => {
      window.cancelAnimationFrame(rafId);
      Matter.World.clear(world, false);
      Matter.Engine.clear(engine);
    };
  }, [mode, resetTick, restitution, angleDeg, speed]);

  return (
    <section className="studio-native" aria-label="Matter.js">
      <div className="studio-native-bar">
        <div className="studio-native-modes" aria-label="Chế độ cơ học">
          {Object.entries(MODE_LABELS).map(([value, label]) => (
            <button type="button" key={value} className="studio-button" aria-pressed={mode === value}
              onClick={() => update({ mode: value as MatterMode })}>{label}</button>
          ))}
        </div>
        <div className="studio-native-actions">
          <button type="button" className="studio-button" onClick={() => update({ running: !running })}>
            {running ? <Pause size={14} /> : <Play size={14} />}{running ? "Tạm dừng" : "Chạy"}
          </button>
          <button type="button" disabled={running} className="studio-icon" title="Tiến một bước" aria-label="Tiến một bước"
            onClick={() => { stepRef.current = true; }}><StepForward size={16} /></button>
          <button type="button" className="studio-icon" title="Chạy lại từ đầu" aria-label="Chạy lại từ đầu"
            onClick={() => setResetTick((tick) => tick + 1)}><RotateCcw size={16} /></button>
        </div>
      </div>
      <div className="studio-native-stage studio-matter-stage">
        <canvas ref={canvasRef} role="img" aria-label={MODE_LABELS[mode]} />
      </div>
      <div className="studio-native-controls">
        <label><span>Trọng lực</span><output>{gravity.toFixed(1)} m/s²</output>
          <input type="range" aria-label="Trọng lực" min={1.6} max={20} step={0.2} value={gravity}
            onChange={(event) => update({ gravity: Number(event.target.value) })} />
        </label>
        {mode !== "collision" && (
          <label><span>{mode === "projectile" ? "Góc ném" : "Góc lệch ban đầu"}</span><output>{angleDeg}°</output>
            <input type="range" min={10} max={80} step={1} value={angleDeg} onChange={(event) => update({ angle: Number(event.target.value) })} />
          </label>
        )}
        {mode !== "pendulum" && (
          <>
            <label><span>{mode === "collision" ? "Tốc độ vật 1" : "Tốc độ ban đầu"}</span><output>{speed} m/s</output>
              <input type="range" min={4} max={22} step={1} value={speed} onChange={(event) => update({ speed: Number(event.target.value) })} />
            </label>
            <label><span>Hệ số đàn hồi</span><output>{restitution.toFixed(2)}</output>
              <input type="range" min={0.2} max={1} step={0.02} value={restitution}
                onChange={(event) => update({ restitution: Number(event.target.value) })} />
            </label>
          </>
        )}
      </div>
    </section>
  );
}
