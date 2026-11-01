'use client';

import { useState, useEffect, useCallback } from 'react';
import { timetableApi } from '@/lib/api';
import { SlotEntry } from '@/components/timetable/TimetableGrid';

export function useTimetable(versionId: number = 0, sectionName: string = '') {
  const [entries, setEntries] = useState<SlotEntry[]>([]);
  const [isLoading, setIsLoading] = useState<boolean>(false);
  const [error, setError] = useState<string | null>(null);

  const fetchTimetable = useCallback(async () => {
    // Don't fetch until both versionId and sectionName are resolved from the DB
    if (!versionId || !sectionName) {
      setEntries([]);
      setIsLoading(false);
      return;
    }
    setIsLoading(true);
    setError(null);
    try {
      const res = await timetableApi.getTimetable(versionId, sectionName);
      const rawEntries = res.data?.entries || [];

      const mapped: SlotEntry[] = rawEntries.map((e: any) => ({
        id: String(e.id || `${sectionName}_${e.day}_${e.period}`),
        day: e.day,
        period: e.period,
        subjectCode: e.subjectCode || e.subject_code || e.raw_subject_text || e.subject || '',
        subjectName: e.subjectName || e.subject_name || e.name || e.subject || '',
        roomCode: e.room || e.raw_room_text || e.roomCode || '',
        facultyName: Array.isArray(e.faculty) ? e.faculty.join(', ') : (e.faculty || e.facultyName || ''),
        subjectType: e.entry_type || e.subjectType || 'L',
        hasClash: e.has_clash || false,
        clashReason: e.clash_reason,
      }));
      setEntries(mapped);
    } catch (err) {
      console.error('[useTimetable] fetch failed:', err);
      setError('Failed to load timetable from server.');
      setEntries([]);
    } finally {
      setIsLoading(false);
    }
  }, [versionId, sectionName]);

  useEffect(() => {
    fetchTimetable();
  }, [fetchTimetable]);

  return { entries, setEntries, isLoading, error, refreshTimetable: fetchTimetable };
}
