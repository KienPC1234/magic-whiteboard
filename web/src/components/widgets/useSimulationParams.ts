import { useCallback, useEffect, useRef, useState } from "react";

export type SimulationParams = Record<string, unknown>;

export function finiteParam(value: unknown, current: number, min: number, max: number) {
  return typeof value === "number" && Number.isFinite(value) ? Math.min(max, Math.max(min, value)) : current;
}

export function useSimulationParams<T extends SimulationParams>(
  defaults: T,
  apply: (current: T, values: SimulationParams) => T,
  initial: SimulationParams | undefined,
  command: SimulationParams | undefined,
  onStateChange: ((state: T) => void) | undefined,
) {
  const [state, setState] = useState(() => {
    const prefersStill = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const starting = prefersStill ? apply(defaults, { running: false }) : defaults;
    const params = apply(starting, initial || {});
    return command && command._issuedAt !== initial?._issuedAt
      ? { params: apply(params, command), revision: command._issuedAt }
      : { params, revision: initial?._issuedAt };
  });
  const report = useRef(onStateChange);
  report.current = onStateChange;

  useEffect(() => {
    if (!command) return;
    setState((current) => current.revision === command._issuedAt ? current : {
      params: apply(current.params, command),
      revision: command._issuedAt,
    });
  }, [apply, command]);

  useEffect(() => {
    report.current?.({ ...state.params, _issuedAt: state.revision });
  }, [state]);

  const updateParams = useCallback((update: (current: T) => T) => {
    setState(({ params, revision }) => ({ params: update(params), revision }));
  }, []);

  return [state.params, updateParams] as const;
}
