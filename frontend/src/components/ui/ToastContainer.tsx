'use client';

import React, { useEffect } from 'react';
import { useToast, ToastType } from '@/hooks/useToast';
import { CheckCircle2, AlertTriangle, XCircle, Info, X } from 'lucide-react';

const styleMap: Record<ToastType, { container: string; icon: React.ReactNode; textDesc: string }> = {
  success: {
    container: 'bg-emerald-950/95 border-emerald-700 text-emerald-100 border-l-4 border-l-emerald-500',
    icon: <CheckCircle2 className="w-5 h-5 text-emerald-400 flex-shrink-0" aria-hidden="true" />,
    textDesc: 'text-emerald-200/90',
  },
  error: {
    container: 'bg-rose-950/95 border-rose-700 text-rose-100 border-l-4 border-l-rose-500',
    icon: <XCircle className="w-5 h-5 text-rose-400 flex-shrink-0" aria-hidden="true" />,
    textDesc: 'text-rose-200/90',
  },
  warning: {
    container: 'bg-amber-950/95 border-amber-700 text-amber-100 border-l-4 border-l-amber-500',
    icon: <AlertTriangle className="w-5 h-5 text-amber-400 flex-shrink-0" aria-hidden="true" />,
    textDesc: 'text-amber-200/90',
  },
  info: {
    container: 'bg-slate-900/95 border-slate-700 text-slate-100 border-l-4 border-l-blue-500',
    icon: <Info className="w-5 h-5 text-blue-400 flex-shrink-0" aria-hidden="true" />,
    textDesc: 'text-slate-300',
  },
};

export function ToastContainer() {
  const { toasts, subscribe, dismiss } = useToast();

  useEffect(() => {
    const unsubscribe = subscribe();
    return () => unsubscribe();
  }, [subscribe]);

  if (toasts.length === 0) return null;

  // Render up to max 4 visible toasts
  const visibleToasts = toasts.slice(-4);

  return (
    <div
      role="region"
      aria-label="Notifications"
      className="fixed bottom-5 right-5 z-50 flex flex-col gap-3 max-w-sm w-full px-4 sm:px-0 pointer-events-none"
    >
      {visibleToasts.map((toast) => {
        const style = styleMap[toast.type];
        const isAlert = toast.type === 'error';
        return (
          <div
            key={toast.id}
            role={isAlert ? 'alert' : 'status'}
            aria-live={isAlert ? 'assertive' : 'polite'}
            className={`pointer-events-auto flex items-start gap-3 p-4 rounded-xl shadow-xl border transition-all duration-300 transform translate-y-0 backdrop-blur-md ${style.container}`}
          >
            {style.icon}
            <div className="flex-1 min-w-0">
              <h4 className="text-sm font-bold leading-snug">{toast.title}</h4>
              {toast.description && (
                <p className={`text-xs mt-1 leading-normal font-medium ${style.textDesc}`}>
                  {toast.description}
                </p>
              )}
            </div>
            <button
              onClick={() => dismiss(toast.id)}
              className="text-white/60 hover:text-white transition-colors p-1 rounded-lg shrink-0 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-white/40"
              aria-label="Dismiss notification"
            >
              <X className="w-4 h-4" />
            </button>
          </div>
        );
      })}
    </div>
  );
}
