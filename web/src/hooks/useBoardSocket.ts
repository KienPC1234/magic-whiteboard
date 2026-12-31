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
      const socket = new WebSocket(url);
      ws = socket;
      wsRef.current = socket;

      socket.onopen = () => {
        if (stopped) return;
        retryDelay = INITIAL_RETRY_MS;
        pingTimer = window.setInterval(() => {
          if (socket.readyState === WebSocket.OPEN) {
            socket.send(JSON.stringify({ type: "ping" }));
          }
        }, PING_INTERVAL_MS);
      };

      socket.onclose = () => {
        clearTimers();
        if (wsRef.current === socket) {
          wsRef.current = null;
        }
        if (!stopped) {
          onStatusRef.current(false);
          retryTimer = window.setTimeout(connect, retryDelay);
          retryDelay = Math.min(retryDelay * 1.6, MAX_RETRY_MS);
        }
      };

      socket.onerror = () => {
        if (!stopped) onStatusRef.current(false);
      };

      socket.onmessage = (ev) => {
        if (stopped || wsRef.current !== socket) return;
        let parsed: BoardWSMessage;
        try {
          parsed = JSON.parse(ev.data) as BoardWSMessage;
        } catch {
          return;
        }
        if (!parsed || typeof parsed.type !== "string" || parsed.type === "pong") return;
        if (parsed.type === "connected") onStatusRef.current(true);
        if (parsed.type === "page_deletion_requested" && parsed.clientId !== clientIdRef.current) return;
        if ((parsed.type === "element_added" || parsed.type === "element_updated") && parsed.element?.id) {
          sendAck({
            eventId: parsed.eventId,
            elementId: parsed.element.id,
            revision: parsed.element.revision,
            sessionId: parsed.sessionId ?? parsed.element.sessionId,
            pageId: parsed.pageId ?? parsed.element.pageId,
            status: "received",
          });
        }
        onMessageRef.current(parsed);
      };
    };

    connect();
    return () => {
      stopped = true;
      clearTimers();
      ws?.close();
      wsRef.current = null;
    };
  }, [sendAck]);

  return { sendAck, clientId: clientIdRef.current };
}
