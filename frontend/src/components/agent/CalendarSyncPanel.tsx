'use client';

import React from 'react';
import { Download, Calendar, Layers, CheckCircle2 } from 'lucide-react';
import { getApiBaseUrl } from '@/lib/api';

export function CalendarSyncPanel() {
  const apiBase = getApiBaseUrl();

  return (
    <div className="rounded-3xl border border-slate-200 dark:border-slate-800 bg-white dark:bg-slate-900 p-6 shadow-sm space-y-6">
      <div className="flex items-center gap-3 border-b border-slate-100 dark:border-slate-800 pb-5">
        <div className="p-2.5 bg-blue-100 dark:bg-blue-950 text-blue-700 dark:text-blue-400 rounded-xl">
          <Calendar className="w-6 h-6" />
        </div>
        <div>
          <h2 className="text-xl font-black text-slate-900 dark:text-white">RFC 5545 Dynamic iCalendar Feeds</h2>
          <p className="text-xs text-slate-500">Live calendar subscriptions and one-click .ics export for Google Calendar, Apple Calendar, or Microsoft Outlook.</p>
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
        <div className="p-5 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-700 space-y-3">
          <div className="flex items-center gap-2 text-indigo-600 dark:text-indigo-400">
            <Layers className="w-4 h-4" />
            <h4 className="font-extrabold text-sm text-slate-900 dark:text-white">Full Department Master</h4>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400">All 44 academic sections, 1,000 slots across School of Computing.</p>
          <a
            href={`${apiBase}/api/v1/export/ical/master`}
            download
            className="inline-flex items-center justify-center gap-2 w-full px-4 py-2.5 bg-indigo-600 hover:bg-indigo-700 text-white rounded-xl text-xs font-bold transition-all shadow-sm shadow-indigo-600/20"
          >
            <Download className="w-3.5 h-3.5" />
            Download Master .ics
          </a>
        </div>

        <div className="p-5 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-700 space-y-3">
          <div className="flex items-center gap-2 text-purple-600 dark:text-purple-400">
            <Calendar className="w-4 h-4" />
            <h4 className="font-extrabold text-sm text-slate-900 dark:text-white">2nd Year Cohort Feed</h4>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400">All Year-2 sections (II AIML-A..J, II CSBS, II DS-A/B).</p>
          <a
            href={`${apiBase}/api/v1/export/ical/cohort/YEAR_2`}
            download
            className="inline-flex items-center justify-center gap-2 w-full px-4 py-2.5 bg-purple-600 hover:bg-purple-700 text-white rounded-xl text-xs font-bold transition-all shadow-sm shadow-purple-600/20"
          >
            <Download className="w-3.5 h-3.5" />
            Download Year-2 .ics
          </a>
        </div>

        <div className="p-5 bg-slate-50 dark:bg-slate-800/60 rounded-2xl border border-slate-200 dark:border-slate-700 space-y-3">
          <div className="flex items-center gap-2 text-emerald-600 dark:text-emerald-400">
            <CheckCircle2 className="w-4 h-4" />
            <h4 className="font-extrabold text-sm text-slate-900 dark:text-white">Section Feed (II AIML-A)</h4>
          </div>
          <p className="text-xs text-slate-500 dark:text-slate-400">Weekly recurring class schedule for student calendar sync.</p>
          <a
            href={`${apiBase}/api/v1/export/ical/section/II_AIML_A`}
            download
            className="inline-flex items-center justify-center gap-2 w-full px-4 py-2.5 bg-emerald-600 hover:bg-emerald-700 text-white rounded-xl text-xs font-bold transition-all shadow-sm shadow-emerald-600/20"
          >
            <Download className="w-3.5 h-3.5" />
            Download Section .ics
          </a>
        </div>
      </div>
    </div>
  );
}
