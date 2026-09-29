'use client';

import React, { useState } from 'react';
import {
  Bell,
  X,
  CheckCheck,
  AlertTriangle,
  Sparkles,
  Activity,
  ShieldCheck,
  Calendar,
  Layers,
  ChevronRight,
  Info,
} from 'lucide-react';
import Link from 'next/link';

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

const INITIAL_NOTIFICATIONS: NotificationItem[] = [
  {
    id: 'notif-1',
    category: 'Alerts',
    title: 'Baseline Room Clashes Detected',
    description: 'V5 Excel ground truth contains exactly 51 physical room clashes across 10 sheets.',
    timestamp: 'Just now',
    type: 'critical',
    read: false,
    link: '/schedule',
  },
  {
    id: 'notif-2',
    category: 'Solver',
    title: 'CP-SAT Engine Initialized',
    description: '15 Hard Constraints & 12 Soft Constraints compiled with Lazy Clause Generation.',
    timestamp: '2m ago',
    type: 'info',
    read: false,
    link: '/ai-scheduler',
  },
  {
    id: 'notif-3',
    category: 'IoT',
    title: '1D Kalman Filter Active',
    description: 'Edge cameras streaming live room occupancy data (Q=0.1, R=5.0).',
    timestamp: '5m ago',
    type: 'success',
    read: false,
    link: '/telemetry',
  },
  {
    id: 'notif-4',
    category: 'Alerts',
    title: 'Minors & Honors Window Protected',
    description: 'Wednesday and Thursday Periods 7-8 globally reserved for inter-departmental minors.',
    timestamp: '15m ago',
    type: 'warning',
    read: true,
    link: '/schedule',
  },
  {
    id: 'notif-5',
    category: 'Solver',
    title: 'Faculty Workload Equity Audit',
    description: 'All 80 ACSE instructors verified within AICTE weekly hour quotas.',
    timestamp: '1h ago',
    type: 'success',
    read: true,
    link: '/configure?tab=faculty',
  },
];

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
  const [notifications, setNotifications] = useState<NotificationItem[]>(INITIAL_NOTIFICATIONS);
  const [filter, setFilter] = useState<'All' | 'Alerts' | 'Solver' | 'IoT'>('All');

  const unreadCount = notifications.filter((n) => !n.read).length;

  const markAllAsRead = () => {
    setNotifications((prev) => prev.map((n) => ({ ...n, read: true })));
    onUnreadCountChange?.(0);
  };

  const markAsRead = (id: string) => {
    setNotifications((prev) => {
      const updated = prev.map((n) => (n.id === id ? { ...n, read: true } : n));
      onUnreadCountChange?.(updated.filter((item) => !item.read).length);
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

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 overflow-hidden bg-slate-950/40 backdrop-blur-xs transition-opacity print:hidden">
      <div className="absolute inset-y-0 right-0 max-w-full flex pl-10">
        <div className="w-screen max-w-md bg-white dark:bg-slate-900 border-l border-slate-200 dark:border-slate-800 shadow-2xl flex flex-col animate-in slide-in-from-right duration-200">
          {/* Header */}
          <div className="p-4 sm:p-5 border-b border-slate-200 dark:border-slate-800 flex items-center justify-between">
            <div className="flex items-center gap-2.5">
              <div className="p-2 rounded-xl bg-blue-50 dark:bg-blue-950/60 text-blue-600 dark:text-blue-400 border border-blue-200 dark:border-blue-800/80">
                <Bell className="w-4 h-4" />
              </div>
              <div>
                <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100">
                  System Activity & Alerts
                </h3>
                <p className="text-[11px] text-slate-500 dark:text-slate-400">
                  {unreadCount} unread system notifications
                </p>
              </div>
            </div>

            <div className="flex items-center gap-1.5">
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
                className="p-1.5 text-slate-400 hover:text-slate-600 dark:hover:text-slate-200 hover:bg-slate-100 dark:hover:bg-slate-800 rounded-lg transition-colors cursor-pointer"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
          </div>

          {/* Category Filter Pills */}
          <div className="px-4 py-2 border-b border-slate-100 dark:border-slate-800 flex items-center gap-1.5 text-[11px] bg-slate-50/60 dark:bg-slate-950/50">
            {(['All', 'Alerts', 'Solver', 'IoT'] as const).map((cat) => (
              <button
                key={cat}
                onClick={() => setFilter(cat)}
                className={`px-2.5 py-1 rounded-lg font-bold transition-colors cursor-pointer ${
                  filter === cat
                    ? 'bg-blue-600 text-white shadow-xs'
                    : 'text-slate-600 dark:text-slate-400 hover:bg-slate-200/60 dark:hover:bg-slate-800'
                }`}
              >
                {cat}
              </button>
            ))}
          </div>

          {/* Notifications List */}
          <div className="flex-1 overflow-y-auto p-3 space-y-2">
            {filtered.length === 0 ? (
              <div className="py-16 text-center text-xs text-slate-400 dark:text-slate-500">
                No notifications in this category.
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
                        <span className="text-[10px] text-slate-400 shrink-0 font-medium">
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
            <span className="text-[11px] text-slate-400 font-medium">
              Live notifications synced with VFSTR ACSE event broker
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}
