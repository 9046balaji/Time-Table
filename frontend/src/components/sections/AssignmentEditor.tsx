'use client';

import React, { useEffect, useRef, useState } from 'react';
import { Save, Trash2, X } from 'lucide-react';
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
  weeklyQuota: number;
  busy: boolean;
  error: string | null;
  onChange: (changes: Partial<AssignmentEditorDraft>) => void;
  onCourseChange: (id: number | '') => void;
  onClose: () => void;
  onSubmit: () => void;
  onRemove: () => void;
}

const components = [
  { name: 'Lecture', kind: 'lecture', symbol: 'L', slots: 'lecture_slots_needed', faculty: 'lecture_faculty_id' },
  { name: 'Tutorial', kind: 'tutorial', symbol: 'T', slots: 'tutorial_slots_needed', faculty: 'tutorial_faculty_id' },
  { name: 'Practical', kind: 'lab', symbol: 'P', slots: 'lab_slots_needed', faculty: 'lab_lead_faculty_id' },
] as const;

function SearchableFacultySelect({ faculty, value, label, onChange }: { faculty: Faculty[]; value: number | null | undefined; label: string; onChange: (id: number | null) => void }) {
  const [query, setQuery] = useState('');
  const matches = faculty.filter((person) => `${person.name} ${person.employee_id || ''}`.toLowerCase().includes(query.toLowerCase()));
  const selected = faculty.find((person) => person.id === value);
  const visibleFaculty = selected && !matches.some((person) => person.id === selected.id) ? [selected, ...matches] : matches;
  return <div className="it-field"><label htmlFor={`faculty-select-${label.replace(/[^a-z0-9]+/gi, '-').toLowerCase()}`}>{label}</label><input type="search" aria-label={`Search ${label}`} placeholder="Name or employee ID…" value={query} onChange={(event) => setQuery(event.target.value)} /><select id={`faculty-select-${label.replace(/[^a-z0-9]+/gi, '-').toLowerCase()}`} aria-label={label} value={value ?? ''} onChange={(event) => onChange(event.target.value ? Number(event.target.value) : null)}><option value="">Unassigned</option>{visibleFaculty.map((person) => <option key={person.id} value={person.id}>{person.name}</option>)}</select></div>;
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
  const exceeds = proposed > props.weeklyQuota;
  const blocked = exceeds && (!assignment || demand > original);
  const filteredCourses = props.courses.filter((course) => course.id === props.selectedCourseId || `${course.code} ${course.full_name}`.toLowerCase().includes(courseSearch.toLowerCase()));
  const hasLab = draft.lab_slots_needed > 0 || Boolean(draft.lab_co_faculty_ids?.length);
  const code = assignment?.subject_code;
  return <div className="it-overlay" onClick={(event) => { if (event.target === event.currentTarget) onClose(); }}><div ref={dialogRef} role="dialog" aria-modal="true" aria-labelledby="assignment-editor-title" aria-describedby="assignment-editor-context" tabIndex={-1} className="it-dialog ca-dialog">
    <header className="it-dialog-head"><div><span className="it-kicker">{props.sectionName}</span><h3 id="assignment-editor-title" className="it-heading">{assignment ? `Edit ${code}` : 'Add course to curriculum'}</h3><p id="assignment-editor-context" className="it-description">{assignment ? assignment.subject_name : 'Choose a course, set weekly demand and link its teaching team.'}</p></div><button type="button" aria-label="Close assignment editor" disabled={busy} onClick={onClose} className="it-button it-button-quiet"><X aria-hidden="true" /></button></header>
    <form className="contents" onSubmit={(event) => { event.preventDefault(); if (!blocked && !busy && (assignment || props.selectedCourseId !== '')) props.onSubmit(); }}><div className="it-dialog-body">
      {error && <div ref={errorRef} tabIndex={-1} role="alert" className="it-notice it-notice-error">{error}</div>}
      <fieldset disabled={busy} className="ca-editor-fields">
        {!assignment && <div className="ca-course-choice"><label className="it-field">Search courses<input type="search" placeholder="Course code or title…" value={courseSearch} onChange={(event) => setCourseSearch(event.target.value)} /></label><label className="it-field">Course<select required value={props.selectedCourseId} onChange={(event) => props.onCourseChange(event.target.value ? Number(event.target.value) : '')}><option value="">Choose a course</option>{filteredCourses.map((course) => <option key={course.id} value={course.id}>{course.code} · {course.full_name}</option>)}</select></label><p className="it-note m-0">Demand starts from the catalogue. Switching courses resets demand and faculty choices.</p></div>}
        <div><h4 className="ca-group-title">Weekly demand &amp; instructors</h4><p className="it-description">Each slot is one teaching period. Set unused components to zero.</p></div>
        <div className="ca-components">{components.map((component) => {
          const slotLabel = code ? `${code} ${component.kind} slots` : `${component.name === 'Practical' ? 'Lab' : component.name} slots`;
          const facultyLabel = code ? `${code} faculty ${component.kind === 'lab' ? 'lab lead' : `for ${component.kind === 'lecture' ? 'lectures' : 'tutorials'}`}` : `${component.kind === 'lab' ? 'Lab lead' : `${component.name} faculty`} for new course`;
           return <section key={component.kind} className="ca-component"><h5><span className="ca-component-symbol">{component.symbol}</span>{component.name}</h5><label className="it-field">Weekly slots<input aria-label={slotLabel} type="number" min={0} max={48} step={1} required value={draft[component.slots]} onChange={(event) => onChange({ [component.slots]: Math.max(0, Number(event.target.value) || 0) })} /></label><SearchableFacultySelect label={facultyLabel} faculty={props.faculty} value={draft[component.faculty]} onChange={(id) => onChange({ [component.faculty]: id })} />{draft[component.slots] === 0 && <p className="it-note m-0">No weekly demand for this component.</p>}</section>;
        })}</div>
        {hasLab && <details className="ca-lab-settings"><summary>Lab grouping &amp; co-instructors<span className="it-badge">{draft.lab_co_faculty_ids?.length || 0} co-instructors</span></summary><div className="ca-lab-body"><label className="it-field">Consecutive lab periods<select aria-label={code ? `${code} consecutive lab periods` : 'Consecutive lab periods for new course'} value={draft.lab_consecutive_override ?? ''} onChange={(event) => onChange({ lab_consecutive_override: event.target.value ? Number(event.target.value) : null })}><option value="">Course default</option>{[1, 2].map((period) => <option key={period} value={period}>{period} {period === 1 ? 'period' : 'periods'}</option>)}</select></label><FacultyTeamPicker label={code ? `${code} lab co-instructors` : 'Lab co-instructors for new course'} faculty={props.faculty} value={draft.lab_co_faculty_ids || []} onChange={(ids) => onChange({ lab_co_faculty_ids: ids })} /></div></details>}
      </fieldset>
      <div className={`ca-editor-total ${exceeds ? 'ca-editor-total-warning' : ''}`}><div><strong>{demand} slots for this course</strong><p>Section demand after this save: {proposed} / {props.weeklyQuota} slots.</p></div>{blocked && <p>Reduce demand before saving. Added demand above the section limit is blocked.</p>}{exceeds && !blocked && <p>This section is already above quota. Existing demand can be retained or reduced while its faculty links are corrected.</p>}</div>
    </div><footer className="it-dialog-foot ca-editor-foot">{assignment && <button type="button" disabled={busy} onClick={props.onRemove} aria-label={`Remove ${code} assignment`} className="it-button it-button-quiet it-button-danger"><Trash2 aria-hidden="true" />Remove course</button>}<div className="it-actions"><button type="button" disabled={busy} onClick={onClose} className="it-button">Cancel</button><button type="submit" disabled={busy || blocked || (!assignment && props.selectedCourseId === '')} className="it-button it-button-primary"><Save aria-hidden="true" />{busy ? 'Saving…' : assignment ? 'Save assignment' : 'Add course to section'}</button></div></footer></form>
  </div></div>;
}
