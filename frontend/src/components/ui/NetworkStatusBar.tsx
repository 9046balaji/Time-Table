'use client';
import { authenticatedFetch } from '@/lib/auth';

import React, { useState, useEffect, useCallback } from 'react';
import { Wifi, WifiOff, RefreshCw, CheckCircle2 } from 'lucide-react';

export function NetworkStatusBar() {
  const [isOnline, setIsOnline] = useState<boolean>(true);
  const [wasOffline, setWasOffline] = useState<boolean>(false);
  const [isReconnecting, setIsReconnecting] = useState<boolean>(false);
  const [countdown, setCountdown] = useState<number>(5);

  const checkConnectivity = useCallback(async () => {
    if (typeof navigator !== 'undefined' && !navigator.onLine) {
      setIsOnline(false);
      return;
    }

    try {
      setIsReconnecting(true);
      // Fast ping to verify backend responsiveness
      const res = await authenticatedFetch('/api/v1/health', {
        method: 'GET',
        cache: 'no-store',
        signal: AbortSignal.timeout(3000),
      }).catch(() => null);

      if (res && (res.ok || res.status < 500)) {
        if (!isOnline) {
          setWasOffline(true);
          setTimeout(() => setWasOffline(false), 3500);
        }
        setIsOnline(true);
      } else {
        // If navigator is online but health check timed out/failed
        setIsOnline(false);
      }
    } catch {
      setIsOnline(false);
    } finally {
      setIsReconnecting(false);
      setCountdown(5);
    }
  }, [isOnline]);

  useEffect(() => {
    if (typeof window === 'undefined') return;

    const handleOnline = () => {
      checkConnectivity();
    };

    const handleOffline = () => {
      setIsOnline(false);
    };

    window.addEventListener('online', handleOnline);
    window.addEventListener('offline', handleOffline);

    // Initial check
    if (!navigator.onLine) {
      setIsOnline(false);
    }

    return () => {
      window.removeEventListener('online', handleOnline);
      window.removeEventListener('offline', handleOffline);
    };
  }, [checkConnectivity]);

  // Periodic retry countdown when offline
  useEffect(() => {
    if (isOnline) return;

    const timer = setInterval(() => {
      setCountdown((prev) => {
        if (prev <= 1) {
          checkConnectivity();
          return 5;
        }
        return prev - 1;
      });
    }, 1000);

    return () => clearInterval(timer);
  }, [isOnline, checkConnectivity]);

  // Connection Restored banner flash
  if (wasOffline && isOnline) {
    return (
      <div className="bg-emerald-600 text-white text-xs font-semibold px-4 py-1.5 flex items-center justify-center gap-2 shadow-xs transition-all animate-in slide-in-from-top duration-200 z-50">
        <CheckCircle2 className="w-3.5 h-3.5" />
        <span>Connection Restored — Live Timetable & Telemetry Sync Resumed</span>
      </div>
    );
  }

  // Offline / Reconnecting banner
  if (!isOnline) {
    return (
      <div className="bg-amber-600 dark:bg-amber-700 text-white text-xs font-semibold px-4 py-2 flex flex-wrap items-center justify-between gap-3 shadow-md transition-all animate-in slide-in-from-top duration-200 z-50">
        <div className="flex items-center gap-2">
          <WifiOff className="w-4 h-4 animate-pulse shrink-0" />
          <span>
            Connection Offline — Retrying in {countdown}s... (Cached timetable views remain active)
          </span>
        </div>

        <button
          onClick={checkConnectivity}
          disabled={isReconnecting}
          className="flex items-center gap-1.5 px-3 py-1 bg-white/20 hover:bg-white/30 text-white rounded-lg text-xs font-bold transition-colors cursor-pointer shrink-0"
        >
          <RefreshCw className={`w-3.5 h-3.5 ${isReconnecting ? 'animate-spin' : ''}`} />
          <span>{isReconnecting ? 'Reconnecting...' : 'Reconnect Now'}</span>
        </button>
      </div>
    );
  }

  return null;
}
