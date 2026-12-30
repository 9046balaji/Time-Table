'use client';

import React from 'react';
import { ContainerTelemetry } from '@/lib/types';
import { Box, Server, Database, Zap, Cpu, CheckCircle2, Shield, MessageSquare, Radio } from 'lucide-react';

interface ContainerFleetGridProps {
  containers: ContainerTelemetry[];
}

export const ContainerFleetGrid: React.FC<ContainerFleetGridProps> = ({ containers }) => {
  const allHealthy =
    containers.length > 0 &&
    containers.every((c) => {
      const s = (c.status || '').toLowerCase();
      return s === 'healthy' || s === 'running';
    });

  return (
    <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-sm space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <div className="p-2 bg-purple-50 dark:bg-purple-950/60 rounded-xl text-purple-600 dark:text-purple-400">
            <Box className="w-4 h-4" />
          </div>
          <div>
            <h3 className="text-sm font-extrabold text-slate-900 dark:text-white">
              Docker Container Fleet Status & Live Resource Meters
            </h3>
            <p className="text-[11px] text-slate-600">
              {containers.length > 0
                ? `${containers.length} service${containers.length === 1 ? '' : 's'} monitored in infrastructure network`
                : 'Awaiting container telemetry probe'}
            </p>
          </div>
        </div>
        {containers.length === 0 ? (
          <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-bold bg-slate-100 dark:bg-slate-800 text-slate-600">
            No Containers Detected
          </span>
        ) : allHealthy ? (
          <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-bold bg-emerald-50 dark:bg-emerald-950/60 text-emerald-700 dark:text-emerald-300 border border-emerald-200 dark:border-emerald-800">
            <CheckCircle2 className="w-3.5 h-3.5" /> All Services Healthy
          </span>
        ) : (
          <span className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full text-xs font-bold bg-amber-50 dark:bg-amber-950/60 text-amber-700 dark:text-amber-300 border border-amber-200 dark:border-amber-800">
            Service Degraded
          </span>
        )}
      </div>

      {containers.length === 0 ? (
        <div className="py-6 text-center text-xs text-slate-600 dark:text-slate-400 bg-slate-50 dark:bg-slate-800/30 rounded-xl border border-dashed border-slate-200 dark:border-slate-800">
          No active Docker container telemetry reported by the daemon.
        </div>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-5 gap-3">
        {containers.map((c) => {
          const icon = c.name.includes('postgres') || c.name.includes('pgbouncer') ? (
            <Database className="w-4 h-4 text-blue-600" />
          ) : c.name.includes('redis') ? (
            <Zap className="w-4 h-4 text-amber-600" />
          ) : c.name.includes('worker') || c.name.includes('laya') ? (
            <Cpu className="w-4 h-4 text-purple-600" />
          ) : c.name.includes('whatsapp') ? (
            <MessageSquare className="w-4 h-4 text-emerald-600" />
          ) : c.name.includes('iot') ? (
            <Radio className="w-4 h-4 text-cyan-600" />
          ) : c.name.includes('nginx') ? (
            <Shield className="w-4 h-4 text-indigo-600" />
          ) : (
            <Server className="w-4 h-4 text-emerald-600" />
          );

          return (
            <div
              key={c.name}
              className="p-3.5 rounded-xl border border-slate-200 dark:border-slate-800 bg-slate-50/70 dark:bg-slate-800/40 space-y-2.5 hover:border-slate-300 dark:hover:border-slate-700 transition-all"
            >
              <div className="flex items-center justify-between">
                <div className="p-1.5 bg-white dark:bg-slate-900 rounded-lg shadow-2xs">
                  {icon}
                </div>
                <span className={`inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] font-bold ${
                  ['healthy', 'running'].includes((c.status || '').toLowerCase())
                    ? 'bg-emerald-100 dark:bg-emerald-950/80 text-emerald-700 dark:text-emerald-300'
                    : (c.status || '').toLowerCase() === 'unknown'
                      ? 'bg-slate-200 dark:bg-slate-800 text-slate-600 dark:text-slate-300'
                      : 'bg-amber-100 dark:bg-amber-950/80 text-amber-700 dark:text-amber-300'
                }`}>
                  ● {c.status}
                </span>
              </div>

              <div>
                <div className="font-mono font-black text-xs text-slate-900 dark:text-white truncate">
                  {c.name}
                </div>
                <div className="text-[10px] text-slate-600 font-medium truncate">
                  {c.role}
                </div>
              </div>

              <div className="space-y-1.5 pt-1 border-t border-slate-200 dark:border-slate-700/60">
                <div className="flex justify-between text-[10px]">
                  <span className="text-slate-600 dark:text-slate-400 font-medium">CPU</span>
                  <span className="font-bold text-slate-700 dark:text-slate-300">
                    {typeof c.cpu === 'number' ? `${c.cpu}%` : '—'}
                  </span>
                </div>
                {typeof c.cpu === 'number' && (
                  <div className="w-full bg-slate-200 dark:bg-slate-700 rounded-full h-1 overflow-hidden">
                    <div
                      className="bg-blue-600 h-full rounded-full transition-all duration-500"
                      style={{ width: `${Math.min(c.cpu * 4, 100)}%` }}
                    />
                  </div>
                )}

                <div className="flex justify-between text-[10px]">
                  <span className="text-slate-600 dark:text-slate-400 font-medium">Memory</span>
                  <span className="font-bold text-slate-700 dark:text-slate-300">
                    {typeof c.mem_mb === 'number' ? `${c.mem_mb} MB` : '—'}
                  </span>
                </div>
                {typeof c.mem_mb === 'number' && (
                  <div className="w-full bg-slate-200 dark:bg-slate-700 rounded-full h-1 overflow-hidden">
                    <div
                      className="bg-purple-600 h-full rounded-full transition-all duration-500"
                      style={{ width: `${Math.min((c.mem_mb / 256) * 100, 100)}%` }}
                    />
                  </div>
                )}
              </div>

              <div className="text-[9px] font-mono text-slate-600 dark:text-slate-400 pt-0.5">
                {c.uptime || 'Not directly probed'}
              </div>
            </div>
          );
        })}
        </div>
      )}
    </div>
  );
};
