'use client';

import React, { useEffect, useState } from 'react';
import Link from 'next/link';
import {
  AlertTriangle,
  RefreshCw,
  Copy,
  Check,
  ChevronDown,
  ChevronUp,
  Home,
  RotateCcw,
  ShieldAlert,
} from 'lucide-react';

export default function ErrorBoundary({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  const [copied, setCopied] = useState(false);
  const [showDetails, setShowDetails] = useState(false);
  const [digestId, setDigestId] = useState('');

  useEffect(() => {
    // Generate diagnostic tracking ID
    const randomHex = Math.random().toString(36).substring(2, 9).toUpperCase();
    const id = error.digest || `ERR-${randomHex}`;
    setDigestId(id);

    // Self-healing: Detect Next.js ChunkLoadError after deployment updates
    if (
      error.name === 'ChunkLoadError' ||
      error.message?.toLowerCase().includes('loading chunk') ||
      error.message?.toLowerCase().includes('failed to fetch dynamically imported module')
    ) {
      const hasReloaded = sessionStorage.getItem('vfstr_chunk_reloaded');
      if (!hasReloaded) {
        sessionStorage.setItem('vfstr_chunk_reloaded', 'true');
        console.warn('ChunkLoadError detected. Performing automated cache-busting reload...');
        window.location.reload();
        return;
      }
    }

    console.error('Unhandled Application Exception caught by ErrorBoundary:', error);
  }, [error]);

  const copyDiagnosticPayload = () => {
    const payload = {
      digestId,
      timestamp: new Date().toISOString(),
      name: error.name || 'Error',
      message: error.message || 'Unknown error',
      digest: error.digest,
      stack: error.stack,
      url: typeof window !== 'undefined' ? window.location.href : '',
      userAgent: typeof navigator !== 'undefined' ? navigator.userAgent : '',
      viewport: typeof window !== 'undefined' ? `${window.innerWidth}x${window.innerHeight}` : '',
    };

    navigator.clipboard.writeText(JSON.stringify(payload, null, 2)).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 2500);
    });
  };

  const handleHardRefresh = () => {
    if (typeof sessionStorage !== 'undefined') {
      sessionStorage.removeItem('vfstr_chunk_reloaded');
    }
    window.location.reload();
  };

  return (
    <div className="min-h-[75vh] flex flex-col items-center justify-center p-4 sm:p-6 text-center">
      <div className="w-16 h-16 rounded-2xl bg-red-50 dark:bg-red-950/60 border border-red-200 dark:border-red-800/80 flex items-center justify-center mb-5 text-red-600 dark:text-red-400 shadow-sm animate-in zoom-in-95 duration-200">
        <AlertTriangle className="w-8 h-8" />
      </div>

      <div className="inline-flex items-center gap-2 px-3 py-1 bg-red-100/80 dark:bg-red-900/30 text-red-700 dark:text-red-300 text-xs font-mono font-bold rounded-full mb-3 border border-red-200 dark:border-red-800/60">
        <ShieldAlert className="w-3.5 h-3.5" />
        <span>Incident Code: {digestId || 'ERR-LOG'}</span>
      </div>

      <h1 className="text-2xl sm:text-3xl font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
        Something Went Wrong
      </h1>
      <p className="text-sm text-slate-500 dark:text-slate-400 mt-2 max-w-md">
        An unexpected exception occurred while rendering this timetable component. The scheduler state has been isolated to prevent data corruption.
      </p>

      {/* Primary Action Buttons */}
      <div className="flex flex-wrap items-center justify-center gap-3 mt-6">
        <button
          onClick={() => reset()}
          className="flex items-center gap-2 px-4 py-2 bg-blue-600 hover:bg-blue-700 text-white font-semibold text-xs rounded-xl shadow-xs transition-colors cursor-pointer"
        >
          <RefreshCw className="w-3.5 h-3.5" />
          <span>Try Again</span>
        </button>

        <button
          onClick={handleHardRefresh}
          className="flex items-center gap-2 px-4 py-2 bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 font-semibold text-xs rounded-xl border border-slate-200 dark:border-slate-700 transition-colors cursor-pointer"
        >
          <RotateCcw className="w-3.5 h-3.5" />
          <span>Hard Refresh</span>
        </button>

        <Link
          href="/"
          className="flex items-center gap-2 px-4 py-2 bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 font-semibold text-xs rounded-xl border border-slate-200 dark:border-slate-700 transition-colors"
        >
          <Home className="w-3.5 h-3.5" />
          <span>Dashboard</span>
        </Link>
      </div>

      {/* Expandable Diagnostic Details */}
      <div className="mt-8 w-full max-w-xl text-left">
        <button
          onClick={() => setShowDetails((prev) => !prev)}
          className="w-full flex items-center justify-between p-3 bg-slate-50 dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl text-xs font-semibold text-slate-600 dark:text-slate-400 hover:text-slate-900 dark:hover:text-slate-200 transition-colors"
        >
          <span className="flex items-center gap-2">
            <span>Diagnostic Details</span>
            {error.message && (
              <span className="font-mono text-[10px] text-red-600 dark:text-red-400 truncate max-w-[260px]">
                ({error.message})
              </span>
            )}
          </span>
          {showDetails ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
        </button>

        {showDetails && (
          <div className="mt-2 p-4 bg-slate-900 text-slate-200 rounded-xl border border-slate-800 text-xs font-mono overflow-x-auto space-y-3 shadow-inner">
            <div className="flex items-center justify-between pb-2 border-b border-slate-800">
              <span className="text-[11px] text-slate-500 dark:text-slate-400">Diagnostic Payload</span>
              <button
                onClick={copyDiagnosticPayload}
                className="flex items-center gap-1.5 px-2.5 py-1 bg-slate-800 hover:bg-slate-700 text-slate-200 rounded text-[11px] transition-colors cursor-pointer"
              >
                {copied ? <Check className="w-3.5 h-3.5 text-emerald-400" /> : <Copy className="w-3.5 h-3.5" />}
                <span>{copied ? 'Copied to Clipboard' : 'Copy Payload'}</span>
              </button>
            </div>

            <div>
              <span className="text-red-400 font-bold">Error:</span> {error.name}: {error.message}
            </div>
            {error.stack && (
              <pre className="text-[10px] text-slate-600 dark:text-slate-400 whitespace-pre-wrap max-h-48 overflow-y-auto leading-relaxed">
                {error.stack}
              </pre>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
