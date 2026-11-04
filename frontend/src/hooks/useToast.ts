'use client';

import { useState, useCallback } from 'react';

export type ToastType = 'success' | 'error' | 'warning' | 'info';

export interface ToastMessage {
  id: string;
  type: ToastType;
  title: string;
  description?: string;
  duration?: number;
}

let toastListeners: Array<(toasts: ToastMessage[]) => void> = [];
let toastsState: ToastMessage[] = [];
const timerMap = new Map<string, ReturnType<typeof setTimeout>>();

function notifyListeners() {
  toastListeners.forEach((listener) => listener([...toastsState]));
}

export const toast = {
  show: (type: ToastType, title: string, description?: string, customDuration?: number) => {
    const id = Math.random().toString(36).substring(2, 9);
    const duration =
      customDuration ??
      (type === 'error' || type === 'warning' ? 6000 : 4000);

    const newToast: ToastMessage = { id, type, title, description, duration };
    // Max 4 visible toasts cap - evict older toasts and clean up their pending timers
    const updatedToasts = [...toastsState, newToast];
    const MAX_VISIBLE = 4;
    if (updatedToasts.length > MAX_VISIBLE) {
      const evicted = updatedToasts.slice(0, updatedToasts.length - MAX_VISIBLE);
      for (const t of evicted) {
        if (timerMap.has(t.id)) {
          clearTimeout(timerMap.get(t.id)!);
          timerMap.delete(t.id);
        }
      }
      toastsState = updatedToasts.slice(-MAX_VISIBLE);
    } else {
      toastsState = updatedToasts;
    }
    notifyListeners();

    if (duration > 0) {
      const timerId = setTimeout(() => {
        toast.dismiss(id);
      }, duration);
      timerMap.set(id, timerId);
    }

    return id;
  },
  success: (title: string, description?: string, duration?: number) =>
    toast.show('success', title, description, duration),
  error: (title: string, description?: string, duration?: number) =>
    toast.show('error', title, description, duration),
  warning: (title: string, description?: string, duration?: number) =>
    toast.show('warning', title, description, duration),
  info: (title: string, description?: string, duration?: number) =>
    toast.show('info', title, description, duration),
  dismiss: (id: string) => {
    if (timerMap.has(id)) {
      clearTimeout(timerMap.get(id)!);
      timerMap.delete(id);
    }
    const wasPresent = toastsState.some((t) => t.id === id);
    if (wasPresent) {
      toastsState = toastsState.filter((t) => t.id !== id);
      notifyListeners();
    }
  },
  clearAll: () => {
    for (const timerId of timerMap.values()) {
      clearTimeout(timerId);
    }
    timerMap.clear();
    toastsState = [];
    notifyListeners();
  },
  clear: () => {
    toast.clearAll();
  },
  getPendingTimersCount: () => timerMap.size,
};

export function useToast() {
  const [toasts, setToasts] = useState<ToastMessage[]>(toastsState);

  const subscribe = useCallback(() => {
    const listener = (newToasts: ToastMessage[]) => setToasts(newToasts);
    toastListeners.push(listener);
    return () => {
      toastListeners = toastListeners.filter((l) => l !== listener);
    };
  }, []);

  return { toasts, subscribe, dismiss: toast.dismiss, clear: toast.clear, clearAll: toast.clearAll };
}
