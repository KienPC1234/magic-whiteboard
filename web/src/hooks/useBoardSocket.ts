import { useCallback, useEffect, useRef } from "react";

export interface BoardWSMessage {
  type: string;
  [key: string]: any;
}

export interface ElementAckPayload {
  eventId?: string;
  elementId: string;
  revision?: number;
  sessionId?: string;
  pageId?: string;
  status: "received" | "mounted" | "rendering" | "rendered" | "visible" | "failed" | "cancelled";
  error?: string | null;
}

export interface BoardSocketHandle {
  sendAck: (payload: ElementAckPayload) => void;
  clientId: string;
}

const INITIAL_RETRY_MS = 1000;
const MAX_RETRY_MS = 10000;
const PING_INTERVAL_MS = 25000;

function generateClientId(): string {
  if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") {
    return crypto.randomUUID();
  }
  return `client_${Date.now()}_${Math.random().toString(36).slice(2, 10)}`;
}

export function useBoardSocket(
  onMessage: (msg: BoardWSMessage) => void,
  onStatus: (connected: boolean) => void
): BoardSocketHandle {
  const onMessageRef = useRef(onMessage);
  const onStatusRef = useRef(onStatus);
  const wsRef = useRef<WebSocket | null>(null);
  const clientIdRef = useRef<string>("");
  if (!clientIdRef.current) {
    clientIdRef.current = generateClientId();
  }
  onMessageRef.current = onMessage;
  onStatusRef.current = onStatus;

  const sendAck = useCallback((payload: ElementAckPayload) => {
    const ws = wsRef.current;
    if (!payload.elementId || ws?.readyState !== WebSocket.OPEN) return;
    ws.send(
      JSON.stringify({
        type: "element_ack",
        eventId: payload.eventId,
        elementId: payload.elementId,
        revision: payload.revision,
        sessionId: payload.sessionId,
        pageId: payload.pageId,
        clientId: clientIdRef.current,
        status: payload.status,
        error: payload.error ?? null,
      })
    );
  }, []);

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
      wsRef.current = ws;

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
        if (wsRef.current === ws) {
          wsRef.current = null;
        }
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
          if (parsed.type === "page_deletion_requested" && parsed.clientId !== clientIdRef.current) return;
          if (
            (parsed.type === "element_added" || parsed.type === "element_updated") &&
            parsed.element?.id &&
            ws?.readyState === WebSocket.OPEN
          ) {
            ws.send(
              JSON.stringify({
                type: "element_ack",
                eventId: parsed.eventId,
                elementId: parsed.element.id,
                revision: parsed.element.revision,
                sessionId: parsed.sessionId ?? parsed.element.sessionId,
                pageId: parsed.pageId ?? parsed.element.pageId,
                clientId: clientIdRef.current,
                status: "received",
              })
            );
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
      wsRef.current = null;
    };
  }, []);

  return { sendAck, clientId: clientIdRef.current };
}
