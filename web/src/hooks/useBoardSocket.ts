import { useEffect, useRef } from "react";

export interface BoardWSMessage {
  type: string;
  [key: string]: any;
}

const INITIAL_RETRY_MS = 1000;
const MAX_RETRY_MS = 10000;
const PING_INTERVAL_MS = 25000;

export function useBoardSocket(
  onMessage: (msg: BoardWSMessage) => void,
  onStatus: (connected: boolean) => void
): void {
  const onMessageRef = useRef(onMessage);
  const onStatusRef = useRef(onStatus);
  onMessageRef.current = onMessage;
  onStatusRef.current = onStatus;

  useEffect(() => {
    let ws: WebSocket | null = null;
    let stopped = false;
    let retryTimer: number | undefined;
    let pingTimer: number | undefined;
    let retryDelay = INITIAL_RETRY_MS;

    const clearTimers = () => {
      if (retryTimer) {
        window.clearTimeout(retryTimer);
        retryTimer = undefined;
      }
      if (pingTimer) {
        window.clearInterval(pingTimer);
        pingTimer = undefined;
      }
    };

    const connect = () => {
      if (stopped) return;
      const proto = window.location.protocol === "https:" ? "wss:" : "ws:";
      const url = `${proto}//${window.location.host}/ws`;
      ws = new WebSocket(url);

      ws.onopen = () => {
        retryDelay = INITIAL_RETRY_MS;
        onStatusRef.current(true);
        pingTimer = window.setInterval(() => {
          if (ws?.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({ type: "ping" }));
          }
        }, PING_INTERVAL_MS);
      };

      ws.onclose = () => {
        clearTimers();
        onStatusRef.current(false);
        if (!stopped) {
          retryTimer = window.setTimeout(connect, retryDelay);
          retryDelay = Math.min(retryDelay * 1.6, MAX_RETRY_MS);
        }
      };

      ws.onerror = () => {
        onStatusRef.current(false);
      };

      ws.onmessage = (ev) => {
        try {
          const parsed = JSON.parse(ev.data) as BoardWSMessage;
          if (parsed.type === "pong") return;
          if (
            (parsed.type === "element_added" || parsed.type === "element_updated") &&
            parsed.element?.id &&
            ws?.readyState === WebSocket.OPEN
          ) {
            ws.send(JSON.stringify({ type: "element_ack", elementId: parsed.element.id, status: "rendered" }));
          }
          onMessageRef.current(parsed);
        } catch {
          // ignore malformed frames
        }
      };
    };

    connect();
    return () => {
      stopped = true;
      clearTimers();
      ws?.close();
    };
  }, []);
}
