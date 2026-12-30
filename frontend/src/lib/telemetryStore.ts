'use client';
import { authenticatedFetch, getAuthToken } from '@/lib/auth';

import { create } from 'zustand';
import { TelemetrySnapshot } from './types';
import { getApiBaseUrl, getWsBaseUrl } from './api';

export interface RollingMetricPoint {
  time: string;
  cpu: number;
  memory: number;
  dbPool: number;
  redisLatency: number;
  activeRooms: number;
}

interface TelemetryState {
  snapshot: TelemetrySnapshot | null;
  connectionStatus: 'connecting' | 'connected' | 'disconnected';
  latencyRttMs: number;
  rollingHistory: RollingMetricPoint[];
  wsClient: WebSocket | null;
  connect: () => void;
  disconnect: () => void;
  fetchFallbackSnapshot: () => Promise<void>;
}

const MAX_HISTORY_POINTS = 30;

export const useTelemetryStore = create<TelemetryState>((set, get) => {
  let reconnectTimeout: any = null;
  let fallbackInterval: any = null;
  let pingInterval: any = null;
  let lastPingTime = 0;
  let manualDisconnect = false;
  let activeWs: WebSocket | null = null;

  const stopPolling = () => {
    if (fallbackInterval) {
      clearInterval(fallbackInterval);
      fallbackInterval = null;
    }
  };

  const stopTimers = () => {
    if (reconnectTimeout) {
      clearTimeout(reconnectTimeout);
      reconnectTimeout = null;
    }
    stopPolling();
    if (pingInterval) {
      clearInterval(pingInterval);
      pingInterval = null;
    }
  };

  return {
    snapshot: null,
    connectionStatus: 'disconnected',
    latencyRttMs: 12,
    rollingHistory: [],
    wsClient: null,

    fetchFallbackSnapshot: async () => {
      try {
        const apiBase = getApiBaseUrl();
        const res = await authenticatedFetch(`${apiBase}/api/v1/telemetry/live-full`);
        if (res.status === 401 || res.status === 403) {
          if (fallbackInterval) {
            clearInterval(fallbackInterval);
            fallbackInterval = null;
          }
          set({ connectionStatus: 'disconnected' });
          return;
        }
        if (res.ok) {
          const data: TelemetrySnapshot = await res.json();
          const nowStr = new Date().toLocaleTimeString([], { hour12: false, minute: '2-digit', second: '2-digit' });
          const newPoint: RollingMetricPoint = {
            time: nowStr,
            cpu: data.system?.cpu_percent ?? 0,
            memory: data.system?.memory_rss_mb ?? 0,
            dbPool: data.database?.pool_active ?? 0,
            redisLatency: (data.redis?.p99_latency_ms ?? 0.4) * 10,
            activeRooms: data.database?.table_counts?.rooms ?? 0
          };

          set((state) => ({
            snapshot: data,
            rollingHistory: [...state.rollingHistory.slice(-MAX_HISTORY_POINTS + 1), newPoint]
          }));
        }
      } catch {
        // Silently handle fallback failure
      }
    },

    connect: () => {
      if (typeof window === 'undefined') return;
      manualDisconnect = false;

      const currentWs = get().wsClient;
      if (currentWs && (currentWs.readyState === WebSocket.OPEN || currentWs.readyState === WebSocket.CONNECTING)) return;

      set({ connectionStatus: 'connecting' });

      // Immediate initial fetch to prevent blank state
      get().fetchFallbackSnapshot();

      const wsBase = getWsBaseUrl();
      const wsUrl = `${wsBase}/api/v1/telemetry/ws`;
      const token = getAuthToken();
      if (!token) {
        set({ connectionStatus: 'disconnected' });
        if (!fallbackInterval) {
          fallbackInterval = setInterval(() => {
            get().fetchFallbackSnapshot();
          }, 2000);
        }
        return;
      }

      try {
        const ws = new WebSocket(wsUrl, ['vfstr-auth', token]);
        activeWs = ws;

        ws.onopen = () => {
          if (manualDisconnect || ws !== activeWs) {
            ws.close();
            return;
          }
          set({ connectionStatus: 'connected', wsClient: ws });
          stopPolling();
          if (pingInterval) {
            clearInterval(pingInterval);
            pingInterval = null;
          }

          // Heartbeat ping every 10s to measure RTT
          pingInterval = setInterval(() => {
            if (ws.readyState === WebSocket.OPEN) {
              lastPingTime = performance.now();
              ws.send('ping');
            }
          }, 10000);
        };

        ws.onmessage = (event) => {
          if (manualDisconnect || ws !== activeWs) return;
          if (event.data === 'pong') {
            const rtt = Math.round(performance.now() - lastPingTime);
            set({ latencyRttMs: Math.max(rtt, 4) });
            return;
          }

          try {
            const data: TelemetrySnapshot = JSON.parse(event.data);
            const nowStr = new Date().toLocaleTimeString([], { hour12: false, minute: '2-digit', second: '2-digit' });
            const newPoint: RollingMetricPoint = {
              time: nowStr,
              cpu: data.system?.cpu_percent ?? 0,
              memory: data.system?.memory_rss_mb ?? 0,
              dbPool: data.database?.pool_active ?? 0,
              redisLatency: (data.redis?.p99_latency_ms ?? 0.4) * 10,
              activeRooms: data.database?.table_counts?.rooms ?? 0
            };

            set((state) => ({
              snapshot: data,
              connectionStatus: 'connected',
              rollingHistory: [...state.rollingHistory.slice(-MAX_HISTORY_POINTS + 1), newPoint]
            }));
          } catch {
            // Ignore non-json frames
          }
        };

        ws.onerror = () => {
          if (manualDisconnect || ws !== activeWs) return;
          // If WS fails, switch to fallback polling
          set({ connectionStatus: 'disconnected' });
          if (!fallbackInterval) {
            fallbackInterval = setInterval(() => {
              if (!manualDisconnect) get().fetchFallbackSnapshot();
            }, 5000);
          }
        };

        ws.onclose = () => {
          if (ws !== activeWs) return;
          activeWs = null;
          set({ connectionStatus: 'disconnected', wsClient: null });
          if (pingInterval) {
            clearInterval(pingInterval);
            pingInterval = null;
          }
          // Never restart background polling or reconnect after an intentional disconnect (route change / unmount).
          if (manualDisconnect) return;

          // Start polling while disconnected
          if (!fallbackInterval) {
            fallbackInterval = setInterval(() => {
              if (!manualDisconnect) get().fetchFallbackSnapshot();
            }, 5000);
          }

          // Try reconnecting after 5 seconds
          if (!reconnectTimeout) {
            reconnectTimeout = setTimeout(() => {
              reconnectTimeout = null;
              if (!manualDisconnect) get().connect();
            }, 5000);
          }
        };
      } catch {
        if (manualDisconnect) return;
        set({ connectionStatus: 'disconnected' });
        if (!fallbackInterval) {
          fallbackInterval = setInterval(() => {
            if (!manualDisconnect) get().fetchFallbackSnapshot();
          }, 5000);
        }
      }
    },

    disconnect: () => {
      manualDisconnect = true;
      stopTimers();
      const ws = activeWs || get().wsClient;
      activeWs = null;
      if (ws) {
        ws.onopen = null;
        ws.onmessage = null;
        ws.onerror = null;
        ws.onclose = null;
        ws.close();
      }
      set({ wsClient: null, connectionStatus: 'disconnected' });
    }
  };
});
