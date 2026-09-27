"use client";

import React from "react";
import { TimetableGrid, SlotEntry } from "@/components/timetable/TimetableGrid";

interface StackScheduleViewProps {
  selectedCohort: string;
  setSelectedCohort: (cohort: string) => void;
  stackSections: string[];
  entries: SlotEntry[];
  onCellClick: (slot: SlotEntry) => void;
}

export const StackScheduleView: React.FC<StackScheduleViewProps> = ({
  selectedCohort,
  setSelectedCohort,
  stackSections,
  entries,
  onCellClick,
}) => {
  return (
    <div className="space-y-6">
      <div className="bg-white dark:bg-slate-900 p-4 rounded-2xl border border-slate-200 dark:border-slate-800 shadow-sm flex items-center justify-between">
        <div className="flex items-center gap-2">
          <label className="text-xs font-bold text-slate-600 dark:text-slate-400">Select Cohort:</label>
          <select
            value={selectedCohort}
            onChange={(e) => setSelectedCohort(e.target.value)}
            className="bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 text-slate-900 dark:text-slate-100 px-4 py-1.5 rounded-xl text-xs font-bold shadow-sm focus:outline-none cursor-pointer"
          >
            <option value="II_AIML">II Year AIML Cohort (Sections A-J)</option>
            <option value="III_AIML">III Year AIML Cohort (Sections A-G)</option>
            <option value="IV_AIML">IV Year AIML Cohort (Sections A-E)</option>
            <option value="OTHER">Other Specialized Branches (CS / DS)</option>
          </select>
        </div>
      </div>

      <div className="space-y-8">
        {stackSections.map((secName) => {
          const secEntries = entries.filter((e) => e.sectionName === secName);
          return (
            <div key={secName} className="space-y-2">
              <h3 className="text-sm font-bold text-slate-800 dark:text-slate-200 px-1">{secName}</h3>
              <TimetableGrid
                sectionName={secName}
                entries={secEntries}
                onCellClick={onCellClick}
                hideHeader={true}
                hideToolbar={true}
                compact={true}
              />
            </div>
          );
        })}
      </div>
    </div>
  );
};
