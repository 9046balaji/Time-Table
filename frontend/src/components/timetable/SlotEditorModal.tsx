'use client';

import React, { useState, useEffect, useMemo } from 'react';
import {
  X,
  CheckCircle2,
  Calendar,
  Clock,
  Building2,
  GraduationCap,
  BookOpen,
  Users,
  Trash2,
  Save,
  Loader2,
  ShieldAlert,
} from 'lucide-react';
import { SlotEntry } from './TimetableGrid';
import { Faculty, Room, Subject, Section } from '@/lib/types';
import { useFocusTrap } from '@/hooks/useFocusTrap';

export interface SlotEditorCalendarCoordinate {
  day: string;
  period: number;
  start_time: string;
  end_time: string;
  is_blocked?: boolean;
}

export type SlotEditorCalendarState = 'loading' | 'verified' | 'unavailable';

interface SlotEditorModalProps {
  isOpen: boolean;
  onClose: () => void;
  slot: SlotEntry | null;
  /** Active tenant-owned version; omitted versions cannot be edited. */
  versionId?: number;
  /** Teaching and blocked coordinates from the selected version snapshot and shift. */
  calendarCoordinates?: SlotEditorCalendarCoordinate[];
  calendarState?: SlotEditorCalendarState;
  calendarShiftCode?: string;
  calendarAcademicYearId?: number;
  sectionsList?: (Section | string)[];
  facultyList?: Faculty[];
  roomList?: Room[];
  subjectList?: Subject[];
  cohortAllSlots?: any[];
  onSaveSlot: (updatedData: any) => Promise<void> | void;
  onDeleteSlot?: (entryId: string) => Promise<void> | void;
}

function normalizeCode(value: unknown): string {
  return String(value ?? '').trim().toUpperCase();
}

function formatClock(value: string): string {
  return value.slice(0, 5);
}

function clockSeconds(value: unknown): number | undefined {
  if (typeof value !== 'string' || !/^\d{2}:\d{2}(?::\d{2})?$/.test(value)) return undefined;
  const [hours, minutes, seconds = 0] = value.split(':').map(Number);
  if (hours > 23 || minutes > 59 || seconds > 59) return undefined;
  return hours * 3600 + minutes * 60 + seconds;
}

export const SlotEditorModal: React.FC<SlotEditorModalProps> = ({
  isOpen,
  onClose,
  slot,
  versionId,
  calendarCoordinates = [],
  calendarState = 'unavailable',
  calendarShiftCode,
  calendarAcademicYearId,
  sectionsList = [],
  facultyList = [],
  roomList = [],
  subjectList = [],
  cohortAllSlots = [],
  onSaveSlot,
  onDeleteSlot,
}) => {
  const [day, setDay] = useState<string>('');
  const [period, setPeriod] = useState<number | ''>('');
  const [sectionName, setSectionName] = useState<string>('');
  const [subjectCode, setSubjectCode] = useState<string>('');
  const [subjectType, setSubjectType] = useState<string>('');
  const [roomCode, setRoomCode] = useState<string>('');
  const [selectedFacultyNames, setSelectedFacultyNames] = useState<string[]>([]);

  const [saving, setSaving] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [facultyFilter, setFacultyFilter] = useState('');

  const sectionOptions = useMemo(() => {
    const names = sectionsList
      .map((section) => (typeof section === 'string' ? section : section.name))
      .map((name) => String(name || '').trim())
      .filter(Boolean);
    const nameCounts = new Map<string, number>();
    names.forEach((name) => nameCounts.set(name, (nameCounts.get(name) || 0) + 1));
    return names.map((name) => ({ name, ambiguous: (nameCounts.get(name) || 0) > 1 }));
  }, [sectionsList]);
  const selectedSectionIsValid = sectionOptions.filter((option) => option.name === sectionName && !option.ambiguous).length === 1;
  const selectedSectionRecord = sectionsList.find((section) =>
    typeof section !== 'string' && String(section.name || '').trim() === sectionName,
  );
  const selectedSectionShift = normalizeCode(
    (selectedSectionRecord as (Section & { shift_code?: string }) | undefined)?.shift_code,
  );
  const selectedSectionAcademicYearId = Number(
    (selectedSectionRecord as (Section & { academic_year_id?: number }) | undefined)?.academic_year_id,
  );
  const normalizedCalendarShift = normalizeCode(calendarShiftCode);
  const shiftMatches = Boolean(selectedSectionShift && normalizedCalendarShift && selectedSectionShift === normalizedCalendarShift);
  const academicYearMatches = Boolean(
    Number.isInteger(calendarAcademicYearId)
    && Number(calendarAcademicYearId) > 0
    && Number.isInteger(selectedSectionAcademicYearId)
    && selectedSectionAcademicYearId === Number(calendarAcademicYearId),
  );
  const activeCoordinates = useMemo(() => {
    const usableCoordinates = calendarCoordinates
      .filter((coordinate) => coordinate && coordinate.is_blocked !== true)
      .map((coordinate) => ({
        ...coordinate,
        // Preserve configured day identifiers verbatim after normalization; they
        // are not guaranteed to be three-letter weekday abbreviations.
        day: normalizeCode(coordinate.day),
        period: Number(coordinate.period),
      }))
      .filter((coordinate) => {
        const start = clockSeconds(coordinate.start_time);
        const end = clockSeconds(coordinate.end_time);
        return Boolean(
          coordinate.day
          && Number.isInteger(coordinate.period)
          && coordinate.period > 0
          && start !== undefined
          && end !== undefined
          && end > start,
        );
      });
    const coordinateCounts = new Map<string, number>();
    usableCoordinates.forEach((coordinate) => {
      const key = `${coordinate.day}:${coordinate.period}`;
      coordinateCounts.set(key, (coordinateCounts.get(key) || 0) + 1);
    });
    // A duplicated day/period cannot identify one canonical calendar interval.
    return usableCoordinates.filter((coordinate) => coordinateCounts.get(`${coordinate.day}:${coordinate.period}`) === 1);
  }, [calendarCoordinates]);
  const availableDays = useMemo(() => [...new Set(activeCoordinates.map((coordinate) => coordinate.day))].sort(), [activeCoordinates]);
  const availablePeriods = useMemo(() => {
    const periods = new Map<number, SlotEditorCalendarCoordinate>();
    activeCoordinates
      .filter((coordinate) => coordinate.day === day)
      .forEach((coordinate) => periods.set(coordinate.period, coordinate));
    return [...periods.entries()]
      .sort(([left], [right]) => left - right)
      .map(([value, coordinate]) => ({
        value,
        label: `Period ${value} (${formatClock(coordinate.start_time)}–${formatClock(coordinate.end_time)})`,
      }));
  }, [activeCoordinates, day]);
  const coordinateIsValid = period !== '' && availablePeriods.some((option) => option.value === period);
  const selectedCoordinate = period === '' ? undefined : activeCoordinates.find((coordinate) => coordinate.day === day && coordinate.period === period);
  const nextCoordinate = period === '' ? undefined : activeCoordinates.find((coordinate) => coordinate.day === day && coordinate.period === period + 1);
  const practicalSpanIsValid = subjectType !== 'P'
    || Boolean(
      selectedCoordinate
      && nextCoordinate
      && clockSeconds(selectedCoordinate.end_time) === clockSeconds(nextCoordinate.start_time),
    );
  const selectedSubjectIsValid = subjectList.some((subject) => normalizeCode(subject.code) === normalizeCode(subjectCode));
  const selectedRoomIsValid = roomList.some((room) => normalizeCode(room.code || room.id) === normalizeCode(roomCode));
  const selectedSubjectTypeIsValid = ['L', 'P', 'T', 'LIBRARY'].includes(subjectType);
  const requiredConfigurationIsValid = Boolean(
    Number.isInteger(versionId) && Number(versionId) > 0
    && calendarState === 'verified'
    && shiftMatches
    && academicYearMatches
    && availableDays.includes(day)
    && coordinateIsValid
    && selectedSectionIsValid
    && selectedSubjectIsValid
    && selectedRoomIsValid
    && selectedSubjectTypeIsValid
    && practicalSpanIsValid,
  );

  const modalRef = useFocusTrap<HTMLDivElement>({
    isOpen,
    onClose,
  });

  // Initialize form when slot opens
  useEffect(() => {
    if (!isOpen) return;
    if (slot) {
      setDay(String(slot.day || '').trim().toUpperCase());
      setPeriod(Number.isInteger(Number(slot.period)) && Number(slot.period) > 0 ? Number(slot.period) : '');
      setSectionName(String(slot.sectionName || '').trim());
      const baseSubjCode = String(slot.subjectCode || '').replace(/\s*\((P|T|T&P)\)\s*$/i, '').trim();
      setSubjectCode(baseSubjCode);
      setSubjectType(String(slot.subjectType || '').trim().toUpperCase());
      setRoomCode(String(slot.roomCode || '').trim());

      const facs: string[] =
        Array.isArray(slot.facultyNames) && slot.facultyNames.length > 0
          ? slot.facultyNames
          : slot.facultyName
          ? [slot.facultyName]
          : [];
      setSelectedFacultyNames(facs);
    } else {
      // A new slot has no institution-owned values until the user selects them.
      setDay('');
      setPeriod('');
      setSectionName('');
      setSubjectCode('');
      setSubjectType('');
      setRoomCode('');
      setSelectedFacultyNames([]);
    }
  }, [isOpen, slot]);

  useEffect(() => {
    if (calendarState !== 'verified') return;
    if (!availableDays.includes(day)) {
      setDay('');
      setPeriod('');
    }
  }, [availableDays, calendarState, day]);

  useEffect(() => {
    if (calendarState !== 'verified') return;
    if (period !== '' && !availablePeriods.some((option) => option.value === period)) {
      setPeriod('');
    }
  }, [availablePeriods, calendarState, period]);

  // Real-Time Local Conflict Detection
  const currentEntryId = slot?.id;
  const clashDiagnosis = (() => {
    if (!cohortAllSlots || cohortAllSlots.length === 0) {
      return { hasClash: false, message: 'No conflicts detected.' };
    }

    const tDay = day.trim().toUpperCase();
    const tPeriod = Number(period);

    // 1. Room Clash Check (HC-01)
    const normTargetRoom = roomCode.replace(/[\s-]/g, '').toUpperCase();
    if (normTargetRoom && !['', 'LIBRARY', 'BREAK', 'LUNCH', 'VIRTUALLIBRARY'].includes(normTargetRoom)) {
      const roomConflict = cohortAllSlots.find((s: any) => {
        const sId = String(s.id || '');
        if (currentEntryId && sId === String(currentEntryId)) return false;
        const sRoom = String(s.room || s.room_code || '').replace(/[\s-]/g, '').toUpperCase();
        const sDay = String(s.day || '').trim().toUpperCase();
        const sPeriod = Number(s.period);
        return sRoom === normTargetRoom && sDay === tDay && sPeriod === tPeriod;
      });

      if (roomConflict) {
        const secConf = roomConflict.section || roomConflict.section_name || 'Another Section';
        const subjConf = roomConflict.subject || roomConflict.subject_code || 'Subject';
        return {
          hasClash: true,
          type: 'ROOM',
          message: `Room Conflict (HC-01): Venue ${roomCode} is ALREADY assigned to ${secConf} (${subjConf}) on ${tDay} Period ${tPeriod}!`,
        };
      }
    }

    // 2. Faculty Double-Booking Check (HC-02)
    for (const facName of selectedFacultyNames) {
      if (!facName || facName === 'undefined') continue;
      const cleanFac = facName.replace(/^(Dr|Mr|Ms|Prof)\.?\s*/i, '').trim().toLowerCase();

      const facConflict = cohortAllSlots.find((s: any) => {
        const sId = String(s.id || '');
        if (currentEntryId && sId === String(currentEntryId)) return false;
        const sDay = String(s.day || '').trim().toUpperCase();
        const sPeriod = Number(s.period);
        if (sDay !== tDay || sPeriod !== tPeriod) return false;

        const sFacs = Array.isArray(s.faculty)
          ? s.faculty.map((f: any) => String(f).toLowerCase())
          : [String(s.faculty || '').toLowerCase()];
        return sFacs.some((f: string) => f.includes(cleanFac) || cleanFac.includes(f));
      });

      if (facConflict) {
        const secConf = facConflict.section || facConflict.section_name || 'Another Section';
        const rmConf = facConflict.room || facConflict.room_code || 'another room';
        return {
          hasClash: true,
          type: 'FACULTY',
          message: `Faculty Conflict (HC-02): ${facName} is ALREADY teaching ${secConf} in Room ${rmConf} on ${tDay} Period ${tPeriod}!`,
        };
      }
    }

    // 3. Section Double-Booking Check (HC-03)
    const sectionConflict = cohortAllSlots.find((s: any) => {
      const sId = String(s.id || '');
      if (currentEntryId && sId === String(currentEntryId)) return false;
      const sSec = String(s.section || s.section_name || '').trim().toUpperCase();
      const sDay = String(s.day || '').trim().toUpperCase();
      const sPeriod = Number(s.period);
      return sSec === sectionName.trim().toUpperCase() && sDay === tDay && sPeriod === tPeriod;
    });

    if (sectionConflict) {
      const subjConf = sectionConflict.subject || sectionConflict.subject_code || 'Subject';
      return {
        hasClash: true,
        type: 'SECTION',
        message: `Section Conflict (HC-03): Section ${sectionName} ALREADY has ${subjConf} scheduled on ${tDay} Period ${tPeriod}!`,
      };
    }

    return {
      hasClash: false,
      message: 'Assignment Verified — Zero room, faculty, or section clashes.',
    };
  })();

  if (!isOpen) return null;

  const handleSave = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!requiredConfigurationIsValid) return;
    setSaving(true);
    try {
      const cleanBaseCode = subjectCode.replace(/\s*\((P|T|T&P)\)\s*$/i, '').trim();
      const formattedCode =
        subjectType === 'P'
          ? `${cleanBaseCode}(P)`
          : subjectType === 'T'
          ? `${cleanBaseCode}(T)`
          : cleanBaseCode;
      const payload = {
        version_id: versionId,
        entry_id: slot?.id,
        section_name: sectionName,
        subject_code: formattedCode,
        subject_type: subjectType,
        room_code: roomCode,
        day: day,
        period: Number(period),
        faculty_names: selectedFacultyNames,
      };
      await onSaveSlot(payload);
      onClose();
    } catch (err) {
      console.error(err);
    } finally {
      setSaving(false);
    }
  };

  const handleDelete = async () => {
    if (!slot?.id || !confirm('Are you sure you want to clear this timetable slot assignment?')) return;
    setDeleting(true);
    try {
      if (onDeleteSlot) await onDeleteSlot(slot.id);
      onClose();
    } catch (err) {
      console.error(err);
    } finally {
      setDeleting(false);
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-slate-950/70 backdrop-blur-sm animate-in fade-in duration-200"
      role="dialog"
      aria-modal="true"
      aria-labelledby="slot-editor-title"
    >
      <div
        ref={modalRef}
        className="bg-card border border-border rounded-3xl shadow-2xl w-full max-w-2xl overflow-hidden flex flex-col max-h-[90vh]"
      >
        {/* Modal Header */}
        <div className="px-6 py-4 bg-surface border-b border-border flex items-center justify-between">
          <div className="flex items-center gap-3">
            <div className="p-2.5 bg-blue-50 dark:bg-blue-950/80 text-blue-600 dark:text-blue-400 rounded-2xl border border-blue-200 dark:border-blue-800">
              <Calendar className="w-5 h-5" />
            </div>
            <div>
              <h2 id="slot-editor-title" className="text-base font-extrabold text-slate-900 dark:text-white">
                Interactive Timetable Slot Editor
              </h2>
              <p className="text-xs text-slate-500 dark:text-slate-400">
                Modify Subject, Room, Instructors, and Schedule Coordinates in Real Time
              </p>
            </div>
          </div>

          <button
            onClick={onClose}
            aria-label="Close slot editor"
            className="p-2 text-slate-400 hover:text-slate-600 dark:hover:text-white rounded-xl hover:bg-slate-100 dark:hover:bg-slate-800 transition-colors cursor-pointer"
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Real-Time Conflict Inspection Banner */}
        <div
          className={`px-6 py-3 border-b text-xs font-bold flex items-center gap-2.5 ${
            clashDiagnosis.hasClash
              ? 'bg-rose-50 dark:bg-rose-950/80 border-rose-200 dark:border-rose-800 text-rose-700 dark:text-rose-300'
              : 'bg-emerald-50 dark:bg-emerald-950/80 border-emerald-200 dark:border-emerald-800 text-emerald-800 dark:text-emerald-300'
          }`}
        >
          {clashDiagnosis.hasClash ? (
            <ShieldAlert className="w-4 h-4 text-rose-500 shrink-0" />
          ) : (
            <CheckCircle2 className="w-4 h-4 text-emerald-500 shrink-0" />
          )}
          <span>{clashDiagnosis.message}</span>
        </div>

        {/* Form Body */}
        <form onSubmit={handleSave} className="p-6 space-y-5 overflow-y-auto flex-1">
          {calendarState === 'loading' && (
            <p role="status" className="rounded-xl border border-border bg-muted/40 px-3 py-2 text-xs text-muted-foreground">
              Loading the selected timetable version’s calendar…
            </p>
          )}
          {calendarState === 'unavailable' && (
            <p role="alert" className="rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-100">
              A verified calendar for this timetable version and section shift is required before a slot can be assigned.
            </p>
          )}
          {calendarState === 'verified' && selectedSectionIsValid && !shiftMatches && (
            <p role="alert" className="rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-100">
              The selected section has no matching shift calendar loaded. Choose a section in the active calendar scope or load its version-bound calendar.
            </p>
          )}
          {calendarState === 'verified' && selectedSectionIsValid && shiftMatches && !academicYearMatches && (
            <p role="alert" className="rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-100">
              The selected section belongs to a different or unverified academic period than this timetable version.
            </p>
          )}
          {calendarState === 'verified' && shiftMatches && availableDays.length === 0 && (
            <p role="alert" className="rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-100">
              This shift calendar has no teaching coordinates available for slot assignment.
            </p>
          )}
          {(!versionId || versionId < 1) && (
            <p role="alert" className="rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-100">
              Select a tenant-owned timetable version before editing a slot.
            </p>
          )}

          {/* Day & Period Selectors */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor="slot-day" className="block text-xs font-bold text-slate-700 dark:text-slate-300 mb-1 flex items-center gap-1.5">
                <Calendar className="w-3.5 h-3.5 text-blue-500" /> Academic Day
              </label>
              <select
                id="slot-day"
                value={availableDays.includes(day) ? day : ''}
                onChange={(e) => {
                  setDay(e.target.value);
                  setPeriod('');
                }}
                disabled={calendarState !== 'verified' || !shiftMatches || availableDays.length === 0}
                className="w-full bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-bold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500 cursor-pointer"
              >
                <option value="" disabled>Select a configured day</option>
                {availableDays.map((calendarDay) => (
                  <option key={calendarDay} value={calendarDay}>{calendarDay}</option>
                ))}
              </select>
            </div>

            <div>
              <label htmlFor="slot-period" className="block text-xs font-bold text-slate-700 dark:text-slate-300 mb-1 flex items-center gap-1.5">
                <Clock className="w-3.5 h-3.5 text-purple-500" /> Period Slot
              </label>
              <select
                id="slot-period"
                value={coordinateIsValid ? period : ''}
                onChange={(e) => setPeriod(e.target.value ? Number(e.target.value) : '')}
                disabled={calendarState !== 'verified' || !shiftMatches || availablePeriods.length === 0}
                className="w-full bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-bold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500 cursor-pointer"
              >
                <option value="" disabled>Select a configured period</option>
                {availablePeriods.map((option) => (
                  <option key={option.value} value={option.value}>{option.label}</option>
                ))}
              </select>
            </div>
          </div>

          {/* Section & Subject Selectors */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor="slot-section" className="block text-xs font-bold text-slate-700 dark:text-slate-300 mb-1 flex items-center gap-1.5">
                <Users className="w-3.5 h-3.5 text-amber-500" /> Target Section
              </label>
              <select
                id="slot-section"
                value={sectionName}
                onChange={(e) => setSectionName(e.target.value)}
                className="w-full bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-bold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500 cursor-pointer"
              >
                <option value="" disabled>
                  {sectionOptions.length ? 'Select a section' : 'No active sections available'}
                </option>
                {sectionOptions.map(({ name, ambiguous }, idx) => {
                  const section = sectionsList.find((item) => typeof item !== 'string' && String(item.name || '').trim() === name);
                  const sectionShift = normalizeCode((section as (Section & { shift_code?: string }) | undefined)?.shift_code);
                  const sectionYearId = Number((section as (Section & { academic_year_id?: number }) | undefined)?.academic_year_id);
                  const calendarShiftIsDifferent = Boolean(calendarShiftCode && sectionShift && sectionShift !== normalizedCalendarShift);
                  const calendarYearIsDifferent = Boolean(calendarAcademicYearId && Number.isInteger(sectionYearId) && sectionYearId !== calendarAcademicYearId);
                  return (
                    <option key={`${name}-${idx}`} value={name} disabled={ambiguous || calendarShiftIsDifferent || calendarYearIsDifferent}>
                      {ambiguous ? `${name} — duplicate name; selection unavailable` : calendarShiftIsDifferent ? `${name} — different shift calendar` : calendarYearIsDifferent ? `${name} — different academic period` : name}
                    </option>
                  );
                })}
              </select>
              {!selectedSectionIsValid && sectionName && sectionOptions.some((option) => option.name === sectionName && option.ambiguous) && (
                <p role="alert" className="mt-1 text-xs text-amber-700 dark:text-amber-300">
                  This section name is shared by multiple records. The current timetable action accepts names only, so it cannot safely identify the intended section.
                </p>
              )}
              {!sectionOptions.length && (
                <p role="status" className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                  Load active sections before assigning this slot.
                </p>
              )}
              {sectionName && !selectedSectionShift && (
                <p role="alert" className="mt-1 text-xs text-amber-700 dark:text-amber-300">
                  This section has no configured shift profile, so its version calendar cannot be verified.
                </p>
              )}
            </div>

            <div>
              <label htmlFor="slot-subject" className="block text-xs font-bold text-slate-700 dark:text-slate-300 mb-1 flex items-center gap-1.5">
                <BookOpen className="w-3.5 h-3.5 text-emerald-500" /> Course Subject
              </label>
              <select
                id="slot-subject"
                value={subjectCode}
                onChange={(e) => setSubjectCode(e.target.value)}
                className="w-full bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-bold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500 cursor-pointer"
              >
                <option value="" disabled>{subjectList.length ? 'Select a configured subject' : 'No configured subjects available'}</option>
                {subjectCode && !selectedSubjectIsValid && (
                  <option value={subjectCode} disabled>{subjectCode} — not active in this institution</option>
                )}
                {subjectList.map((sub) => (
                  <option key={sub.id} value={sub.code}>{sub.code} - {sub.full_name}</option>
                ))}
              </select>
              {subjectList.length === 0 && (
                <p role="status" className="mt-1 text-xs text-slate-500 dark:text-slate-400">Load configured subjects before assigning a slot.</p>
              )}
            </div>
          </div>
          {subjectType === 'P' && selectedCoordinate && !practicalSpanIsValid && (
            <p role="alert" className="rounded-xl border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-950 dark:border-amber-900/60 dark:bg-amber-950/30 dark:text-amber-100">
              This practical slot requires the next configured teaching period to be adjacent with no break or blocked interval between periods.
            </p>
          )}

          {/* Room Venue & Subject Type */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
            <div>
              <label htmlFor="slot-room" className="block text-xs font-bold text-slate-700 dark:text-slate-300 mb-1 flex items-center gap-1.5">
                <Building2 className="w-3.5 h-3.5 text-indigo-500" /> Room / Venue
              </label>
              <select
                id="slot-room"
                value={roomCode}
                onChange={(e) => setRoomCode(e.target.value)}
                className="w-full bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-bold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500 cursor-pointer"
              >
                <option value="" disabled>{roomList.length ? 'Select a configured room' : 'No configured rooms available'}</option>
                {roomCode && !selectedRoomIsValid && (
                  <option value={roomCode} disabled>{roomCode} — not active in this institution</option>
                )}
                {roomList.map((rm) => (
                  <option key={rm.id || rm.code} value={rm.code || rm.id}>
                    {rm.code || rm.id} ({rm.room_type || rm.type || 'type not recorded'}) - Cap: {rm.capacity ?? 'not recorded'}
                  </option>
                ))}
              </select>
              {roomList.length === 0 && (
                <p role="status" className="mt-1 text-xs text-slate-500 dark:text-slate-400">Load configured rooms before assigning a slot.</p>
              )}
            </div>

            <div>
              <label htmlFor="slot-type" className="block text-xs font-bold text-slate-700 dark:text-slate-300 mb-1">
                Subject Type &amp; Slot Span
              </label>
              <select
                id="slot-type"
                value={subjectType}
                onChange={(e) => setSubjectType(e.target.value)}
                className="w-full bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-xl px-3 py-2 text-xs font-bold text-slate-900 dark:text-white focus:outline-none focus:ring-2 focus:ring-blue-500 cursor-pointer"
              >
                <option value="" disabled>Select a slot type</option>
                <option value="L">Lecture (1 Period)</option>
                <option value="P">Practical Lab (2 Consecutive Periods)</option>
                <option value="T">Tutorial (1 Period)</option>
                <option value="LIBRARY">Library / Self Learning</option>
              </select>
            </div>
          </div>

          {/* Faculty Instructors Multi-Select */}
          <div>
            <div className="flex items-center justify-between gap-2 mb-1">
              <label htmlFor="slot-faculty-filter" className="block text-xs font-bold text-slate-700 dark:text-slate-300 flex items-center gap-1.5">
                <GraduationCap className="w-3.5 h-3.5 text-teal-500" /> Assigned Faculty Instructor(s)
              </label>
              <input
                id="slot-faculty-filter"
                type="text"
                value={facultyFilter}
                onChange={(e) => setFacultyFilter(e.target.value)}
                placeholder="Filter faculty..."
                className="px-2.5 py-1 text-[11px] bg-slate-50 dark:bg-slate-800 border border-slate-300 dark:border-slate-700 rounded-lg text-slate-900 dark:text-white focus:outline-none focus:ring-1 focus:ring-blue-500 w-40"
              />
            </div>
            <div className="bg-slate-50 dark:bg-slate-800/60 border border-slate-300 dark:border-slate-700 rounded-xl p-3 max-h-36 overflow-y-auto space-y-1.5">
              {facultyList.length > 0 ? (
                facultyList
                  .filter((fac) => !facultyFilter.trim() || fac.name.toLowerCase().includes(facultyFilter.toLowerCase()) || (fac.designation || '').toLowerCase().includes(facultyFilter.toLowerCase()))
                  .map((fac) => {
                  const isChecked = selectedFacultyNames.some(
                    (fn) =>
                      fn.toLowerCase().includes(fac.name.toLowerCase()) ||
                      fac.name.toLowerCase().includes(fn.toLowerCase())
                  );
                  return (
                    <label
                      key={fac.id}
                      className="flex items-center gap-2 text-xs font-semibold text-slate-800 dark:text-slate-200 cursor-pointer hover:bg-slate-100 dark:hover:bg-slate-800 p-1.5 rounded-lg"
                    >
                      <input
                        type="checkbox"
                        checked={isChecked}
                        onChange={(e) => {
                          if (e.target.checked) {
                            setSelectedFacultyNames((prev) => [...prev, fac.name]);
                          } else {
                            setSelectedFacultyNames((prev) =>
                              prev.filter(
                                (fn) =>
                                  !fn.toLowerCase().includes(fac.name.toLowerCase()) &&
                                  !fac.name.toLowerCase().includes(fn.toLowerCase())
                              )
                            );
                          }
                        }}
                        className="rounded border-slate-300 text-blue-600 focus:ring-blue-500"
                      />
                      <span>{fac.name}</span>
                      <span className="text-[10px] text-slate-500 dark:text-slate-400">({fac.designation})</span>
                    </label>
                  );
                })
              ) : (
                <div className="text-xs text-slate-500 italic">No faculty records loaded.</div>
              )}
            </div>
          </div>

          {/* Modal Footer Controls */}
          <div className="pt-4 border-t border-border flex items-center justify-between gap-3">
            {slot?.id ? (
              <button
                type="button"
                onClick={handleDelete}
                disabled={deleting}
                className="inline-flex items-center gap-1.5 px-3 py-2 bg-rose-50 dark:bg-rose-950/60 text-rose-600 dark:text-rose-400 border border-rose-200 dark:border-rose-800 rounded-xl text-xs font-bold hover:bg-rose-100 dark:hover:bg-rose-900/40 transition-colors cursor-pointer"
              >
                {deleting ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Trash2 className="w-3.5 h-3.5" />}
                Clear Slot
              </button>
            ) : (
              <div />
            )}

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={onClose}
                className="px-4 py-2 bg-slate-100 dark:bg-slate-800 text-slate-700 dark:text-slate-300 rounded-xl text-xs font-bold hover:bg-slate-200 dark:hover:bg-slate-700 transition-colors cursor-pointer"
              >
                Cancel
              </button>

              <button
                type="submit"
                disabled={saving || !requiredConfigurationIsValid}
                className="inline-flex items-center gap-1.5 px-5 py-2 bg-blue-600 hover:bg-blue-700 text-white rounded-xl text-xs font-bold transition-all shadow-xs cursor-pointer disabled:opacity-50"
              >
                {saving ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : <Save className="w-3.5 h-3.5" />}
                Save &amp; Apply Slot
              </button>
            </div>
          </div>
        </form>
      </div>
    </div>
  );
};
