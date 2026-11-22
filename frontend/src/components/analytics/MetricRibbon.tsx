'use client';

import React from 'react';
import {
  Users,
  GraduationCap,
  Building,
  ShieldCheck,
  AlertTriangle,
  Layers,
  TrendingUp,
} from 'lucide-react';

interface MetricRibbonProps {
  data: {
    total_students?: number | null;
    total_sections?: number | null;
    total_faculty?: number | null;
    total_rooms?: number | null;
    occupancy_rate?: number | null;
    total_clashes?: number | null;
    aicte_compliance_rate?: number | null;
    zero_clash_gate?: boolean | null;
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

  const displayCount = (value?: number | null) => value == null ? 'Not measured' : value.toLocaleString();

  const cards = [
    {
      label: 'Student Cohort',
      value: displayCount(data.total_students),
      sub: `${displayCount(data.total_sections)} sections`,
      icon: <GraduationCap className="w-5 h-5 text-blue-600 dark:text-blue-400" />,
      color: 'from-blue-500/10 to-indigo-500/10',
      badge: 'Institution data',
    },
    {
      label: 'Faculty Strength',
      value: displayCount(data.total_faculty),
      sub: data.aicte_compliance_rate == null ? 'Workload compliance not measured' : `${data.aicte_compliance_rate}% reported cap metric`,
      icon: <Users className="w-5 h-5 text-purple-600 dark:text-purple-400" />,
      color: 'from-purple-500/10 to-pink-500/10',
      badge: 'Faculty records',
    },
    {
      label: 'Physical Venues',
      value: displayCount(data.total_rooms),
      sub: 'Room records',
      icon: <Building className="w-5 h-5 text-teal-600 dark:text-teal-400" />,
      color: 'from-teal-500/10 to-emerald-500/10',
      badge: 'Inventory data',
    },
    {
      label: 'Venue Occupancy',
      value: data.occupancy_rate == null ? 'Not measured' : `${data.occupancy_rate}%`,
      sub: 'Reported room occupancy',
      icon: <TrendingUp className="w-5 h-5 text-amber-600 dark:text-amber-400" />,
      color: 'from-amber-500/10 to-orange-500/10',
      badge: 'Selected version',
    },
    {
      label: 'Clash Status Gate',
      value: data.total_clashes == null ? 'Not measured' : `${data.total_clashes} recorded`,
      sub: data.zero_clash_gate === true
        ? 'No recorded clashes; full feasibility not established'
        : data.zero_clash_gate === false ? 'Recorded clash gate did not pass' : 'Independent validation not measured',
      icon: data.zero_clash_gate === false ? (
        <AlertTriangle className="w-5 h-5 text-red-600 dark:text-red-400" />
      ) : data.zero_clash_gate === true ? (
        <ShieldCheck className="w-5 h-5 text-emerald-600 dark:text-emerald-400" />
      ) : (
        <Layers className="w-5 h-5 text-slate-500" />
      ),
      color: data.zero_clash_gate === true
        ? 'from-emerald-500/10 to-teal-500/10'
        : 'from-red-500/10 to-amber-500/10',
      badge: 'Conflict count',
      highlight: data.zero_clash_gate === false ? 'text-red-600 dark:text-red-400' : '',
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
            <span className="text-[9.5px] text-slate-500 dark:text-slate-400 font-medium">Reported</span>
          </div>
        </div>
      ))}
    </div>
  );
}
