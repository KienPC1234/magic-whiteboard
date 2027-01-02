import { Component, lazy, Suspense, type ReactNode } from "react";
import { RenderCommit } from "./RenderCommit";

const MatterPhysicsWidget = lazy(() => import("./MatterPhysicsWidget").then((module) => ({ default: module.MatterPhysicsWidget })));
const MafsWaveWidget = lazy(() => import("./MafsWaveWidget").then((module) => ({ default: module.MafsWaveWidget })));
const HeatEngineFlowWidget = lazy(() => import("./HeatEngineFlowWidget").then((module) => ({ default: module.HeatEngineFlowWidget })));
const HeatEnginePistonWidget = lazy(() => import("./HeatEnginePistonWidget").then((module) => ({ default: module.HeatEnginePistonWidget })));
const FourStrokeEngineWidget = lazy(() => import("./FourStrokeEngineWidget").then((module) => ({ default: module.FourStrokeEngineWidget })));
const CodeTraceWidget = lazy(() => import("./CodeTraceWidget").then((module) => ({ default: module.CodeTraceWidget })));
const FlashcardAudioWidget = lazy(() => import("./FlashcardAudioWidget").then((module) => ({ default: module.FlashcardAudioWidget })));
const StepSequenceWidget = lazy(() => import("./StepSequenceWidget").then((module) => ({ default: module.StepSequenceWidget })));
const DataTableWidget = lazy(() => import("./DataTableWidget").then((module) => ({ default: module.DataTableWidget })));
const RecallCardWidget = lazy(() => import("./RecallCardWidget").then((module) => ({ default: module.RecallCardWidget })));
const FormulaExplorerWidget = lazy(() => import("./FormulaExplorerWidget").then((module) => ({ default: module.FormulaExplorerWidget })));
const MafsSceneWidget = lazy(() => import("./MafsSceneWidget").then((module) => ({ default: module.MafsSceneWidget })));
const FunctionPlotWidget = lazy(() => import("./FunctionPlotWidget").then((module) => ({ default: module.FunctionPlotWidget })));
const PlotlyWidget = lazy(() => import("./PlotlyWidget").then((module) => ({ default: module.PlotlyWidget })));
const MatterSceneWidget = lazy(() => import("./MatterSceneWidget").then((module) => ({ default: module.MatterSceneWidget })));

const widgets = {
  "matter-physics": MatterPhysicsWidget,
  "mafs-wave": MafsWaveWidget,
  "heat-engine-flow": HeatEngineFlowWidget,
  "heat-engine-piston": HeatEnginePistonWidget,
  "four-stroke-engine": FourStrokeEngineWidget,
  "code-trace": CodeTraceWidget,
  "flashcard-audio": FlashcardAudioWidget,
  "step-sequence": StepSequenceWidget,
  "data-table": DataTableWidget,
  "recall-card": RecallCardWidget,
  "formula-explorer": FormulaExplorerWidget,
  "mafs-scene": MafsSceneWidget,
  "function-plot": FunctionPlotWidget,
  "plotly-chart": PlotlyWidget,
  "matter-scene": MatterSceneWidget,
};

type WidgetKey = keyof typeof widgets;
const keys = Object.keys(widgets) as WidgetKey[];

export function hasNativeWidget(simKey?: string | null, url?: string | null): WidgetKey | null {
  return keys.find((key) => simKey === key || url === `native://${key}` || url?.split(/[/?#]/).includes(`${key}.html`)) ?? null;
}

class WidgetErrorBoundary extends Component<{ children: ReactNode; resetKey: string; onFailed?: (error: string) => void }, { hasError: boolean; message: string }> {
  state = { hasError: false, message: "" };

  static getDerivedStateFromError(error: Error) {
    return { hasError: true, message: error?.message || "Không hiển thị được widget." };
  }

  componentDidCatch(error: Error) {
    this.props.onFailed?.(error.message || "Không hiển thị được widget.");
  }

  componentDidUpdate(prevProps: { resetKey: string }) {
    if (this.state.hasError && prevProps.resetKey !== this.props.resetKey) {
      this.setState({ hasError: false, message: "" });
    }
  }

  render() {
    if (this.state.hasError) {
      return (
        <div className="p-4 text-xs space-y-2" role="alert">
          <p className="font-semibold">Lỗi hiển thị widget</p>
          <p className="opacity-75 break-words">{this.state.message}</p>
          <button
            type="button"
            className="studio-button studio-button-sm"
            onClick={() => this.setState({ hasError: false, message: "" })}
          >
            Thử lại
          </button>
        </div>
      );
    }
    return this.props.children;
  }
}

interface NativeWidgetProps {
  simKey: string;
  dark: boolean;
  externalState?: Record<string, any>;
  initialState?: Record<string, any>;
  onStateChange?: (state: Record<string, any>) => void;
  revision?: number;
  onRendered?: () => void;
  onFailed?: (error: string) => void;
}

const reportsReadiness = new Set<WidgetKey>(["plotly-chart", "function-plot", "matter-scene", "mafs-scene"]);

export function NativeWidgetRenderer({
  simKey, dark, externalState, initialState, onStateChange, revision, onRendered, onFailed,
}: NativeWidgetProps) {
  const key = hasNativeWidget(simKey);
  if (!key) return null;
  const Widget = widgets[key];
  const managed = reportsReadiness.has(key);
  return (
    <WidgetErrorBoundary resetKey={`${key}:${revision ?? 0}`} onFailed={onFailed}>
      <Suspense fallback={<p className="p-4 text-sm" role="status">Đang tải mô phỏng…</p>}>
        <Widget
          key={managed ? revision : undefined}
          dark={dark}
          externalState={externalState}
          initialState={initialState}
          onStateChange={onStateChange}
          onRendered={managed ? onRendered : undefined}
          onFailed={managed ? onFailed : undefined}
        />
        {!managed && <RenderCommit revision={revision} onRendered={onRendered} />}
      </Suspense>
    </WidgetErrorBoundary>
  );
}
