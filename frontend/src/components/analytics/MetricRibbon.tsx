'use client';

import React from 'react';
import { motion } from 'motion/react';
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
    <section aria-label="Selected timetable overview metrics" className="grid grid-cols-1 min-[420px]:grid-cols-2 md:grid-cols-3 xl:grid-cols-5 gap-3">
      {cards.map((card, idx) => (
        <motion.div
          key={idx}
          initial={{ opacity: 0, y: 10 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ duration: 0.24, delay: Math.min(idx, 4) * 0.045, ease: 'easeOut' }}
          className="group relative flex min-h-32 flex-col justify-between overflow-hidden rounded-2xl border border-[#e3e8ee] bg-white p-3.5 shadow-[0_8px_24px_rgba(0,55,112,0.06)] transition-[transform,border-color,box-shadow] duration-200 hover:-translate-y-0.5 hover:shadow-[0_13px_27px_-5px_rgba(50,50,93,0.12)] motion-reduce:transition-none motion-reduce:hover:transform-none dark:border-[#23252a] dark:bg-[#0f1011] dark:shadow-none"
        >
          <div className={`absolute top-0 right-0 w-20 h-20 bg-gradient-to-bl ${card.color} rounded-bl-full pointer-events-none`} />

          <div className="flex items-center justify-between z-10">
            <span className="text-[10px] font-bold text-[#64748d] dark:text-[#8a8f98] uppercase tracking-wider">
              {card.label}
            </span>
            <div className="p-1.5 rounded-lg bg-[#f6f9fc] dark:bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] transition-transform duration-200 group-hover:scale-105 motion-reduce:transition-none motion-reduce:transform-none">
              {card.icon}
            </div>
          </div>

          <div className="my-1.5 z-10">
            <div className={`text-xl font-bold tracking-tight tabular-nums text-[#0d253d] dark:text-[#f7f8f8] ${card.highlight || ''}`}>
              {card.value}
            </div>
            <div className="text-[11px] font-medium text-[#64748d] dark:text-[#8a8f98] mt-0.5 truncate">
              {card.sub}
            </div>
          </div>

          <div className="z-10 flex items-center justify-between border-t border-[#e3e8ee] dark:border-[#23252a] pt-2">
            <span className="text-[10px] font-semibold px-2 py-0.5 rounded-full bg-[#f6f9fc] dark:bg-[#141516] text-[#64748d] dark:text-[#8a8f98]">
              {card.badge}
            </span>
            <span className="text-[10px] text-[#64748d] dark:text-[#8a8f98] font-medium">Reported</span>
          </div>
        </motion.div>
      ))}
    </section>
  );
}
