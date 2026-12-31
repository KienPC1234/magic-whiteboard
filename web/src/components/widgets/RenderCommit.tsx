import { useEffect, useRef } from "react";

interface RenderCommitProps {
  revision?: number;
  onRendered?: () => void;
}

/** Mounted inside the initialized renderer, never inside its loading placeholder. */
export function RenderCommit({ revision, onRendered }: RenderCommitProps) {
  const callback = useRef(onRendered);
  callback.current = onRendered;
  useEffect(() => {
    if (!callback.current) return;
    const frame = window.requestAnimationFrame(() => callback.current?.());
    return () => window.cancelAnimationFrame(frame);
  }, [revision]);
  return null;
}
