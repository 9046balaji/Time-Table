'use client';

import React, { useState } from 'react';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import {
  AlertCircle,
  Home,
  Calendar,
  Sparkles,
  Activity,
  Settings,
  Search,
  ArrowRight,
  Compass,
} from 'lucide-react';

export default function NotFound() {
  const [searchQuery, setSearchQuery] = useState('');
  const router = useRouter();

  const handleSearchSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!searchQuery.trim()) return;
    // Route to schedule workbench with search filter
    router.push(`/schedule?search=${encodeURIComponent(searchQuery.trim())}`);
  };

  const quickLinks = [
    {
      title: 'Timetable Grid Workbench',
      description: 'View 44 section grids, faculty allocations, and venue schedules',
      href: '/schedule',
      icon: <Calendar className="w-5 h-5 text-blue-600 dark:text-blue-400" />,
    },
    {
      title: 'Autonomous AI Scheduler',
      description: 'Execute CP-SAT math solver to auto-generate clash-free schedules',
      href: '/ai-scheduler',
      icon: <Sparkles className="w-5 h-5 text-purple-600 dark:text-purple-400" />,
    },
    {
      title: 'Live IoT Telemetry',
      description: 'Stream edge headcounts, Kalman filter data, and system metrics',
      href: '/telemetry',
      icon: <Activity className="w-5 h-5 text-teal-600 dark:text-teal-400" />,
    },
    {
      title: 'Master Data Profiler',
      description: 'Manage Faculty dossiers, Venue blueprints, and Subject catalog',
      href: '/configure',
      icon: <Settings className="w-5 h-5 text-emerald-600 dark:text-emerald-400" />,
    },
  ];

  return (
    <div className="min-h-[80vh] flex flex-col items-center justify-center p-4 sm:p-6 text-center max-w-3xl mx-auto">
      {/* 404 Visual Icon */}
      <div className="w-16 h-16 rounded-2xl bg-amber-50 dark:bg-amber-950/60 border border-amber-200 dark:border-amber-800/80 flex items-center justify-center mb-4 text-amber-600 dark:text-amber-400 shadow-sm animate-in zoom-in-95 duration-200">
        <Compass className="w-8 h-8" />
      </div>

      <div className="inline-flex items-center gap-1.5 px-3 py-1 bg-amber-100/80 dark:bg-amber-900/30 text-amber-800 dark:text-amber-300 text-xs font-mono font-bold rounded-full mb-3 border border-amber-200 dark:border-amber-800/60">
        <AlertCircle className="w-3.5 h-3.5" />
        <span>HTTP 404 — Destination Not Found</span>
      </div>

      <h1 className="text-3xl sm:text-4xl font-extrabold text-slate-900 dark:text-slate-100 tracking-tight">
        Page or Resource Not Found
      </h1>
      <p className="text-sm text-slate-500 dark:text-slate-400 mt-2 max-w-lg">
        The timetable section, report, or configuration link you followed does not exist or has been moved. Use the quick search or jump to a primary workspace below.
      </p>

      {/* Embedded Search Box */}
      <form onSubmit={handleSearchSubmit} className="mt-6 w-full max-w-md relative">
        <div className="relative flex items-center">
          <Search className="w-4 h-4 text-slate-500 dark:text-slate-400 absolute left-3.5 pointer-events-none" />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder="Search section (II AIML-A), faculty (Dr. Rao), room (604)..."
            className="w-full pl-10 pr-24 py-2.5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 rounded-xl text-xs text-slate-900 dark:text-slate-100 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500/20 focus:border-blue-500 shadow-xs"
          />
          <button
            type="submit"
            className="absolute right-1.5 px-3 py-1.5 bg-blue-600 hover:bg-blue-700 text-white font-semibold text-xs rounded-lg transition-colors cursor-pointer"
          >
            Search
          </button>
        </div>
      </form>

      {/* Quick Jump Recommendation Cards */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 mt-8 w-full text-left">
        {quickLinks.map((link) => (
          <Link
            key={link.href}
            href={link.href}
            className="group flex items-start gap-3.5 p-3.5 bg-white dark:bg-slate-900 border border-slate-200 dark:border-slate-800 hover:border-blue-300 dark:hover:border-blue-700 rounded-2xl shadow-2xs hover:shadow-xs transition-all"
          >
            <div className="p-2 rounded-xl bg-slate-50 dark:bg-slate-800 border border-slate-200 dark:border-slate-700 group-hover:scale-105 transition-transform shrink-0">
              {link.icon}
            </div>
            <div className="min-w-0 flex-1">
              <div className="flex items-center justify-between">
                <h4 className="text-xs font-bold text-slate-900 dark:text-slate-100 group-hover:text-blue-600 dark:group-hover:text-blue-400 transition-colors">
                  {link.title}
                </h4>
                <ArrowRight className="w-3.5 h-3.5 text-slate-500 dark:text-slate-400 group-hover:translate-x-0.5 transition-transform" />
              </div>
              <p className="text-[11px] text-slate-500 dark:text-slate-400 mt-0.5 line-clamp-1">
                {link.description}
              </p>
            </div>
          </Link>
        ))}
      </div>

      {/* Return to Dashboard */}
      <div className="mt-8">
        <Link
          href="/"
          className="inline-flex items-center gap-2 px-5 py-2.5 bg-slate-100 hover:bg-slate-200 dark:bg-slate-800 dark:hover:bg-slate-700 text-slate-700 dark:text-slate-200 font-semibold text-xs rounded-xl border border-slate-200 dark:border-slate-700 transition-colors"
        >
          <Home className="w-4 h-4" />
          <span>Return to Department Dashboard</span>
        </Link>
      </div>
    </div>
  );
}
