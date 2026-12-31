import { useCallback, useEffect, useRef } from "react";

interface BoardSimulationFrameProps {
  elementId: string;
  simKey?: string;
  src: string;
  title: string;
  dark: boolean;
  revision: number;
  params?: Record<string, unknown>;
  resumeState?: Record<string, unknown>;
  command?: Record<string, unknown>;
  onRendered: () => void;
  onFailed: (error: string) => void;
}

export function BoardSimulationFrame({
  elementId, simKey, src, title, dark, revision, params, resumeState, command, onRendered, onFailed,
}: BoardSimulationFrameProps) {
  const frame = useRef<HTMLIFrameElement>(null);
  const frameLoaded = useRef(false);
  const requestedRevision = useRef<number>();
  const resume = useRef(resumeState);
  const latest = useRef({ params, command, onRendered, onFailed, revision });
  latest.current = { params, command, onRendered, onFailed, revision };
  const requestRender = useCallback(() => {
    const target = frame.current?.contentWindow;
    if (!target || !frameLoaded.current || requestedRevision.current === revision) return;
    requestedRevision.current = revision;
    const { _target, _issuedAt, ...commandParams } = latest.current.command || {};
    const restored = resume.current;
    resume.current = undefined;
    target.postMessage({
      type: "wb_sim_action",
      target: _target || simKey,
      params: { ...latest.current.params, ...restored, ...(restored?.mode ? { mode: "idle" } : {}), ...commandParams },
      renderRevision: revision,
    }, window.location.origin);
  }, [revision, simKey]);

  useEffect(() => {
    let paintFrame: number | undefined;
    const handleMessage = (event: MessageEvent) => {
      if (event.origin !== window.location.origin || event.source !== frame.current?.contentWindow) return;
      const message = event.data;
      if (message?.type === "wb_sim_ready") {
        frameLoaded.current = true;
        requestRender();
      } else if (message?.renderRevision === revision && message?.type === "wb_sim_state") {
        if (paintFrame !== undefined) window.cancelAnimationFrame(paintFrame);
        paintFrame = window.requestAnimationFrame(() => {
          if (latest.current.revision === revision) latest.current.onRendered();
        });
      } else if (message?.renderRevision === revision && message?.type === "wb_sim_error") {
        latest.current.onFailed("Mô phỏng không áp dụng được trạng thái.");
      }
    };
    window.addEventListener("message", handleMessage);
    requestRender();
    return () => {
      window.removeEventListener("message", handleMessage);
      if (paintFrame !== undefined) window.cancelAnimationFrame(paintFrame);
    };
  }, [requestRender, revision]);

  return (
    <iframe
      ref={frame}
      src={src}
      title={title}
      data-sim-id={elementId}
      data-sim-key={simKey || ""}
      onLoad={() => {
        frameLoaded.current = true;
        frame.current?.contentWindow?.postMessage(
          { type: "wb_sim_theme", theme: dark ? "dark" : "light" }, window.location.origin
        );
        requestRender();
      }}
      onError={() => onFailed(`Không tải được mô phỏng ${title}`)}
      className={`w-full h-full border-0 ${dark ? "bg-slate-950" : "bg-white"}`}
      sandbox="allow-scripts allow-same-origin"
    />
  );
}
