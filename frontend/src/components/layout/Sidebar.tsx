'use client';

import React from 'react';
import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { LayoutDashboard, Calendar, Upload, Settings, Download, Cpu, User, Sparkles, Bot, BarChart3, ShieldCheck, Building2 } from 'lucide-react';
import { VfstrLogo } from '@/components/ui/VfstrLogo';

const NAV_ITEMS = [
  { href: '/', label: 'Dashboard', icon: LayoutDashboard },
  { href: '/onboarding', label: 'College Onboarding', icon: Building2 },
  { href: '/schedule', label: 'Schedule Workbench', icon: Calendar },
  { href: '/ai-scheduler', label: 'AI Draft Generator', icon: Sparkles },
  { href: '/agent', label: '7-Agent Policy Studio', icon: Bot },
  { href: '/constraints', label: 'Rules & Constraints Engine', icon: ShieldCheck },
  { href: '/configure', label: 'Data Management', icon: Settings },
  { href: '/import', label: 'Import Excel', icon: Upload },
  { href: '/export', label: 'Export Options', icon: Download },
  { href: '/analytics', label: 'Analytics Observatory', icon: BarChart3 },
  { href: '/settings', label: 'System Settings', icon: User },
];

interface SidebarProps {
  isCollapsed?: boolean;
  onToggle?: () => void;
}

export function Sidebar({ isCollapsed = false }: SidebarProps) {
  const pathname = usePathname();

  return (
    <aside className={`${isCollapsed ? 'w-20 p-2.5' : 'w-64 p-4'} bg-slate-950 text-white h-screen flex flex-col justify-between transition-all duration-300 shrink-0 border-r border-slate-800/80 overflow-y-auto z-30 shadow-xl`}>

      <div>
        {/* Header / Brand */}
        <div className={`flex items-center ${isCollapsed ? 'justify-center py-3' : 'justify-between px-2.5 py-3.5'} border-b border-slate-800/80 mb-5`}>
          {!isCollapsed ? (
            <div className="flex items-center gap-3">
              <div className="w-10 h-10 rounded-2xl p-1 bg-slate-900 border border-slate-700/80 flex items-center justify-center shadow-lg shadow-purple-500/10 shrink-0">
                <VfstrLogo className="w-8 h-8 drop-shadow-sm" />
              </div>
              <div>
                <h1 className="font-extrabold text-sm tracking-tight text-white leading-tight">VFSTR Scheduler</h1>
                <p className="text-[11px] text-blue-400 font-semibold tracking-wide">ACSE Dept • AY 2026-27</p>
              </div>
            </div>
          ) : (
            <div className="w-10 h-10 rounded-2xl p-1 bg-slate-900 border border-slate-700/80 flex items-center justify-center shadow-lg shadow-purple-500/10 shrink-0" title="VFSTR Scheduler • ACSE Dept">
              <VfstrLogo className="w-8 h-8" />
            </div>
          )}
        </div>

        {/* Navigation Items */}
        <nav className="space-y-1.5">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const isActive = pathname === item.href;
            return (
              <Link
                key={item.href}
                href={item.href}
                title={isCollapsed ? item.label : undefined}
                className={`group flex items-center ${isCollapsed ? 'justify-center px-0 py-3 rounded-xl' : 'gap-3 px-3.5 py-2.5 rounded-xl'} text-xs font-bold transition-all relative ${isActive
                  ? 'bg-gradient-to-r from-blue-600 to-indigo-600 text-white shadow-md shadow-blue-600/30 font-extrabold'
                  : 'text-slate-400 hover:text-slate-100 hover:bg-slate-900/90'
                  }`}
              >
                {isActive && !isCollapsed && (
                  <span className="absolute left-0 top-2 bottom-2 w-1 bg-white rounded-r-full" />
                )}
                <Icon className={`w-4 h-4 shrink-0 transition-transform group-hover:scale-110 ${isActive ? 'text-white' : 'text-slate-400 group-hover:text-slate-200'}`} />
                {!isCollapsed && <span className="tracking-tight">{item.label}</span>}
              </Link>
            );
          })}
        </nav>
      </div>

      {/* Baseline Status Card */}
      {!isCollapsed ? (
        <div className="p-3.5 bg-gradient-to-br from-slate-900 to-slate-950 rounded-2xl border border-slate-800/80 shadow-inner">
          <div className="flex items-center justify-between text-[11px] text-slate-400 mb-1.5 font-semibold">
            <span>Solver Engine</span>
            <span className="inline-flex items-center gap-1 text-[10px] text-emerald-400 font-bold">
              <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 animate-pulse"></span>
              OR-Tools CP-SAT
            </span>
          </div>
          <div className="flex items-center justify-between text-xs font-bold text-slate-200 pt-1 border-t border-slate-800/60">
            <span>Baseline Clashes</span>
            <span className="px-2 py-0.5 bg-red-500/20 text-red-400 text-[10px] rounded-lg font-black border border-red-500/30">51 in V5</span>
          </div>
        </div>
      ) : (
        <div className="p-2 bg-slate-900 rounded-xl border border-slate-800 text-center" title="OR-Tools CP-SAT Engine Active">
          <span className="w-2.5 h-2.5 rounded-full bg-emerald-500 inline-block animate-pulse"></span>
        </div>
      )}
    </aside>
  );
}
