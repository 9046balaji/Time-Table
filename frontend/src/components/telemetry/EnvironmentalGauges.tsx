'use client';

import React from 'react';
import { Database, Activity } from 'lucide-react';

interface EnvironmentalGaugesProps {
  co2Ppm?: number | null;
  tempC?: number | null;
  noiseDb?: number | null;
  hvacPowerKw?: number | null;
  dbPoolActive: number | null;
  dbPoolSize: number | null;
  redisP99Ms: number | null;
}

export const EnvironmentalGauges: React.FC<EnvironmentalGaugesProps> = ({
  dbPoolActive,
  dbPoolSize,
  redisP99Ms
}) => {
  const poolPct =
    dbPoolActive != null && dbPoolSize != null && dbPoolSize > 0
      ? Math.round((dbPoolActive / Math.max(dbPoolSize, 1)) * 100)
      : null;

  return (
    <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-2 gap-3">
      {/* Database Connection Pool */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm space-y-1">
        <div className="flex items-center justify-between text-slate-600 dark:text-slate-400">
          <span className="text-[10px] font-black uppercase tracking-wider">asyncpg Database Pool</span>
          <Database className="w-3.5 h-3.5 text-blue-600" />
        </div>
        <div className="text-xl font-black text-slate-900 dark:text-white">
          {dbPoolActive != null && dbPoolSize != null ? (
            <>
              {dbPoolActive} <span className="text-xs font-semibold text-slate-600 dark:text-slate-400">/ {dbPoolSize} connections</span>
            </>
          ) : (
            <span className="text-slate-600 dark:text-slate-400 font-mono">—</span>
          )}
        </div>
        <div className="text-[10.5px] font-bold text-slate-600 pt-0.5 border-t border-slate-100 dark:border-slate-800">
          {poolPct != null ? `${poolPct}% Pool Allocation` : 'Connecting Pool...'}
        </div>
      </div>

      {/* Redis Latency */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm space-y-1">
        <div className="flex items-center justify-between text-slate-600 dark:text-slate-400">
          <span className="text-[10px] font-black uppercase tracking-wider">Redis Cache P99 Latency</span>
          <Activity className="w-3.5 h-3.5 text-emerald-500" />
        </div>
        <div className="text-xl font-black text-slate-900 dark:text-white">
          {redisP99Ms != null ? (
            <>
              {redisP99Ms} <span className="text-xs font-semibold text-slate-600 dark:text-slate-400">ms</span>
            </>
          ) : (
            <span className="text-slate-600 dark:text-slate-400 font-mono">—</span>
          )}
        </div>
        <div className="text-[10.5px] font-bold text-emerald-700 dark:text-emerald-400 pt-0.5 border-t border-slate-100 dark:border-slate-800">
          {redisP99Ms != null ? 'Operational & Responsive' : 'Connecting Redis...'}
        </div>
      </div>
    </div>
  );
};
