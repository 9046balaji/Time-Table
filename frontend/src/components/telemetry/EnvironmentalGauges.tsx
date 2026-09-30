'use client';

import React from 'react';
import { Wind, Thermometer, Volume2, Zap, Database, Activity } from 'lucide-react';

interface EnvironmentalGaugesProps {
  co2Ppm: number | null;
  tempC: number | null;
  noiseDb: number | null;
  hvacPowerKw: number | null;
  dbPoolActive: number | null;
  dbPoolSize: number | null;
  redisP99Ms: number | null;
}

export const EnvironmentalGauges: React.FC<EnvironmentalGaugesProps> = ({
  co2Ppm,
  tempC,
  noiseDb,
  hvacPowerKw,
  dbPoolActive,
  dbPoolSize,
  redisP99Ms
}) => {
  const poolPct =
    dbPoolActive != null && dbPoolSize != null && dbPoolSize > 0
      ? Math.round((dbPoolActive / Math.max(dbPoolSize, 1)) * 100)
      : null;

  return (
    <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
      {/* CO2 Air Quality */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm space-y-1">
        <div className="flex items-center justify-between text-slate-400">
          <span className="text-[10px] font-black uppercase tracking-wider">Campus CO2</span>
          <Wind className="w-3.5 h-3.5 text-blue-500" />
        </div>
        <div className="text-xl font-black text-slate-900 dark:text-white">
          {co2Ppm != null ? (
            <>
              {co2Ppm} <span className="text-xs font-semibold text-slate-400">ppm</span>
            </>
          ) : (
            <span className="text-slate-400 font-mono">—</span>
          )}
        </div>
        <div className="text-[10.5px] font-bold text-emerald-600 dark:text-emerald-400 pt-0.5 border-t border-slate-100 dark:border-slate-800">
          {co2Ppm != null ? '● Fresh Air (<800)' : 'Awaiting Sensor'}
        </div>
      </div>

      {/* Campus Temp */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm space-y-1">
        <div className="flex items-center justify-between text-slate-400">
          <span className="text-[10px] font-black uppercase tracking-wider">Avg Temperature</span>
          <Thermometer className="w-3.5 h-3.5 text-rose-500" />
        </div>
        <div className="text-xl font-black text-slate-900 dark:text-white">
          {tempC != null ? (
            <>
              {tempC} <span className="text-xs font-semibold text-slate-400">°C</span>
            </>
          ) : (
            <span className="text-slate-400 font-mono">—</span>
          )}
        </div>
        <div className="text-[10.5px] font-bold text-blue-600 dark:text-blue-400 pt-0.5 border-t border-slate-100 dark:border-slate-800">
          {tempC != null ? '● Optimal Comfort' : 'Awaiting Sensor'}
        </div>
      </div>

      {/* Noise Level */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm space-y-1">
        <div className="flex items-center justify-between text-slate-400">
          <span className="text-[10px] font-black uppercase tracking-wider">Acoustic Noise</span>
          <Volume2 className="w-3.5 h-3.5 text-purple-500" />
        </div>
        <div className="text-xl font-black text-slate-900 dark:text-white">
          {noiseDb != null ? (
            <>
              {noiseDb} <span className="text-xs font-semibold text-slate-400">dB</span>
            </>
          ) : (
            <span className="text-slate-400 font-mono">—</span>
          )}
        </div>
        <div className="text-[10.5px] font-bold text-slate-500 pt-0.5 border-t border-slate-100 dark:border-slate-800">
          {noiseDb != null ? 'Standard Lecture' : 'Awaiting Sensor'}
        </div>
      </div>

      {/* Active HVAC Power */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm space-y-1">
        <div className="flex items-center justify-between text-slate-400">
          <span className="text-[10px] font-black uppercase tracking-wider">HVAC Load</span>
          <Zap className="w-3.5 h-3.5 text-amber-500" />
        </div>
        <div className="text-xl font-black text-slate-900 dark:text-white">
          {hvacPowerKw != null ? (
            <>
              {hvacPowerKw} <span className="text-xs font-semibold text-slate-400">kW</span>
            </>
          ) : (
            <span className="text-slate-400 font-mono">—</span>
          )}
        </div>
        <div className="text-[10.5px] font-bold text-emerald-600 dark:text-emerald-400 pt-0.5 border-t border-slate-100 dark:border-slate-800">
          {hvacPowerKw != null ? 'Smart Auto-Setback' : 'Awaiting Sensor'}
        </div>
      </div>

      {/* Database Connection Pool */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm space-y-1">
        <div className="flex items-center justify-between text-slate-400">
          <span className="text-[10px] font-black uppercase tracking-wider">asyncpg Pool</span>
          <Database className="w-3.5 h-3.5 text-blue-600" />
        </div>
        <div className="text-xl font-black text-slate-900 dark:text-white">
          {dbPoolActive != null && dbPoolSize != null ? (
            <>
              {dbPoolActive} <span className="text-xs font-semibold text-slate-400">/ {dbPoolSize}</span>
            </>
          ) : (
            <span className="text-slate-400 font-mono">—</span>
          )}
        </div>
        <div className="text-[10.5px] font-bold text-slate-500 pt-0.5 border-t border-slate-100 dark:border-slate-800">
          {poolPct != null ? `${poolPct}% Load` : 'Connecting Pool...'}
        </div>
      </div>

      {/* Redis Latency */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm space-y-1">
        <div className="flex items-center justify-between text-slate-400">
          <span className="text-[10px] font-black uppercase tracking-wider">Redis P99</span>
          <Activity className="w-3.5 h-3.5 text-emerald-500" />
        </div>
        <div className="text-xl font-black text-slate-900 dark:text-white">
          {redisP99Ms != null ? (
            <>
              {redisP99Ms} <span className="text-xs font-semibold text-slate-400">ms</span>
            </>
          ) : (
            <span className="text-slate-400 font-mono">—</span>
          )}
        </div>
        <div className="text-[10.5px] font-bold text-emerald-600 dark:text-emerald-400 pt-0.5 border-t border-slate-100 dark:border-slate-800">
          {redisP99Ms != null ? 'Live Ping' : 'Connecting Redis...'}
        </div>
      </div>
    </div>
  );
};
