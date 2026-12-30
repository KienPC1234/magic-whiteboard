import { lazy, Suspense } from "react";

const MatterPhysicsWidget = lazy(() => import("./MatterPhysicsWidget").then((module) => ({ default: module.MatterPhysicsWidget })));
const MafsWaveWidget = lazy(() => import("./MafsWaveWidget").then((module) => ({ default: module.MafsWaveWidget })));
const HeatEngineFlowWidget = lazy(() => import("./HeatEngineFlowWidget").then((module) => ({ default: module.HeatEngineFlowWidget })));
const HeatEnginePistonWidget = lazy(() => import("./HeatEnginePistonWidget").then((module) => ({ default: module.HeatEnginePistonWidget })));
const FourStrokeEngineWidget = lazy(() => import("./FourStrokeEngineWidget").then((module) => ({ default: module.FourStrokeEngineWidget })));
const CodeTraceWidget = lazy(() => import("./CodeTraceWidget").then((module) => ({ default: module.CodeTraceWidget })));
const FlashcardAudioWidget = lazy(() => import("./FlashcardAudioWidget").then((module) => ({ default: module.FlashcardAudioWidget })));

const widgets = {
  "matter-physics": MatterPhysicsWidget,
  "mafs-wave": MafsWaveWidget,
  "heat-engine-flow": HeatEngineFlowWidget,
  "heat-engine-piston": HeatEnginePistonWidget,
  "four-stroke-engine": FourStrokeEngineWidget,
  "code-trace": CodeTraceWidget,
  "flashcard-audio": FlashcardAudioWidget,
};

type WidgetKey = keyof typeof widgets;
const keys = Object.keys(widgets) as WidgetKey[];

export function hasNativeWidget(simKey?: string | null, url?: string | null): WidgetKey | null {
  return keys.find((key) => simKey === key || url === `native://${key}` || url?.split(/[/?#]/).includes(`${key}.html`)) ?? null;
}

interface NativeWidgetProps {
  simKey: string;
  dark: boolean;
  externalState?: Record<string, any>;
  initialState?: Record<string, any>;
  onStateChange?: (state: Record<string, any>) => void;
}

export function NativeWidgetRenderer({ simKey, dark, externalState, initialState, onStateChange }: NativeWidgetProps) {
  const key = hasNativeWidget(simKey);
  if (!key) return null;
  const Widget = widgets[key];
  const supportsInitialState =
    key === "matter-physics" ||
    key === "mafs-wave" ||
    key === "code-trace" ||
    key === "flashcard-audio";
  return (
    <Suspense fallback={<p className="p-4 text-sm" role="status">Đang tải mô phỏng…</p>}>
      <Widget
        dark={dark}
        externalState={supportsInitialState ? externalState : externalState || initialState}
        initialState={initialState}
        onStateChange={onStateChange}
      />
    </Suspense>
  );
}
