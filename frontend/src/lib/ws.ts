"use client";

import { tokenStore } from "./api";
import { env } from "./env";

export type WsConnectionState = "connecting" | "connected" | "reconnecting" | "closed";

export function buildWsUrl(path: string, token: string): string {
  const base = env.apiUrl.replace(/^http(?=:\/\/)/i, "ws");
  const normalizedPath = path.startsWith("/") ? path : `/${path}`;
  return `${base}/api/v1${normalizedPath}?token=${encodeURIComponent(token)}`;
}

export interface ReconnectingWsOptions {
  path: string;
  onEvent: (event: Record<string, unknown>) => void;
  onStateChange?: (state: WsConnectionState) => void;
  onReconnect?: () => void;
}

/**
 * Connects to a FastAPI WebSocket endpoint with JWT authentication,
 * periodic ping heartbeats, and exponential-backoff reconnection.
 */
export function connectReconnectingWebSocket({
  path,
  onEvent,
  onStateChange,
  onReconnect,
}: ReconnectingWsOptions): () => void {
  let disposed = false;
  let socket: WebSocket | null = null;
  let reconnectTimer: ReturnType<typeof setTimeout> | null = null;
  let pingTimer: ReturnType<typeof setInterval> | null = null;
  let attempt = 0;
  let hasConnectedOnce = false;

  const clearTimers = () => {
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    if (pingTimer) {
      clearInterval(pingTimer);
      pingTimer = null;
    }
  };

  const connect = () => {
    if (disposed) return;
    const token = tokenStore.get();
    if (!token) {
      onStateChange?.("closed");
      return;
    }

    onStateChange?.(hasConnectedOnce ? "reconnecting" : "connecting");
    const ws = new WebSocket(buildWsUrl(path, token));
    socket = ws;

    ws.onopen = () => {
      if (disposed) {
        ws.close();
        return;
      }
      const reconnected = hasConnectedOnce;
      hasConnectedOnce = true;
      attempt = 0;
      onStateChange?.("connected");
      if (reconnected) onReconnect?.();

      pingTimer = setInterval(() => {
        if (ws.readyState === WebSocket.OPEN) {
          ws.send(JSON.stringify({ type: "ping" }));
        }
      }, 25_000);
    };

    ws.onmessage = (msg) => {
      if (disposed) return;
      try {
        const parsed = JSON.parse(msg.data) as Record<string, unknown>;
        if (parsed && typeof parsed === "object") {
          onEvent(parsed);
        }
      } catch {}
    };

    ws.onclose = (ev) => {
      clearTimers();
      if (socket === ws) socket = null;
      if (disposed) {
        onStateChange?.("closed");
        return;
      }
      // 1008 = Policy Violation (unauthenticated or not a room member); don't spin.
      if (ev.code === 1008) {
        onStateChange?.("closed");
        return;
      }
      onStateChange?.("reconnecting");
      const delay = Math.min(30_000, 1000 * 2 ** Math.min(attempt, 5));
      attempt += 1;
      reconnectTimer = setTimeout(connect, delay);
    };

    ws.onerror = () => {
      // Browser fires onclose immediately after onerror; let onclose drive backoff.
    };
  };

  connect();

  return () => {
    disposed = true;
    clearTimers();
    if (socket) {
      socket.onclose = null;
      socket.close();
      socket = null;
    }
    onStateChange?.("closed");
  };
}
