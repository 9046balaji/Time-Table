'use client';

import React, { useState, useEffect, useCallback } from 'react';
import {
  Bell,
  X,
  CheckCheck,
  AlertTriangle,
  ShieldCheck,
  ChevronRight,
  Info,
  Loader2,
} from 'lucide-react';
import Link from 'next/link';
import { getApiBaseUrl } from '@/lib/api';
import { authenticatedFetch } from '@/lib/auth';
import { useFocusTrap } from '@/hooks/useFocusTrap';
import {
  getReadNotificationIds,
  markNotificationAsRead,
  markAllNotificationsAsRead,
  NOTIFICATIONS_READ_EVENT,
} from '@/lib/notifications';

export interface NotificationItem {
  id: string;
  category: 'Alerts' | 'Solver' | 'IoT' | 'General';
  title: string;
  description: string;
  timestamp: string;
  type: 'critical' | 'warning' | 'info' | 'success';
  read: boolean;
  link?: string;
}

interface NotificationDrawerProps {
  isOpen: boolean;
  onClose: () => void;
  onUnreadCountChange?: (count: number) => void;
}

export function NotificationDrawer({
  isOpen,
  onClose,
  onUnreadCountChange,
}: NotificationDrawerProps) {
  const [notifications, setNotifications] = useState<NotificationItem[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [filter, setFilter] = useState<'All' | 'Alerts' | 'Solver' | 'IoT'>('All');

  const fetchEvents = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await authenticatedFetch(`${getApiBaseUrl()}/api/v1/notifications`);
      if (res.status === 403) {
        setNotifications([]);
        setError('Notifications are unavailable for your current role.');
        return;
      }
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const data: NotificationItem[] = await res.json();
      const readIds = getReadNotificationIds();
      const merged = data.map((item) => ({
        ...item,
        read: Boolean(item.read || readIds.has(item.id)),
      }));
      setNotifications(merged);
      const unread = merged.filter((n) => !n.read).length;
      onUnreadCountChange?.(unread);
    } catch {
      setError('Could not load notifications. Check backend connectivity.');
    } finally {
      setLoading(false);
    }
  }, [onUnreadCountChange]);

  // Fetch when drawer opens; refresh every 30s while open
  useEffect(() => {
    if (!isOpen) return;
    fetchEvents();
    const interval = setInterval(fetchEvents, 30_000);
    return () => clearInterval(interval);
  }, [isOpen, fetchEvents]);

  // Synchronize when read status changes in another component or tab
  useEffect(() => {
    const onReadSync = () => {
      const readIds = getReadNotificationIds();
      setNotifications((prev) =>
        prev.map((n) => (readIds.has(n.id) ? { ...n, read: true } : n))
      );
    };
    window.addEventListener(NOTIFICATIONS_READ_EVENT, onReadSync);
    return () => window.removeEventListener(NOTIFICATIONS_READ_EVENT, onReadSync);
  }, []);

  const unreadCount = notifications.filter((n) => !n.read).length;

  const markAllAsRead = () => {
    markAllNotificationsAsRead(notifications.map((n) => n.id));
    setNotifications((prev) => prev.map((n) => ({ ...n, read: true })));
    onUnreadCountChange?.(0);
  };

  const markAsRead = (id: string) => {
    setNotifications((prev) => {
      const updated = prev.map((n) => (n.id === id ? { ...n, read: true } : n));
      const unread = updated.filter((item) => !item.read).length;
      markNotificationAsRead(id, unread);
      onUnreadCountChange?.(unread);
      return updated;
    });
  };

  const filtered = notifications.filter((n) => {
    if (filter === 'All') return true;
    return n.category === filter;
  });

  const getIcon = (type: NotificationItem['type']) => {
    switch (type) {
      case 'critical':
        return <AlertTriangle className="w-4 h-4 text-red-600 dark:text-red-400" />;
      case 'warning':
        return <AlertTriangle className="w-4 h-4 text-amber-600 dark:text-amber-400" />;
      case 'success':
        return <ShieldCheck className="w-4 h-4 text-emerald-600 dark:text-emerald-400" />;
      case 'info':
      default:
        return <Info className="w-4 h-4 text-blue-600 dark:text-blue-400" />;
    }
  };

  const drawerRef = useFocusTrap<HTMLDivElement>(isOpen, onClose);

  if (!isOpen) return null;

  return (
    <div
      onClick={onClose}
      className="fixed inset-0 z-50 overflow-hidden bg-slate-950/40 backdrop-blur-xs transition-opacity print:hidden"
    >
      <div className="absolute inset-y-0 right-0 max-w-full flex pl-10">
        <div
          ref={drawerRef}
          role="dialog"
          aria-modal="true"
          aria-labelledby="notification-drawer-title"
          onClick={(e) => e.stopPropagation()}
          tabIndex={-1}
          className="w-screen max-w-md bg-white dark:bg-slate-900 border-l border-slate-200 dark:border-slate-800 shadow-2xl flex flex-col animate-in slide-in-from-right duration-200 focus:outline-none"
        >
          {/* Header */}
          <div className="p-4 sm:p-5 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <div className="p-2 rounded-xl bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400 border border-blue-200 dark:border-blue-800/80">
                <Bell className="w-4 h-4" />
              </div>
              <div>
                <h3
                  id="notification-drawer-title"
                  className="text-sm font-extrabold text-slate-900 dark:text-slate-100"
                >
                  System Activity &amp; Alerts
                </h3>
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  {loading ? 'Fetching live events…' : `${unreadCount} unread system notifications`}
                </p>
              </div>
            </div>

            <div className="flex items-center gap-1.5">
              <button
                onClick={fetchEvents}
                disabled={loading}
                className="p-1.5 text-slate-500 dark:text-slate-400 hover:text-blue-600 dark:hover:text-blue-400 hover:bg-blue-50 dark:hover:bg-blue-950/40 rounded-lg transition-colors cursor-pointer disabled:opacity-40"
                title="Refresh notifications"
              >
                <Loader2 className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} />
              </button>
              {unreadCount > 0 && (
                <button
                  onClick={markAllAsRead}
                  className="p-1.5 text-xs text-blue-600 dark:text-blue-400 hover:bg-blue-50 dark:hover:bg-blue-950/40 rounded-lg font-semibold flex items-center gap-1 cursor-pointer transition-colors"
                  title="Mark all as read"
                >
                  <CheckCheck className="w-3.5 h-3.5" />
                  <span className="hidden sm:inline text-[11px]">Read all</span>
                </button>
              )}
              <button
                onClick={onClose}
                aria-label="Close notifications"
                className="p-1.5 text-slate-500 hover:text-slate-700 dark:text-slate-400 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg transition-colors cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>

          {/* Category Filter Pills with counts */}
          <div className="px-4 py-2 border-b border-slate-100 dark:border-slate-800 flex items-center gap-1.5 text-[11px] bg-slate-50/60 dark:bg-slate-950/50">
            {(['All', 'Alerts', 'Solver', 'IoT'] as const).map((cat) => {
              const catUnread = notifications.filter(
                (n) => (cat === 'All' ? !n.read : n.category === cat && !n.read)
              ).length;
              return (
                <button
                  key={cat}
                  onClick={() => setFilter(cat)}
                  className={`px-2.5 py-1 rounded-lg font-bold transition-colors cursor-pointer flex items-center gap-1.5 ${
                    filter === cat
                      ? 'bg-blue-600 text-white shadow-xs'
                      : 'text-slate-600 dark:text-slate-400 hover:bg-slate-200/60 dark:hover:bg-slate-800'
                  }`}
                >
                  <span>{cat}</span>
                  {catUnread > 0 && (
                    <span
                      className={`text-[9px] px-1 py-0.2 rounded-full font-extrabold ${
                        filter === cat
                          ? 'bg-white/25 text-white'
                          : 'bg-blue-100 dark:bg-blue-950 text-blue-600 dark:text-blue-400'
                      }`}
                    >
                      {catUnread}
                    </span>
                  )}
                </button>
              );
            })}
          </div>

          {/* Notifications List */}
          <div className="flex-1 overflow-y-auto p-3 space-y-2">
            {loading && notifications.length === 0 ? (
              <div className="py-16 flex flex-col items-center gap-3 text-slate-600 dark:text-slate-400">
                <Loader2 className="w-6 h-6 animate-spin text-blue-500" />
                <span className="text-xs">Loading live events…</span>
              </div>
            ) : error ? (
              <div className="py-16 text-center text-xs text-red-500 dark:text-red-400">
                {error}
              </div>
            ) : filtered.length === 0 ? (
              <div className="py-16 text-center text-xs text-slate-600 dark:text-slate-400">
                {notifications.length === 0
                  ? 'No system events recorded yet. Run the solver or simulate events to see activity here.'
                  : 'No notifications in this category.'}
              </div>
            ) : (
              filtered.map((item) => (
                <div
                  key={item.id}
                  onClick={() => markAsRead(item.id)}
                  className={`p-3.5 rounded-2xl border transition-all cursor-pointer relative ${
                    item.read
                      ? 'bg-white dark:bg-slate-900 border-slate-200/70 dark:border-slate-800 text-slate-600 dark:text-slate-400'
                      : 'bg-blue-50/50 dark:bg-blue-950/30 border-blue-200 dark:border-blue-900 shadow-2xs'
                  }`}
                >
                  <div className="flex items-start gap-3">
                    <div className="mt-0.5 p-1.5 rounded-lg bg-slate-100 dark:bg-slate-800 shrink-0">
                      {getIcon(item.type)}
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center justify-between gap-2">
                        <h4
                          className={`text-xs font-bold truncate ${
                            item.read
                              ? 'text-slate-800 dark:text-slate-200'
                              : 'text-slate-900 dark:text-white font-extrabold'
                          }`}
                        >
                          {item.title}
                        </h4>
                        <span className="text-[10px] text-slate-500 dark:text-slate-400 shrink-0 font-medium">
                          {item.timestamp}
                        </span>
                      </div>
                      <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-1 leading-relaxed">
                        {item.description}
                      </p>

                      {item.link && (
                        <div className="mt-2.5">
                          <Link
                            href={item.link}
                            onClick={onClose}
                            className="inline-flex items-center gap-1 text-[11px] font-bold text-blue-600 dark:text-blue-400 hover:underline"
                          >
                            <span>Open details</span>
                            <ChevronRight className="w-3 h-3" />
                          </Link>
                        </div>
                      )}
                    </div>
                  </div>
                  {!item.read && (
                    <span className="absolute top-3.5 right-3.5 w-2 h-2 rounded-full bg-blue-600" />
                  )}
                </div>
              ))
            )}
          </div>

          {/* Footer */}
          <div className="p-3 bg-slate-50 dark:bg-slate-950 border-t border-slate-200 dark:border-slate-800 text-center">
            <span className="text-[11px] text-slate-500 dark:text-slate-400 font-medium">
              Live events synced from solver runs, IoT sensors &amp; operational alerts
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
