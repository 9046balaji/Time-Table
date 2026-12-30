'use client';

import React, { useEffect, useRef, useState } from 'react';
import { Save, Search, Trash2, X } from 'lucide-react';
import { Faculty, SectionSubjectAssignment, SectionSubjectMapRequest, Subject } from '@/lib/types';
import { useFocusTrap } from '@/hooks/useFocusTrap';
import { FacultyTeamPicker } from '@/components/faculty/FacultyTeamPicker';

export type AssignmentEditorDraft = Omit<SectionSubjectMapRequest, 'section_id' | 'subject_id'>;

interface Props {
  assignment: SectionSubjectAssignment | null;
  selectedCourseId: number | '';
  courses: Subject[];
  faculty: Faculty[];
  draft: AssignmentEditorDraft;
  sectionName: string;
  storedTotal: number;
  maxLabConsecutive?: number | null;
  busy: boolean;
  error: string | null;
  onChange: (changes: Partial<AssignmentEditorDraft>) => void;
  onCourseChange: (id: number | '') => void;
  onClose: () => void;
  onSubmit: () => void;
  onRemove: () => void;
}

const components = [
  { name: 'Lecture', kind: 'lecture', symbol: 'L', slots: 'lecture_slots_needed', faculty: 'lecture_faculty_id', tone: 'bg-blue-50 text-blue-700 border-blue-200 dark:bg-blue-950/60 dark:text-blue-300 dark:border-blue-800' },
  { name: 'Tutorial', kind: 'tutorial', symbol: 'T', slots: 'tutorial_slots_needed', faculty: 'tutorial_faculty_id', tone: 'bg-emerald-50 text-emerald-800 border-emerald-200 dark:bg-emerald-950/60 dark:text-emerald-300 dark:border-emerald-800' },
  { name: 'Practical', kind: 'lab', symbol: 'P', slots: 'lab_slots_needed', faculty: 'lab_lead_faculty_id', tone: 'bg-purple-50 text-purple-700 border-purple-200 dark:bg-purple-950/60 dark:text-purple-300 dark:border-purple-800' },
] as const;

function SearchableFacultySelect({ faculty, value, label, onChange }: { faculty: Faculty[]; value: number | null | undefined; label: string; onChange: (id: number | null) => void }) {
  const [query, setQuery] = useState('');
  const matches = faculty.filter((person) => `${person.name} ${person.employee_id || ''}`.toLowerCase().includes(query.toLowerCase()));
  const selected = faculty.find((person) => person.id === value);
  const visibleFaculty = selected && !matches.some((person) => person.id === selected.id) ? [selected, ...matches] : matches;
  const fieldId = `faculty-select-${label.replace(/[^a-z0-9]+/gi, '-').toLowerCase()}`;
  return (
    <div className="grid grid-cols-1 sm:grid-cols-[minmax(140px,0.8fr)_minmax(180px,1.2fr)] gap-2 flex-1 min-w-0">
      <div className="relative min-w-0">
        <Search className="w-3.5 h-3.5 pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[#475569] dark:text-[#8a8f98]" aria-hidden="true" />
        <input
          type="search"
          aria-label={`Search ${label}`}
          placeholder="Filter faculty…"
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          className="!w-full !h-9 !min-h-0 !pl-8 !pr-2.5 !bg-[#f6f9fc] dark:!bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] rounded-lg text-xs font-medium text-[#0d253d] dark:text-[#f7f8f8] placeholder:text-[#475569] dark:placeholder:text-[#8a8f98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
        />
      </div>
      <select
        id={fieldId}
        aria-label={label}
        value={value ?? ''}
        onChange={(event) => onChange(event.target.value ? Number(event.target.value) : null)}
        className="!w-full !h-9 !min-h-0 !px-2.5 !pr-8 !bg-white dark:!bg-[#0f1011] border border-[#e3e8ee] dark:border-[#23252a] rounded-lg text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd] cursor-pointer"
      >
        <option value="">Unassigned</option>
        {visibleFaculty.map((person) => <option key={person.id} value={person.id}>{person.name}</option>)}
      </select>
    </div>
  );
}

export function AssignmentEditor(props: Props) {
  const { assignment, draft, busy, error, onClose, onChange } = props;
  const dialogRef = useFocusTrap<HTMLDivElement>(true, onClose);
  const errorRef = useRef<HTMLDivElement>(null);
  const [courseSearch, setCourseSearch] = useState('');
  useEffect(() => { if (error) errorRef.current?.focus(); }, [error]);
  const demand = draft.lecture_slots_needed + draft.tutorial_slots_needed + draft.lab_slots_needed;
  const original = assignment ? assignment.lecture_slots_needed + assignment.tutorial_slots_needed + assignment.lab_slots_needed : 0;
  const proposed = props.storedTotal - original + demand;
  const filteredCourses = props.courses.filter((course) => course.id === props.selectedCourseId || `${course.code} ${course.full_name}`.toLowerCase().includes(courseSearch.toLowerCase()));
  const hasLab = draft.lab_slots_needed > 0 || Boolean(draft.lab_co_faculty_ids?.length);
  const invalidLabSpan = draft.lab_consecutive_override != null && draft.lab_slots_needed > 0
    && draft.lab_consecutive_override > draft.lab_slots_needed
    && (assignment?.lab_consecutive_override !== draft.lab_consecutive_override || assignment.lab_slots_needed !== draft.lab_slots_needed);
  const code = assignment?.subject_code;

  return (
    <div className="it-overlay !bg-slate-950/75 backdrop-blur-sm !p-3 sm:!p-5" onClick={(event) => { if (event.target === event.currentTarget) onClose(); }}>
      <div
        ref={dialogRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby="assignment-editor-title"
        aria-describedby="assignment-editor-context"
        tabIndex={-1}
        className="it-dialog ca-dialog !max-w-[900px] !rounded-2xl !shadow-2xl !border !border-[#e3e8ee] dark:!border-[#23252a] !bg-white dark:!bg-[#0f1011] flex flex-col max-h-[92vh]"
      >
        <header className="flex items-start justify-between gap-3 px-5 py-3.5 border-b border-[#e3e8ee] dark:border-[#23252a] shrink-0">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-md bg-[#f6f9fc] dark:bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] px-2 py-0.5 text-[11px] font-semibold text-[#475569] dark:text-[#a1a7b3]">{props.sectionName}</span>
              <h3 id="assignment-editor-title" className="text-base font-bold text-[#0d253d] dark:text-[#f7f8f8] leading-tight">
                {assignment ? `Edit ${code}` : 'Add course to curriculum'}
              </h3>
            </div>
            <p id="assignment-editor-context" className="text-xs text-[#475569] dark:text-[#8a8f98] mt-1 truncate">
              {assignment ? assignment.subject_name : 'Choose a course, set weekly demand and assign its teaching team.'}
            </p>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <div className="hidden sm:flex items-center gap-2 rounded-lg bg-[#f6f9fc] dark:bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] px-2.5 py-1.5 text-xs tabular-nums">
              <span className="font-bold text-[#0d253d] dark:text-[#f7f8f8]">{demand} {demand === 1 ? 'slot' : 'slots'}</span>
              <span className="text-[#94a3b8]">·</span>
              <span className="text-[#475569] dark:text-[#8a8f98]">Section total: <strong className="text-[#0d253d] dark:text-[#f7f8f8]">{proposed}</strong>/wk</span>
            </div>
            <button type="button" aria-label="Close assignment editor" disabled={busy} onClick={onClose} className="p-1.5 rounded-lg text-[#475569] hover:text-[#0d253d] dark:text-[#8a8f98] dark:hover:text-[#f7f8f8] hover:bg-[#f6f9fc] dark:hover:bg-[#141516] cursor-pointer">
              <X size={18} aria-hidden="true" />
            </button>
          </div>
        </header>

        <form className="contents" onSubmit={(event) => { event.preventDefault(); if (!busy && !invalidLabSpan && (assignment || props.selectedCourseId !== '')) props.onSubmit(); }}>
          <div className="px-5 py-3.5 space-y-3 overflow-y-auto flex-1 min-h-0">
            {error && <div ref={errorRef} tabIndex={-1} role="alert" className="it-notice it-notice-error ca-editor-error !py-2 !text-xs">{error}</div>}
            <fieldset disabled={busy} className="space-y-3 border-0 p-0 m-0 min-w-0">
              {!assignment && (
                <div className="grid grid-cols-1 sm:grid-cols-[minmax(180px,0.75fr)_minmax(0,1.25fr)] gap-2.5 rounded-xl border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc]/60 dark:bg-[#141516] p-3">
                  <div className="space-y-1">
                    <label htmlFor="add-course-search" className="block text-[11px] font-semibold text-[#475569] dark:text-[#8a8f98]">Search courses</label>
                    <div className="relative">
                      <Search className="w-3.5 h-3.5 pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[#475569] dark:text-[#8a8f98]" aria-hidden="true" />
                      <input id="add-course-search" type="search" placeholder="Code or title…" value={courseSearch} onChange={(event) => setCourseSearch(event.target.value)} className="!w-full !h-9 !min-h-0 !pl-8 !pr-2.5 !bg-white dark:!bg-[#0f1011] border border-[#e3e8ee] dark:border-[#23252a] rounded-lg text-xs" />
                    </div>
                  </div>
                  <div className="space-y-1">
                    <label htmlFor="add-course-select" className="block text-[11px] font-semibold text-[#475569] dark:text-[#8a8f98]">Course</label>
                    <select id="add-course-select" required value={props.selectedCourseId} onChange={(event) => props.onCourseChange(event.target.value ? Number(event.target.value) : '')} className="!w-full !h-9 !min-h-0 !px-2.5 !pr-8 !bg-white dark:!bg-[#0f1011] border border-[#e3e8ee] dark:border-[#23252a] rounded-lg text-xs font-semibold">
                      <option value="">Choose a course</option>
                      {filteredCourses.map((course) => <option key={course.id} value={course.id}>{course.code} · {course.full_name}</option>)}
                    </select>
                  </div>
                </div>
              )}

              <div className="rounded-xl border border-[#e3e8ee] dark:border-[#23252a] overflow-hidden divide-y divide-[#e3e8ee] dark:divide-[#23252a]">
                <div className="hidden md:grid grid-cols-[120px_92px_minmax(0,1fr)] gap-3 bg-[#f6f9fc] dark:bg-[#141516] px-3.5 py-1.5 text-[11px] font-semibold uppercase tracking-wide text-[#475569] dark:text-[#8a8f98]">
                  <span>Component</span>
                  <span>Slots / wk</span>
                  <span>Instructor (filter &amp; select)</span>
                </div>
                {components.map((component) => {
                  const slotLabel = code ? `${code} ${component.kind} slots` : `${component.name === 'Practical' ? 'Lab' : component.name} slots`;
                  const facultyLabel = code ? `${code} faculty ${component.kind === 'lab' ? 'lab lead' : `for ${component.kind === 'lecture' ? 'lectures' : 'tutorials'}`}` : `${component.kind === 'lab' ? 'Lab lead' : `${component.name} faculty`} for new course`;
                  const slots = draft[component.slots];
                  const facultyId = draft[component.faculty];
                  const shouldShowFaculty = slots > 0 || facultyId != null;
                  return (
                    <div key={component.kind} className="grid grid-cols-1 md:grid-cols-[120px_92px_minmax(0,1fr)] items-center gap-2.5 md:gap-3 px-3.5 py-2.5 bg-white dark:bg-[#0f1011]">
                      <div className="flex items-center gap-2">
                        <span className={`inline-flex items-center justify-center w-6 h-6 rounded-md border text-[11px] font-bold shrink-0 ${component.tone}`}>{component.symbol}</span>
                        <span className="text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8]">{component.name}</span>
                      </div>
                      <input
                        aria-label={slotLabel}
                        type="number"
                        min={0}
                        max={168}
                        step={1}
                        required
                        value={slots}
                        onChange={(event) => onChange({ [component.slots]: Math.max(0, Number(event.target.value) || 0) })}
                        className="!w-24 md:!w-full !h-9 !min-h-0 !px-2.5 tabular-nums text-xs font-semibold !bg-[#f6f9fc] dark:!bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] rounded-lg"
                      />
                      <div className="min-w-0 space-y-1">
                        {shouldShowFaculty ? (
                          <>
                            <SearchableFacultySelect label={facultyLabel} faculty={props.faculty} value={facultyId} onChange={(id) => onChange({ [component.faculty]: id })} />
                            {slots === 0 && <p className="text-[11px] text-amber-800 dark:text-amber-300 m-0">No weekly demand is recorded. The existing instructor link remains editable so it can be cleared.</p>}
                          </>
                        ) : (
                          <p className="text-xs text-[#64748b] dark:text-[#8a8f98] m-0">No weekly demand. Add slots to choose an instructor.</p>
                        )}
                      </div>
                    </div>
                  );
                })}
              </div>

              {invalidLabSpan && (
                <p id="lab-span-error" role="alert" className="it-notice it-notice-error !py-2 !text-xs">
                  Consecutive lab periods cannot exceed weekly practical demand.
                </p>
              )}

              {hasLab && (() => {
                const techCeiling = 12;
                const approvedMax = props.maxLabConsecutive != null && props.maxLabConsecutive >= 1
                  ? Math.min(techCeiling, Math.trunc(props.maxLabConsecutive))
                  : techCeiling;
                const currentOverride = draft.lab_consecutive_override;
                const periodOptions = Array.from({ length: approvedMax }, (_, index) => index + 1);
                if (currentOverride != null && currentOverride > approvedMax && !periodOptions.includes(currentOverride)) {
                  periodOptions.push(currentOverride);
                }
                return (
                  <section className="rounded-xl border border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc]/60 dark:bg-[#141516] p-3 space-y-2.5">
                    <div className="flex flex-wrap items-center justify-between gap-2.5">
                      <div className="flex flex-wrap items-center gap-2 min-w-0">
                        <h4 className="text-xs font-bold text-[#0d253d] dark:text-[#f7f8f8] m-0">Lab grouping &amp; co-instructors</h4>
                        <span className="text-[11px] text-[#475569] dark:text-[#8a8f98]">
                          {props.maxLabConsecutive != null
                            ? `Approved programme limit: up to ${approvedMax} consecutive ${approvedMax === 1 ? 'period' : 'periods'} (max ${techCeiling}).`
                            : `Validated against active regulation (max ${techCeiling} periods).`}
                        </span>
                      </div>
                      <label className="flex items-center gap-2 text-xs font-semibold text-[#0d253d] dark:text-[#f7f8f8] shrink-0">
                        <span className="text-[11px] text-[#475569] dark:text-[#8a8f98]">Block span:</span>
                        <select
                          aria-label={code ? `${code} consecutive lab periods` : 'Consecutive lab periods for new course'}
                          aria-invalid={invalidLabSpan}
                          aria-describedby={invalidLabSpan ? 'lab-span-error' : undefined}
                          value={currentOverride ?? ''}
                          onChange={(event) => onChange({ lab_consecutive_override: event.target.value ? Number(event.target.value) : null })}
                          className="!w-auto !h-8 !min-h-0 !px-2 !pr-7 !bg-white dark:!bg-[#0f1011] border border-[#e3e8ee] dark:border-[#23252a] rounded-md text-xs font-semibold cursor-pointer"
                        >
                          <option value="">Policy default</option>
                          {periodOptions.map((period) => (
                            <option key={period} value={period}>
                              {period} {period === 1 ? 'period' : 'periods'}{props.maxLabConsecutive != null && period > approvedMax ? ' (legacy)' : ''}
                            </option>
                          ))}
                        </select>
                      </label>
                    </div>
                    <FacultyTeamPicker
                      label={code ? `${code} lab co-instructors` : 'Lab co-instructors for new course'}
                      faculty={props.faculty}
                      value={draft.lab_co_faculty_ids || []}
                      onChange={(ids) => onChange({ lab_co_faculty_ids: ids })}
                    />
                  </section>
                );
              })()}
            </fieldset>
          </div>

          <footer className="flex flex-wrap items-center justify-between gap-3 px-5 py-3 border-t border-[#e3e8ee] dark:border-[#23252a] bg-[#f6f9fc]/50 dark:bg-[#141516]/60 shrink-0 rounded-b-2xl">
            <div className="flex items-center gap-3">
              {assignment && (
                <button type="button" disabled={busy} onClick={props.onRemove} aria-label={`Remove ${code} assignment`} className="it-button it-button-quiet it-button-danger !h-9 !min-h-0 !px-2.5">
                  <Trash2 size={14} aria-hidden="true" />Remove course
                </button>
              )}
              <span className="sm:hidden text-xs font-semibold text-[#475569] dark:text-[#8a8f98] tabular-nums">{demand} slots · {proposed}/wk</span>
            </div>
            <div className="flex items-center gap-2 ml-auto">
              <button type="button" disabled={busy} onClick={onClose} className="it-button !h-9 !min-h-0">Cancel</button>
              <button type="submit" disabled={busy || invalidLabSpan || (!assignment && props.selectedCourseId === '')} className="it-button it-button-primary !h-9 !min-h-0">
                <Save size={14} aria-hidden="true" />{busy ? 'Saving…' : assignment ? 'Save assignment' : 'Add course to section'}
              </button>
            </div>
          </footer>
        </form>
      </div>
    </div>
  );
}
