'use client';

import React from 'react';
import { Layers, Grid } from 'lucide-react';
import { TimetableGrid, SlotEntry } from '@/components/timetable/TimetableGrid';

export interface StackScheduleViewProps {
  selectedCohort: string;
  setSelectedCohort: (cohort: string) => void;
  stackSections: string[];
  entries: SlotEntry[];
  onCellClick: (slot: SlotEntry) => void;
  availableCohorts?: string[];
  subjectList?: any[];
}

export const StackScheduleView: React.FC<StackScheduleViewProps> = ({
  selectedCohort,
  setSelectedCohort,
  stackSections,
  entries,
  onCellClick,
  availableCohorts,
  subjectList,
}) => {
  const defaultCohorts = [
    { value: 'II_AIML', label: 'II Year AIML Cohort' },
    { value: 'III_AIML', label: 'III Year AIML Cohort' },
    { value: 'IV_AIML', label: 'IV Year AIML Cohort' },
    { value: 'II_CS', label: 'II Year CS Cohort' },
    { value: 'III_CS', label: 'III Year CS Cohort' },
    { value: 'II_DS', label: 'II Year DS Cohort' },
    { value: 'III_DS', label: 'III Year DS Cohort' },
    { value: 'OTHER', label: 'Other Specialized Branches' },
  ];

  const cohortOptions = availableCohorts && availableCohorts.length > 0
    ? availableCohorts.map((c) => ({
        value: c,
        label: c.replace(/_/g, ' ') + ' Cohort',
      }))
    : defaultCohorts;

  return (
    <div className="space-y-6">
      {/* Cohort Selector Header Bar */}
      <div className="bg-card p-3.5 sm:p-4 rounded-2xl border border-border shadow-xs flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <div className="p-2 bg-primary/10 rounded-xl text-primary border border-primary/20 shrink-0">
            <Layers className="w-4 h-4" />
          </div>
          <div>
            <span className="text-[10px] font-black uppercase tracking-wider text-muted-foreground block">
              COHORT STACK EXPLORER
            </span>
            <div className="flex items-center gap-2 mt-0.5">
              <label htmlFor="cohort-select" className="text-xs font-bold text-foreground">
                Active Cohort:
              </label>
              <select
                id="cohort-select"
                value={selectedCohort}
                onChange={(e) => setSelectedCohort(e.target.value)}
                className="bg-background border border-border text-foreground px-3 py-1 rounded-xl text-xs font-bold shadow-2xs focus:outline-none focus:ring-1 focus:ring-primary cursor-pointer"
              >
                {cohortOptions.map((opt) => (
                  <option key={opt.value} value={opt.value} className="bg-background text-foreground">
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>
          </div>
        </div>

        <span className="text-xs font-mono font-bold text-muted-foreground bg-muted px-2.5 py-1 rounded-xl">
          {stackSections.length} Stacked Sections
        </span>
      </div>

      {/* Stacked Sections List */}
      <div className="space-y-6">
        {stackSections.map((secName) => {
          const secEntries = entries.filter((e) => (e as any).section === secName || e.sectionName === secName);
          return (
            <div
              key={secName}
              className="space-y-2.5 p-3.5 sm:p-4 bg-card rounded-2xl border border-border shadow-xs"
            >
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2">
                  <Grid className="w-4 h-4 text-primary" />
                  <h3 className="text-sm font-black text-foreground">{secName}</h3>
                </div>
                <span className="text-xs font-mono font-bold px-2 py-0.5 rounded-full bg-primary/10 text-primary">
                  {secEntries.length} Slots Scheduled
                </span>
              </div>
              <TimetableGrid
                sectionName={secName}
                entries={secEntries}
                onCellClick={onCellClick}
                hideHeader={true}
                hideToolbar={true}
                hideRoster={true}
                compact={true}
                subjectList={subjectList}
              />
            </div>
          );
        })}
      </div>
    </div>
  );
};
