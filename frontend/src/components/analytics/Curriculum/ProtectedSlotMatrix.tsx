'use client';

import React from 'react';
import { Lock, CheckCircle2, AlertCircle } from 'lucide-react';

interface ProtectedLockItem {
  code: string;
  name: string;
  window: string;
  status: string;
  satisfied?: boolean | null;
}

interface ProtectedSlotMatrixProps {
  data: ProtectedLockItem[];
  className?: string;
}

export function ProtectedSlotMatrix({ data = [], className = '' }: ProtectedSlotMatrixProps) {
  return (
    <div className={`bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-2xl p-5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] dark:shadow-none ${className}`}>
      <div className="mb-4">
        <div className="flex items-center gap-2">
          <h3 className="text-sm font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
            Institutional Protected Slot Locks Matrix
          </h3>
          <span className="px-2 py-0.5 rounded-full bg-blue-50 dark:bg-blue-950/60 text-blue-700 dark:text-blue-300 text-[10px] font-bold border border-blue-200 dark:border-blue-800/80 flex items-center gap-1">
            <Lock className="w-3 h-3" />
            <span>{data.length} lock records</span>
          </span>
        </div>
        <p className="text-[11px] text-slate-600 dark:text-slate-400 mt-0.5">
          Displays the lock status values returned for this selection; it does not guarantee complete policy coverage.
        </p>
      </div>

      {data.length === 0 ? (
        <p role="status" className="py-8 text-center text-xs text-slate-600 dark:text-slate-400">Protected-window status not measured.</p>
      ) : <div className="space-y-2.5">
        {data.map((item, idx) => (
          <div
            key={idx}
            className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 p-3 rounded-2xl bg-slate-50 dark:bg-slate-900 border border-slate-200/80 dark:border-slate-700/80 text-xs"
          >
            <div className="flex items-center gap-3">
              <span className="px-2 py-1 font-mono font-bold text-[10px] bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-700 rounded-lg text-blue-600 dark:text-blue-400">
                {item.code}
              </span>
              <div>
                <div className="font-extrabold text-slate-900 dark:text-slate-100">{item.name}</div>
                <div className="text-[11px] text-slate-600 dark:text-slate-400 mt-0.5">
                  Window: {item.window}
                </div>
              </div>
            </div>

            <div className="flex items-center gap-2 self-start sm:self-center">
              <span className={`text-[11px] font-semibold px-2.5 py-1 rounded-lg border flex items-center gap-1.5 ${item.satisfied === true ? 'text-emerald-700 dark:text-emerald-300 bg-emerald-50 dark:bg-emerald-950/50 border-emerald-200 dark:border-emerald-800' : item.satisfied === false ? 'text-amber-700 dark:text-amber-300 bg-amber-50 dark:bg-amber-950/50 border-amber-200 dark:border-amber-800' : 'text-slate-600 dark:text-slate-300 bg-slate-100 dark:bg-slate-800 border-slate-200 dark:border-slate-700'}`}>
                {item.satisfied === true ? <CheckCircle2 className="w-3.5 h-3.5" aria-hidden="true" /> : item.satisfied === false ? <AlertCircle className="w-3.5 h-3.5" aria-hidden="true" /> : null}
                <span>{item.satisfied == null ? 'Not evaluated' : item.status || (item.satisfied ? 'Satisfied' : 'Needs review')}</span>
              </span>
            </div>
          </div>
        ))}
      </div>}
    </div>
  );
}
