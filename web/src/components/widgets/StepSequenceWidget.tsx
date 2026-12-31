import { ChevronLeft, ChevronRight } from "lucide-react";
import { RichText } from "../RichText";
import { finiteParam, type SimulationParams, useSimulationParams } from "./useSimulationParams";

interface Step {
  title: string;
  body: string;
  code: string;
  activeLine?: number;
  vars?: Record<string, unknown>;
}

type Sequence = SimulationParams & { steps: Step[]; index: number };
const base: Sequence = { steps: [], index: 0 };

function readSteps(value: unknown): Step[] | undefined {
  if (!Array.isArray(value)) return undefined;
  return value.slice(0, 16).flatMap((item) => {
    if (!item || typeof item !== "object" || typeof item.title !== "string" || !item.title.trim()) return [];
    const activeLine = typeof item.activeLine === "number" && Number.isFinite(item.activeLine)
      ? Math.max(1, Math.round(item.activeLine))
      : undefined;
    const vars = item.vars && typeof item.vars === "object" && !Array.isArray(item.vars)
      ? (item.vars as Record<string, unknown>)
      : undefined;
    return [{
      title: item.title.trim().slice(0, 100),
      body: typeof item.body === "string" ? item.body.trim().slice(0, 1500) : "",
      code: typeof item.code === "string" ? item.code.slice(0, 2400) : "",
      activeLine,
      vars,
    }];
  });
}

function applySequence(current: Sequence, values: SimulationParams): Sequence {
  const steps = readSteps(values.steps) ?? current.steps;
  const last = Math.max(0, steps.length - 1);
  const index = Math.round(finiteParam(values.index, Math.min(current.index, last), 0, last));
  return { steps, index };
}

export function StepSequenceWidget({ initialState, externalState, onStateChange }: {
  initialState?: SimulationParams;
  externalState?: SimulationParams;
  onStateChange?: (state: SimulationParams) => void;
}) {
  const report = (params: Sequence) => {
    const step = params.steps[params.index];
    onStateChange?.({ ...params, stepCount: params.steps.length, activeTitle: step?.title, activeBody: step?.body });
  };
  const [sequence, update] = useSimulationParams(base, applySequence, initialState, externalState, report);
  const { steps, index } = sequence;
  const step = steps[index];
  if (!step) return <p className="p-4 text-sm">Thêm các bước để bắt đầu chạy thử.</p>;

  const varEntries = Object.entries(step.vars || {});
  const codeLines = step.code ? step.code.replace(/\r\n/g, "\n").split("\n") : [];

  return (
    <div className="studio-sequence">
      <nav aria-label="Chuyển bước" className="studio-sequence-nav">
        <button type="button" className="studio-icon" disabled={index === 0} aria-label="Bước trước"
          onClick={() => update((state) => applySequence(state, { index: state.index - 1 }))}><ChevronLeft size={16} /></button>
        <label className="flex min-w-0 flex-1 items-center gap-2">
          <span className="shrink-0 text-sm">Bước</span>
          <select aria-label="Bước hiện tại" className="studio-field min-w-0 flex-1" value={index}
            onChange={(event) => update((state) => applySequence(state, { index: Number(event.target.value) }))}>
            {steps.map((item, position) => <option key={position} value={position}>{position + 1}. {item.title}</option>)}
          </select>
        </label>
        <button type="button" className="studio-icon" disabled={index === steps.length - 1} aria-label="Bước tiếp"
          onClick={() => update((state) => applySequence(state, { index: state.index + 1 }))}><ChevronRight size={16} /></button>
      </nav>
      <article className="studio-sequence-step" aria-live="polite">
        <h3 className="font-semibold">{step.title}</h3>
        {step.body && (
          <div className="mt-2 text-sm">
            <RichText compact text={step.body} />
          </div>
        )}
        {codeLines.length > 0 && (
          <div className="mt-3 overflow-x-auto rounded-md bg-[var(--studio-soft)] py-2 font-mono text-xs">
            {codeLines.map((line, i) => {
              const lineNo = i + 1;
              const isActive = step.activeLine === lineNo;
              return (
                <div
                  key={lineNo}
                  className={`flex px-2.5 leading-5 ${
                    isActive ? "bg-blue-500/20 border-l-2 border-blue-500 font-medium" : "border-l-2 border-transparent"
                  }`}
                >
                  {step.activeLine !== undefined && (
                    <span className="w-6 shrink-0 select-none opacity-45 text-right pr-2">{lineNo}</span>
                  )}
                  <pre className="m-0 whitespace-pre">{line || " "}</pre>
                </div>
              );
            })}
          </div>
        )}
        {varEntries.length > 0 && (
          <div className="mt-3 rounded-md border border-[var(--studio-border,rgba(148,163,184,0.35))] overflow-hidden text-xs">
            <table className="w-full border-collapse text-left">
              <tbody>
                {varEntries.map(([k, v]) => (
                  <tr key={k} className="border-t first:border-t-0 border-[var(--studio-border,rgba(148,163,184,0.25))]">
                    <td className="px-2.5 py-1 font-mono font-semibold text-blue-600 dark:text-blue-400">{k}</td>
                    <td className="px-2.5 py-1 font-mono break-all">
                      {typeof v === "object" ? JSON.stringify(v) : String(v)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </article>
    </div>
  );
}
