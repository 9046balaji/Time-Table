/**
 * NotificationBell.tsx
 *
 * Real-time notification bell for timetable change alerts.
 * Connects to the backend WebSocket endpoint: /api/v1/ws/notifications
 *
 * Architecture Reference: Targeted_Notification_Agent §6 — Frontend Bell Component
 *
 * Features:
 *  - WebSocket connection with auto-reconnect (exponential backoff, max 30s)
 *  - Unread badge counter with max 99+ display
 *  - Priority-colored notification cards (CRITICAL=red, HIGH=amber, MEDIUM=blue)
 *  - Per-notification acknowledge action (marks as read)
 *  - Full notification panel slide-out with scrollable history
 *  - Sounds suppressed after 22:00 IST to respect faculty rest periods
 */

"use client";

import { useCallback, useEffect, useRef, useState } from "react";

// -----------------------------------------------------------------
// Types
// -----------------------------------------------------------------

export type NotificationPriority = 1 | 2 | 3 | 4;

export interface TimetableNotification {
  id: string;
  type: "timetable_notification" | "system_alert" | "approval_request";
  stakeholder_id?: string;
  message: string;
  priority: NotificationPriority;
  change_type?: "CANCELLED" | "MOVED" | "ADDED" | "MODIFIED";
  section?: string;
  day?: string;
  period?: number;
  received_at: number;
  acknowledged: boolean;
}

interface NotificationBellProps {
  wsUrl?: string;
  maxNotifications?: number;
  className?: string;
}

// -----------------------------------------------------------------
// Constants
// -----------------------------------------------------------------

const DEFAULT_WS_URL =
  typeof window !== "undefined"
    ? `${window.location.protocol === "https:" ? "wss" : "ws"}://${window.location.host}/api/v1/ws/notifications`
    : "ws://localhost:8000/api/v1/ws/notifications";

const PRIORITY_COLORS: Record<NotificationPriority, string> = {
  1: "bg-red-500/15 border-red-500/30 text-red-300",
  2: "bg-amber-500/15 border-amber-500/30 text-amber-300",
  3: "bg-blue-500/15 border-blue-500/30 text-blue-300",
  4: "bg-slate-700/50 border-slate-600/30 text-slate-400",
};

const PRIORITY_DOT: Record<NotificationPriority, string> = {
  1: "bg-red-500",
  2: "bg-amber-400",
  3: "bg-blue-400",
  4: "bg-slate-500",
};

const CHANGE_TYPE_ICON: Record<string, string> = {
  CANCELLED: "✗",
  MOVED: "→",
  ADDED: "✓",
  MODIFIED: "✎",
};

const MAX_RECONNECT_DELAY_MS = 30_000;
const BASE_RECONNECT_DELAY_MS = 1_000;

// -----------------------------------------------------------------
// Component
// -----------------------------------------------------------------

export function NotificationBell({
  wsUrl = DEFAULT_WS_URL,
  maxNotifications = 50,
  className = "",
}: NotificationBellProps) {
  const [notifications, setNotifications] = useState<TimetableNotification[]>([]);
  const [isOpen, setIsOpen] = useState(false);
  const [isConnected, setIsConnected] = useState(false);
  const [isConnecting, setIsConnecting] = useState(false);

  const wsRef = useRef<WebSocket | null>(null);
  const reconnectAttemptRef = useRef(0);
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const panelRef = useRef<HTMLDivElement>(null);

  const unreadCount = notifications.filter((n) => !n.acknowledged).length;
  const badgeLabel = unreadCount > 99 ? "99+" : unreadCount > 0 ? String(unreadCount) : null;

  // -----------------------------------------------------------------
  // WebSocket connection logic with exponential backoff reconnect
  // -----------------------------------------------------------------

  const connect = useCallback(() => {
    if (wsRef.current?.readyState === WebSocket.OPEN) return;
    setIsConnecting(true);

    try {
      const ws = new WebSocket(wsUrl);
      wsRef.current = ws;

      ws.onopen = () => {
        setIsConnected(true);
        setIsConnecting(false);
        reconnectAttemptRef.current = 0;
      };

      ws.onmessage = (event) => {
        try {
          const data = JSON.parse(event.data);
          if (data.type === "timetable_notification" || data.type === "system_alert" || data.type === "approval_request") {
            const notification: TimetableNotification = {
              id: `${Date.now()}-${Math.random().toString(36).slice(2)}`,
              type: data.type,
              stakeholder_id: data.stakeholder_id,
              message: data.message || "Schedule change detected.",
              priority: data.priority ?? 2,
              change_type: data.change_type,
              section: data.section,
              day: data.day,
              period: data.period,
              received_at: Date.now(),
              acknowledged: false,
            };

            setNotifications((prev) => [notification, ...prev].slice(0, maxNotifications));

            // Audible alert suppressed between 22:00 and 07:00 IST
            const hour = new Date().getHours();
            if (notification.priority <= 2 && hour >= 7 && hour < 22) {
              try {
                const ctx = new AudioContext();
                const osc = ctx.createOscillator();
                const gain = ctx.createGain();
                osc.connect(gain);
                gain.connect(ctx.destination);
                osc.frequency.value = notification.priority === 1 ? 880 : 660;
                gain.gain.setValueAtTime(0.1, ctx.currentTime);
                gain.gain.exponentialRampToValueAtTime(0.001, ctx.currentTime + 0.3);
                osc.start();
                osc.stop(ctx.currentTime + 0.3);
              } catch {
                // AudioContext blocked — no sound in silent environments
              }
            }
          }
        } catch {
          // Ignore malformed messages
        }
      };

      ws.onclose = () => {
        setIsConnected(false);
        setIsConnecting(false);
        wsRef.current = null;
        // Exponential backoff reconnect
        const delay = Math.min(
          BASE_RECONNECT_DELAY_MS * 2 ** reconnectAttemptRef.current,
          MAX_RECONNECT_DELAY_MS
        );
        reconnectAttemptRef.current += 1;
        reconnectTimerRef.current = setTimeout(connect, delay);
      };

      ws.onerror = () => {
        ws.close();
      };
    } catch {
      setIsConnected(false);
      setIsConnecting(false);
    }
  }, [wsUrl, maxNotifications]);

  useEffect(() => {
    connect();
    return () => {
      reconnectTimerRef.current && clearTimeout(reconnectTimerRef.current);
      wsRef.current?.close();
    };
  }, [connect]);

  // Close panel when clicking outside
  useEffect(() => {
    const handler = (e: MouseEvent) => {
      if (panelRef.current && !panelRef.current.contains(e.target as Node)) {
        setIsOpen(false);
      }
    };
    if (isOpen) document.addEventListener("mousedown", handler);
    return () => document.removeEventListener("mousedown", handler);
  }, [isOpen]);

  // -----------------------------------------------------------------
  // Actions
  // -----------------------------------------------------------------

  const acknowledgeOne = (id: string) => {
    setNotifications((prev) =>
      prev.map((n) => (n.id === id ? { ...n, acknowledged: true } : n))
    );
  };

  const acknowledgeAll = () => {
    setNotifications((prev) => prev.map((n) => ({ ...n, acknowledged: true })));
  };

  const clearAll = () => {
    setNotifications([]);
    setIsOpen(false);
  };

  // -----------------------------------------------------------------
  // Render
  // -----------------------------------------------------------------

  return (
    <div className={`relative inline-flex ${className}`} ref={panelRef}>
      {/* Bell button */}
      <button
        id="notification-bell-btn"
        aria-label={`Notifications${unreadCount > 0 ? ` (${unreadCount} unread)` : ""}`}
        aria-expanded={isOpen}
        onClick={() => setIsOpen((v) => !v)}
        className="relative flex h-9 w-9 items-center justify-center rounded-lg border border-slate-700/60 bg-slate-800/80 text-slate-300 transition-all hover:border-indigo-500/50 hover:bg-slate-700 hover:text-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
      >
        {/* Bell SVG */}
        <svg
          xmlns="http://www.w3.org/2000/svg"
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth={1.75}
          className="h-5 w-5"
          aria-hidden="true"
        >
          <path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9" />
          <path d="M13.73 21a2 2 0 0 1-3.46 0" />
        </svg>

        {/* Connection indicator dot */}
        <span
          className={`absolute -bottom-0.5 -right-0.5 h-2 w-2 rounded-full border border-slate-800 transition-colors ${
            isConnected
              ? "bg-emerald-400"
              : isConnecting
              ? "animate-pulse bg-amber-400"
              : "bg-slate-600"
          }`}
          title={isConnected ? "Connected" : isConnecting ? "Connecting…" : "Disconnected"}
          aria-hidden="true"
        />

        {/* Unread badge */}
        {badgeLabel && (
          <span
            className="absolute -right-1.5 -top-1.5 flex min-w-[18px] items-center justify-center rounded-full bg-red-500 px-1 py-px text-[10px] font-bold leading-none text-white shadow-lg"
            aria-hidden="true"
          >
            {badgeLabel}
          </span>
        )}
      </button>

      {/* Notification panel */}
      {isOpen && (
        <div
          id="notification-panel"
          role="region"
          aria-label="Notifications"
          className="absolute right-0 top-11 z-50 flex w-80 flex-col rounded-xl border border-slate-700/60 bg-slate-900/95 shadow-2xl backdrop-blur-sm"
          style={{ maxHeight: "min(480px, 80vh)" }}
        >
          {/* Header */}
          <div className="flex items-center justify-between border-b border-slate-700/50 px-4 py-3">
            <div className="flex items-center gap-2">
              <span className="text-sm font-semibold text-slate-200">Timetable Alerts</span>
              {unreadCount > 0 && (
                <span className="rounded-full bg-indigo-500/20 px-2 py-0.5 text-xs font-medium text-indigo-300">
                  {unreadCount} new
                </span>
              )}
            </div>
            <div className="flex gap-2">
              {unreadCount > 0 && (
                <button
                  onClick={acknowledgeAll}
                  className="text-xs text-slate-400 hover:text-slate-200 transition-colors"
                  title="Mark all as read"
                >
                  Mark all read
                </button>
              )}
              {notifications.length > 0 && (
                <button
                  onClick={clearAll}
                  className="text-xs text-slate-500 hover:text-red-400 transition-colors"
                  title="Clear all"
                >
                  Clear
                </button>
              )}
            </div>
          </div>

          {/* Notification list */}
          <div className="overflow-y-auto" style={{ maxHeight: "calc(480px - 3.5rem)" }}>
            {notifications.length === 0 ? (
              <div className="flex flex-col items-center gap-2 py-10 text-slate-500">
                <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.5} className="h-8 w-8 opacity-40">
                  <path d="M18 8A6 6 0 0 0 6 8c0 7-3 9-3 9h18s-3-2-3-9" />
                  <path d="M13.73 21a2 2 0 0 1-3.46 0" />
                </svg>
                <p className="text-xs">No timetable alerts</p>
                <p className="text-xs opacity-60">
                  {isConnected ? "Monitoring live…" : "Connecting to server…"}
                </p>
              </div>
            ) : (
              <ul className="divide-y divide-slate-800/60">
                {notifications.map((n) => (
                  <li
                    key={n.id}
                    className={`px-4 py-3 transition-opacity ${n.acknowledged ? "opacity-50" : ""}`}
                  >
                    <div className={`rounded-lg border p-3 text-xs ${PRIORITY_COLORS[n.priority]}`}>
                      <div className="flex items-start justify-between gap-2">
                        <div className="flex items-center gap-1.5 font-medium">
                          <span
                            className={`h-1.5 w-1.5 flex-shrink-0 rounded-full ${PRIORITY_DOT[n.priority]}`}
                            aria-hidden="true"
                          />
                          {n.change_type && (
                            <span className="font-mono">{CHANGE_TYPE_ICON[n.change_type]}</span>
                          )}
                          {n.section && <span>{n.section}</span>}
                          {n.day && n.period && (
                            <span className="opacity-70">
                              {n.day} P{n.period}
                            </span>
                          )}
                        </div>
                        {!n.acknowledged && (
                          <button
                            onClick={() => acknowledgeOne(n.id)}
                            className="flex-shrink-0 rounded px-1.5 py-0.5 text-[10px] font-medium opacity-60 hover:opacity-100 transition-opacity"
                            aria-label="Acknowledge notification"
                          >
                            ACK
                          </button>
                        )}
                      </div>
                      <p className="mt-1 leading-snug opacity-90">{n.message}</p>
                      <p className="mt-1.5 opacity-40">
                        {new Date(n.received_at).toLocaleTimeString("en-IN", {
                          hour: "2-digit",
                          minute: "2-digit",
                        })}
                      </p>
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

export default NotificationBell;
