'use client';

import React, { useState } from 'react';
import { LiveRoomTelemetry, GhostBookingAlert } from '@/lib/types';
import { Radio, AlertTriangle, Users, Thermometer, Wind, CheckCircle2, RotateCcw, Cpu } from 'lucide-react';
import { getApiBaseUrl } from '@/lib/api';

interface IoTRoomGridProps {
  rooms: LiveRoomTelemetry[];
  ghostAlerts: GhostBookingAlert[];
  monitoredCount: number;
  activeCount: number;
}

export const IoTRoomGrid: React.FC<IoTRoomGridProps> = ({
  rooms,
  ghostAlerts,
  monitoredCount,
  activeCount
}) => {
  const [reclaiming, setReclaiming] = useState<string | null>(null);
  const [reclaimedMsg, setReclaimedMsg] = useState<string | null>(null);

  const handleReclaim = async (roomCode: string) => {
    setReclaiming(roomCode);
    try {
      const apiBase = getApiBaseUrl();
      const res = await fetch(`${apiBase}/api/v1/agent/telemetry/reclaim`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({
          session_id: 1,
          room_code: roomCode,
          day: 'MON',
          period: 3,
          purpose: 'Reclaimed for Remedial AI Lab Session'
        })
      });
      if (res.ok) {
        setReclaimedMsg(`Venue ${roomCode} successfully reclaimed for remedial sessions!`);
        setTimeout(() => setReclaimedMsg(null), 4000);
      }
    } catch {
      // Handle reclaim failure
    } finally {
      setReclaiming(null);
    }
  };

  return (
    <div className="bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-5 shadow-sm space-y-4">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <div className="p-2 bg-emerald-50 dark:bg-emerald-950/60 rounded-xl text-emerald-600 dark:text-emerald-400">
            <Radio className="w-4 h-4 animate-pulse" />
          </div>
          <div>
            <h3 className="text-sm font-extrabold text-slate-900 dark:text-white">
              SmartClass IoT Optical Headcount & Environmental Grid
            </h3>
            <p className="text-[11px] text-slate-500">
              Edge vision cameras filtered via 1D Discrete Kalman Filter (Q=0.1, R=5.0)
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 text-xs font-bold">
          <span className="px-2.5 py-0.5 rounded-full bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 border border-slate-200 dark:border-slate-700">
            {activeCount} / {monitoredCount} Venues Active
          </span>
        </div>
      </div>

      {/* Ghost Booking Alert Banner */}
      {ghostAlerts.length > 0 && (
        <div className="p-4 bg-amber-50 dark:bg-amber-950/50 border border-amber-300 dark:border-amber-800 rounded-xl space-y-2">
          <div className="flex items-center justify-between">
            <div className="flex items-center gap-2 text-xs font-black text-amber-900 dark:text-amber-200">
              <AlertTriangle className="w-4 h-4 text-amber-600" />
              <span>Ghost Booking Detected: {ghostAlerts.length} Venue(s) Booked but Unoccupied</span>
            </div>
            <span className="text-[10px] font-bold text-amber-700 dark:text-amber-300 uppercase tracking-wider">
              Autonomous Triage
            </span>
          </div>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-3 pt-1">
            {ghostAlerts.map((g) => (
              <div
                key={g.room_code}
                className="p-3 bg-white dark:bg-slate-900 rounded-lg border border-amber-200 dark:border-amber-900/60 flex items-center justify-between gap-3"
              >
                <div>
                  <div className="font-extrabold text-xs text-slate-900 dark:text-white">
                    Room {g.room_code} ({g.scheduled_section})
                  </div>
                  <div className="text-[10px] text-slate-500">
                    Sensor Headcount: <strong className="text-red-600">{g.detected_headcount}</strong> / {g.capacity} seats
                  </div>
                </div>
                <button
                  onClick={() => handleReclaim(g.room_code)}
                  disabled={reclaiming === g.room_code}
                  className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-amber-600 hover:bg-amber-700 text-white rounded-lg text-[11px] font-extrabold transition-all shadow-xs cursor-pointer shrink-0"
                >
                  <RotateCcw className={`w-3 h-3 ${reclaiming === g.room_code ? 'animate-spin' : ''}`} />
                  {reclaiming === g.room_code ? 'Reclaiming...' : '1-Click Reclaim'}
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {reclaimedMsg && (
        <div className="p-3 bg-emerald-50 dark:bg-emerald-950/60 border border-emerald-300 dark:border-emerald-800 rounded-xl text-xs font-bold text-emerald-800 dark:text-emerald-200 flex items-center gap-2">
          <CheckCircle2 className="w-4 h-4 text-emerald-600" />
          <span>{reclaimedMsg}</span>
        </div>
      )}

      {/* Key Campus Venues Live Grid */}
      {rooms.length === 0 ? (
        <div className="py-8 text-center text-xs text-slate-400 bg-slate-50 dark:bg-slate-800/30 rounded-xl border border-dashed border-slate-200 dark:border-slate-800">
          No live room telemetry streams detected from edge sensors.
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {rooms.map((r) => {
            const safeCapacity = r.capacity > 0 ? r.capacity : 1;
            const fillRatio = Math.round((r.headcount / safeCapacity) * 100);
            const isGpu = r.status.includes('GPU') || r.room_code.includes('AFTF');
            const isGhost = r.status === 'GHOST_ALERT';

          return (
            <div
              key={r.room_code}
              className={`p-3.5 rounded-xl border transition-all ${
                isGhost
                  ? 'bg-amber-50/50 dark:bg-amber-950/30 border-amber-300 dark:border-amber-800'
                  : isGpu
                  ? 'bg-purple-50/40 dark:bg-purple-950/30 border-purple-200 dark:border-purple-800'
                  : 'bg-slate-50/60 dark:bg-slate-800/40 border-slate-200 dark:border-slate-800'
              }`}
            >
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <span className="font-mono font-black text-sm text-slate-900 dark:text-white">
                    {r.room_code}
                  </span>
                  <span className="text-[10px] font-bold px-1.5 py-0.5 rounded bg-slate-200 dark:bg-slate-700 text-slate-700 dark:text-slate-300">
                    {r.block}
                  </span>
                </div>
                {isGpu && (
                  <span className="inline-flex items-center gap-1 text-[9px] font-extrabold text-purple-700 dark:text-purple-300 bg-purple-100 dark:bg-purple-950/80 px-2 py-0.5 rounded-full">
                    <Cpu className="w-2.5 h-2.5" /> High-GPU
                  </span>
                )}
                {isGhost && (
                  <span className="inline-flex items-center gap-1 text-[9px] font-extrabold text-amber-700 dark:text-amber-300 bg-amber-100 dark:bg-amber-950/80 px-2 py-0.5 rounded-full">
                    <AlertTriangle className="w-2.5 h-2.5" /> Ghost Alert
                  </span>
                )}
              </div>

              <div className="text-xs text-slate-500 font-medium truncate pt-1">
                {r.name}
              </div>

              {/* Headcount fill bar */}
              <div className="space-y-1 pt-2">
                <div className="flex items-baseline justify-between text-xs">
                  <span className="text-slate-500 text-[10px] font-medium flex items-center gap-1">
                    <Users className="w-3 h-3 text-slate-400" /> Headcount:
                  </span>
                  <span className="font-extrabold text-slate-900 dark:text-white text-xs">
                    {r.headcount} / {r.capacity} seats ({fillRatio}%)
                  </span>
                </div>
                <div className="w-full bg-slate-200 dark:bg-slate-700 rounded-full h-1.5 overflow-hidden">
                  <div
                    className={`h-full rounded-full transition-all duration-500 ${
                      isGhost ? 'bg-red-500' : fillRatio > 90 ? 'bg-amber-500' : 'bg-emerald-500'
                    }`}
                    style={{ width: `${Math.min(fillRatio, 100)}%` }}
                  />
                </div>
              </div>

              {/* Environmental Indicators */}
              <div className="grid grid-cols-3 gap-1 pt-2.5 text-[10px] text-slate-600 dark:text-slate-400 border-t border-slate-200/80 dark:border-slate-700/60">
                <div className="flex items-center gap-1">
                  <Thermometer className="w-3 h-3 text-rose-500" />
                  <span className="font-bold">{r.temp_c}°C</span>
                </div>
                <div className="flex items-center gap-1">
                  <Wind className="w-3 h-3 text-blue-500" />
                  <span className="font-bold">{r.co2_ppm} ppm</span>
                </div>
                <div className="text-right font-mono font-bold text-slate-500">
                  {r.noise_db} dB
                </div>
              </div>
            </div>
          );
        })}
        </div>
      )}
    </div>
  );
};
