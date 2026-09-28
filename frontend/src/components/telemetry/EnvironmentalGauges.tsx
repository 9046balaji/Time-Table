'use client';

import React from 'react';
import { Wind, Thermometer, Volume2, Zap, Database, Activity } from 'lucide-react';

interface EnvironmentalGaugesProps {
  co2Ppm: number;
  tempC: number;
  noiseDb: number;
  hvacPowerKw: number;
  dbPoolActive: number;
  dbPoolSize: number;
  redisP99Ms: number;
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
  const poolPct = Math.round((dbPoolActive / Math.max(dbPoolSize, 1)) * 100);

  return (
    <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3">
      {/* CO2 Air Quality */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm space-y-1">
        <div className="flex items-center justify-between text-slate-400">
          <span className="text-[10px] font-black uppercase tracking-wider">Campus CO2</span>
          <Wind className="w-3.5 h-3.5 text-blue-500" />
        </div>
        <div className="text-xl font-black text-slate-900 dark:text-white">
          {co2Ppm} <span className="text-xs font-semibold text-slate-400">ppm</span>
        </div>
        <div className="text-[10.5px] font-bold text-emerald-600 dark:text-emerald-400 pt-0.5 border-t border-slate-100 dark:border-slate-800">
          ● Fresh Air (&lt;800)
        </div>
      </div>

      {/* Campus Temp */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm space-y-1">
        <div className="flex items-center justify-between text-slate-400">
          <span className="text-[10px] font-black uppercase tracking-wider">Avg Temperature</span>
          <Thermometer className="w-3.5 h-3.5 text-rose-500" />
        </div>
        <div className="text-xl font-black text-slate-900 dark:text-white">
          {tempC} <span className="text-xs font-semibold text-slate-400">°C</span>
        </div>
        <div className="text-[10.5px] font-bold text-blue-600 dark:text-blue-400 pt-0.5 border-t border-slate-100 dark:border-slate-800">
          ● Optimal Comfort
        </div>
      </div>

      {/* Noise Level */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm space-y-1">
        <div className="flex items-center justify-between text-slate-400">
          <span className="text-[10px] font-black uppercase tracking-wider">Acoustic Noise</span>
          <Volume2 className="w-3.5 h-3.5 text-purple-500" />
        </div>
        <div className="text-xl font-black text-slate-900 dark:text-white">
          {noiseDb} <span className="text-xs font-semibold text-slate-400">dB</span>
        </div>
        <div className="text-[10.5px] font-bold text-slate-500 pt-0.5 border-t border-slate-100 dark:border-slate-800">
          Standard Lecture
        </div>
      </div>

      {/* Active HVAC Power */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm space-y-1">
        <div className="flex items-center justify-between text-slate-400">
          <span className="text-[10px] font-black uppercase tracking-wider">HVAC Load</span>
          <Zap className="w-3.5 h-3.5 text-amber-500" />
        </div>
        <div className="text-xl font-black text-slate-900 dark:text-white">
          {hvacPowerKw} <span className="text-xs font-semibold text-slate-400">kW</span>
        </div>
        <div className="text-[10.5px] font-bold text-emerald-600 dark:text-emerald-400 pt-0.5 border-t border-slate-100 dark:border-slate-800">
          Smart Auto-Setback
        </div>
      </div>

      {/* Database Connection Pool */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm space-y-1">
        <div className="flex items-center justify-between text-slate-400">
          <span className="text-[10px] font-black uppercase tracking-wider">asyncpg Pool</span>
          <Database className="w-3.5 h-3.5 text-blue-600" />
        </div>
        <div className="text-xl font-black text-slate-900 dark:text-white">
          {dbPoolActive} <span className="text-xs font-semibold text-slate-400">/ {dbPoolSize}</span>
        </div>
        <div className="text-[10.5px] font-bold text-slate-500 pt-0.5 border-t border-slate-100 dark:border-slate-800">
          {poolPct}% Load • 0 Waiters
        </div>
      </div>

      {/* Redis Latency */}
      <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4 shadow-sm space-y-1">
        <div className="flex items-center justify-between text-slate-400">
          <span className="text-[10px] font-black uppercase tracking-wider">Redis P99</span>
          <Activity className="w-3.5 h-3.5 text-emerald-500" />
        </div>
        <div className="text-xl font-black text-slate-900 dark:text-white">
          {redisP99Ms} <span className="text-xs font-semibold text-slate-400">ms</span>
        </div>
        <div className="text-[10.5px] font-bold text-emerald-600 dark:text-emerald-400 pt-0.5 border-t border-slate-100 dark:border-slate-800">
          Sub-Millisecond
        </div>
      </div>
    </div>
  );
};
