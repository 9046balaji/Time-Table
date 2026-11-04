'use client';

import React from 'react';
import {
  Users,
  GraduationCap,
  Building,
  CalendarCheck,
  ShieldCheck,
  AlertTriangle,
  Layers,
  Sparkles,
  TrendingUp,
} from 'lucide-react';

interface MetricRibbonProps {
  data: {
    total_students?: number;
    total_sections?: number;
    total_faculty?: number;
    total_rooms?: number;
    occupancy_rate?: number;
    total_clashes?: number;
    aicte_compliance_rate?: number;
    zero_clash_gate?: boolean;
    version_label?: string;
  };
  loading?: boolean;
}

export function MetricRibbon({ data, loading = false }: MetricRibbonProps) {
  if (loading) {
    return (
      <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-3.5 animate-pulse">
        {[1, 2, 3, 4, 5].map((i) => (
          <div
            key={i}
            className="h-28 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-2xl p-4"
          />
        ))}
      </div>
    );
  }

  const cards = [
    {
      label: 'Student Cohort',
      value: data.total_students !== undefined ? data.total_students.toLocaleString() : '...',
      sub: `${data.total_sections ?? 0} Academic Sections`,
      icon: <GraduationCap className="w-5 h-5 text-blue-600 dark:text-blue-400" />,
      color: 'from-blue-500/10 to-indigo-500/10',
      badge: 'B.Tech ACSE',
    },
    {
      label: 'Faculty Strength',
      value: data.total_faculty !== undefined ? data.total_faculty.toString() : '...',
      sub: `${data.aicte_compliance_rate ?? 100}% AICTE Compliant`,
      icon: <Users className="w-5 h-5 text-purple-600 dark:text-purple-400" />,
      color: 'from-purple-500/10 to-pink-500/10',
      badge: '11 Cadres',
    },
    {
      label: 'Physical Venues',
      value: data.total_rooms !== undefined ? data.total_rooms.toString() : '...',
      sub: 'Campus Blocks & GPU Clusters',
      icon: <Building className="w-5 h-5 text-teal-600 dark:text-teal-400" />,
      color: 'from-teal-500/10 to-emerald-500/10',
      badge: '100% Mapped',
    },
    {
      label: 'Venue Occupancy',
      value: data.occupancy_rate !== undefined ? `${data.occupancy_rate}%` : '...',
      sub: '48 Discrete Periods / Wk',
      icon: <TrendingUp className="w-5 h-5 text-amber-600 dark:text-amber-400" />,
      color: 'from-amber-500/10 to-orange-500/10',
      badge: '6x8 Periods',
    },
    {
      label: 'Clash Status Gate',
      value: data.zero_clash_gate ? '0 Clashes' : `${data.total_clashes ?? 0} Clashes`,
      sub: data.zero_clash_gate
        ? '100% Mathematically Feasible'
        : 'Baseline Historical Clashes',
      icon: data.zero_clash_gate ? (
        <ShieldCheck className="w-5 h-5 text-emerald-600 dark:text-emerald-400" />
      ) : (
        <AlertTriangle className="w-5 h-5 text-red-600 dark:text-red-400" />
      ),
      color: data.zero_clash_gate
        ? 'from-emerald-500/10 to-teal-500/10'
        : 'from-red-500/10 to-amber-500/10',
      badge: data.zero_clash_gate ? '0-Clash Gate' : 'Violations Detected',
      highlight: data.zero_clash_gate ? 'text-emerald-600 dark:text-emerald-400' : 'text-red-600 dark:text-red-400',
    },
  ];

  return (
    <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-5 gap-2.5">
      {cards.map((card, idx) => (
        <div
          key={idx}
          className="bg-white dark:bg-slate-900 border border-slate-200/90 dark:border-slate-800 rounded-xl p-3 shadow-2xs relative overflow-hidden flex flex-col justify-between"
        >
          <div className={`absolute top-0 right-0 w-20 h-20 bg-gradient-to-bl ${card.color} rounded-bl-full pointer-events-none`} />

          <div className="flex items-center justify-between z-10">
            <span className="text-[10px] font-bold text-slate-500 dark:text-slate-400 uppercase tracking-wider">
              {card.label}
            </span>
            <div className="p-1 rounded-lg bg-slate-100 dark:bg-slate-800 border border-slate-200 dark:border-slate-700">
              {card.icon}
            </div>
          </div>

          <div className="my-1.5 z-10">
            <div className={`text-xl font-black tracking-tight text-slate-900 dark:text-white ${card.highlight || ''}`}>
              {card.value}
            </div>
            <div className="text-[10.5px] font-medium text-slate-500 dark:text-slate-400 mt-0.5 truncate">
              {card.sub}
            </div>
          </div>

          <div className="z-10 flex items-center justify-between border-t border-slate-100 dark:border-slate-800/80 pt-1.5">
            <span className="text-[9.5px] font-bold px-1.5 py-0.2 rounded bg-slate-100 dark:bg-slate-800 text-slate-600 dark:text-slate-300">
              {card.badge}
            </span>
            <span className="text-[9.5px] text-slate-500 dark:text-slate-400 font-medium">Live</span>
          </div>
        </div>
      ))}
    </div>
  );
}
