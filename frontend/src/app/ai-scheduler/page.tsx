"use client";

import React, { useState } from "react";
import Link from "next/link";
import { Sparkles, Calendar, Bot, ShieldCheck } from "lucide-react";
import { ScheduleSetupWizard } from "@/components/wizard/ScheduleSetupWizard";
import { WizardGenerationResponse } from "@/lib/types";

export default function AISchedulerPage() {
  const [, setLastGenerated] = useState<WizardGenerationResponse | null>(null);

  return (
    <div className="space-y-4 w-full max-w-full">
      {/* Page Header */}
      <div className="flex flex-col gap-2">
        <div>
          <div className="flex items-center gap-2 mb-0.5 flex-wrap">
            <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-blue-100 dark:bg-blue-950/60 border border-blue-200 dark:border-blue-800 text-blue-700 dark:text-blue-300 text-[11px] font-bold">
              <Sparkles className="w-3 h-3 animate-pulse" />
              OR-Tools CP-SAT · 0-Clash Guarantee
            </span>
            <span className="inline-flex items-center gap-1.5 px-2 py-0.5 rounded-full bg-emerald-100 dark:bg-emerald-950/60 border border-emerald-200 dark:border-emerald-800 text-emerald-700 dark:text-emerald-300 text-[11px] font-bold">
              <ShieldCheck className="w-3 h-3" />
              15-Agent Consensus Certified
            </span>
          </div>
          <div className="flex items-center justify-between gap-3 flex-wrap">
            <h1 className="text-xl font-bold tracking-tight text-slate-900 dark:text-white">AI Timetable Generator</h1>

            <div className="flex items-center justify-end gap-2 flex-wrap">
              <Link
                href="/schedule"
                className="shrink-0 inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-white dark:bg-slate-800 border border-slate-200 dark:border-slate-700 text-slate-700 dark:text-slate-300 text-xs font-bold hover:border-blue-400 dark:hover:border-blue-600 transition-colors shadow-sm"
              >
                <Calendar className="w-3.5 h-3.5 text-blue-500" />
                View Timetable Grid
              </Link>
              <Link
                href="/agent"
                className="shrink-0 inline-flex items-center gap-1.5 px-3 py-2 rounded-xl bg-indigo-50 dark:bg-indigo-950/60 border border-indigo-200 dark:border-indigo-800 text-indigo-700 dark:text-indigo-300 text-xs font-bold hover:bg-indigo-100 dark:hover:bg-indigo-900/60 transition-colors shadow-sm"
              >
                <Bot className="w-3.5 h-3.5 text-indigo-500" />
                15-Agent Studio
              </Link>
            </div>
          </div>
        </div>
      </div>

      {/* Main Wizard */}
      <ScheduleSetupWizard onSuccess={setLastGenerated} />
    </div>
  );
}
