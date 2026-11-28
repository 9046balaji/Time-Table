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

      const currentWs = get().wsClient;
      if (currentWs && currentWs.readyState === WebSocket.OPEN) return;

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

        ws.onopen = () => {
          set({ connectionStatus: 'connected', wsClient: ws });
          if (fallbackInterval) {
            clearInterval(fallbackInterval);
            fallbackInterval = null;
          }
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
          // If WS fails, switch to fallback polling
          set({ connectionStatus: 'disconnected' });
          if (!fallbackInterval) {
            fallbackInterval = setInterval(() => {
              get().fetchFallbackSnapshot();
            }, 2000);
          }
        };

        ws.onclose = () => {
          set({ connectionStatus: 'disconnected', wsClient: null });
          if (pingInterval) clearInterval(pingInterval);

          // Start polling while disconnected
          if (!fallbackInterval) {
            fallbackInterval = setInterval(() => {
              get().fetchFallbackSnapshot();
            }, 2000);
          }

          // Try reconnecting after 3 seconds
          if (!reconnectTimeout) {
            reconnectTimeout = setTimeout(() => {
              reconnectTimeout = null;
              get().connect();
            }, 3000);
          }
        };
      } catch {
        set({ connectionStatus: 'disconnected' });
        if (!fallbackInterval) {
          fallbackInterval = setInterval(() => {
            get().fetchFallbackSnapshot();
          }, 2000);
        }
      }
    },

    disconnect: () => {
      const { wsClient } = get();
      if (wsClient) {
        wsClient.close();
      }
      if (reconnectTimeout) {
        clearTimeout(reconnectTimeout);
        reconnectTimeout = null;
      }
      if (fallbackInterval) {
        clearInterval(fallbackInterval);
        fallbackInterval = null;
      }
      if (pingInterval) {
        clearInterval(pingInterval);
        pingInterval = null;
      }
      set({ wsClient: null, connectionStatus: 'disconnected' });
    }
  };
});
