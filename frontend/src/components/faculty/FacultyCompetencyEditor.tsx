'use client';

import { useEffect, useMemo, useState } from 'react';
import { timetableApi } from '@/lib/api';
import type { Subject } from '@/lib/types';
import {
  facultyCompetencyApi,
  type FacultyCompetencyComponent,
  type FacultyCompetencyItem,
  type FacultyCompetencyRating,
} from '@/lib/facultyCompetencyApi';

type RatingValue = FacultyCompetencyRating | null;
type RatingMap = Record<string, RatingValue>;

const COMPONENTS: Array<{ id: FacultyCompetencyComponent; label: string }> = [
  { id: 'L', label: 'Lecture' },
  { id: 'T', label: 'Tutorial' },
  { id: 'P', label: 'Practical / Lab' },
];

const RATING_OPTIONS: Array<{ value: string; label: string }> = [
  { value: '', label: 'Not recorded (unknown)' },
  { value: '0', label: '0 · Rating level 0' },
  { value: '0.7', label: '0.7 · Rating level 0.7' },
  { value: '1', label: '1 · Rating level 1' },
];

function keyFor(subjectId: number, component: FacultyCompetencyComponent): string {
  return `${subjectId}:${component}`;
}

function toRatingMap(items: FacultyCompetencyItem[]): RatingMap {
  return Object.fromEntries(items.map((item) => [keyFor(item.subject_id, item.component), item.rating]));
}

function ratingFromSelect(value: string): RatingValue {
  if (value === '') return null;
  const parsed = Number(value);
  return parsed === 0 || parsed === 0.7 || parsed === 1 ? parsed : null;
}

function toPatchItems(ratings: RatingMap, keys: string[]): FacultyCompetencyItem[] {
  return keys.flatMap((key) => {
    const [subjectIdText, component] = key.split(':');
    const rating = ratings[key];
    if (rating === null || rating === undefined) return [];
    return [{
      subject_id: Number(subjectIdText),
      component: component as FacultyCompetencyComponent,
      rating,
    }];
  });
}

export interface FacultyCompetencyEditorProps {
  facultyId: number;
  className?: string;
}

/** Editable evidence ratings, intentionally separate from solver assignments. */
export function FacultyCompetencyEditor({ facultyId, className = '' }: FacultyCompetencyEditorProps) {
  const [subjects, setSubjects] = useState<Subject[]>([]);
  const [savedRatings, setSavedRatings] = useState<RatingMap>({});
  const [draftRatings, setDraftRatings] = useState<RatingMap>({});
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [saveState, setSaveState] = useState<'idle' | 'saving' | 'saved'>('idle');
  const [saveError, setSaveError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);

  useEffect(() => {
    let current = true;
    setLoading(true);
    setLoadError(null);
    Promise.all([timetableApi.getSubjects(), facultyCompetencyApi.list(facultyId)])
      .then(([subjectsResponse, competencyResponse]) => {
        if (!current) return;
        const loadedSubjects = Array.isArray(subjectsResponse.data)
          ? subjectsResponse.data
          : [];
        const loadedRatings = toRatingMap(competencyResponse.items || []);
        setSubjects([...loadedSubjects].sort((a, b) =>
          `${a.code} ${a.full_name}`.localeCompare(`${b.code} ${b.full_name}`),
        ));
        setSavedRatings(loadedRatings);
        setDraftRatings(loadedRatings);
      })
      .catch((error: unknown) => {
        if (!current) return;
        setLoadError(error instanceof Error ? error.message : 'Could not load competency settings.');
      })
      .finally(() => {
        if (current) setLoading(false);
      });
    return () => { current = false; };
  }, [facultyId, reloadToken]);

  const changedKeys = useMemo(() => {
    const keys = new Set([...Object.keys(savedRatings), ...Object.keys(draftRatings)]);
    return [...keys].filter((key) => (savedRatings[key] ?? null) !== (draftRatings[key] ?? null));
  }, [draftRatings, savedRatings]);

  const saveChanges = async () => {
    if (!changedKeys.length || saveState === 'saving') return;
    setSaveState('saving');
    setSaveError(null);
    try {
      const patchItems = toPatchItems(draftRatings, changedKeys);
      if (patchItems.length) await facultyCompetencyApi.patch(facultyId, patchItems);
      const removals = changedKeys.flatMap((key) => {
        if ((draftRatings[key] ?? null) !== null || savedRatings[key] === null || savedRatings[key] === undefined) return [];
        const [subjectIdText, component] = key.split(':');
        return [{ subjectId: Number(subjectIdText), component: component as FacultyCompetencyComponent }];
      });
      await Promise.all(removals.map(({ subjectId, component }) =>
        facultyCompetencyApi.remove(facultyId, subjectId, component),
      ));
      setSaveState('saved');
      setReloadToken((token) => token + 1);
    } catch (error) {
      setSaveState('idle');
      setSaveError(error instanceof Error ? error.message : 'Could not save competency settings.');
    }
  };

  if (loading) {
    return <div role="status" className="rounded-xl border border-slate-200 p-4 text-sm text-slate-600 dark:border-slate-700 dark:text-slate-300">Loading subject competency settings…</div>;
  }

  if (loadError) {
    return (
      <section className={`rounded-xl border border-rose-200 bg-rose-50 p-4 text-sm dark:border-rose-900 dark:bg-rose-950/30 ${className}`}>
        <p role="alert" className="text-rose-800 dark:text-rose-200">Could not load subject competency settings: {loadError}</p>
        <button type="button" onClick={() => setReloadToken((token) => token + 1)} className="mt-3 min-h-10 rounded-lg border border-rose-300 px-3 font-semibold text-rose-800 hover:bg-rose-100 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-rose-600 dark:border-rose-800 dark:text-rose-100 dark:hover:bg-rose-950">
          Retry loading
        </button>
      </section>
    );
  }

  return (
    <section aria-labelledby="faculty-competency-heading" className={`space-y-3 rounded-xl border border-slate-200 bg-white p-4 dark:border-slate-700 dark:bg-slate-900 ${className}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <h3 id="faculty-competency-heading" className="text-sm font-semibold text-slate-900 dark:text-white">Subject component competency</h3>
          <p className="mt-1 max-w-3xl text-xs leading-relaxed text-slate-600 dark:text-slate-300">
            Record ratings by subject and component. Their policy meaning is not configured yet, so they do not change assignments or solver eligibility.
          </p>
        </div>
        <button type="button" onClick={saveChanges} disabled={!changedKeys.length || saveState === 'saving'} className="min-h-10 rounded-lg bg-indigo-600 px-4 text-sm font-semibold text-white hover:bg-indigo-700 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-600 focus-visible:ring-offset-2 disabled:cursor-not-allowed disabled:opacity-50 motion-reduce:transition-none">
          {saveState === 'saving' ? 'Saving…' : 'Save competency ratings'}
        </button>
      </div>

      {saveError && <p role="alert" className="rounded-lg bg-rose-50 p-3 text-sm text-rose-800 dark:bg-rose-950/40 dark:text-rose-200">Save failed: {saveError}</p>}
      {saveState === 'saved' && <p role="status" className="rounded-lg bg-emerald-50 p-3 text-sm text-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200">Competency ratings saved.</p>}
      <div className="overflow-x-auto rounded-lg border border-slate-200 dark:border-slate-700">
        <table className="w-full min-w-[720px] border-collapse text-left text-sm">
          <caption className="sr-only">Faculty competency ratings by subject and teaching component</caption>
          <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-600 dark:bg-slate-800 dark:text-slate-300">
            <tr>
              <th scope="col" className="px-3 py-2.5">Subject</th>
              {COMPONENTS.map((component) => <th scope="col" key={component.id} className="px-3 py-2.5">{component.label}</th>)}
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-200 dark:divide-slate-700">
            {subjects.map((subject) => (
              <tr key={subject.id}>
                <th scope="row" className="px-3 py-3 font-medium text-slate-900 dark:text-white">
                  <span className="block">{subject.code}</span>
                  <span className="mt-0.5 block text-xs font-normal text-slate-600 dark:text-slate-300">{subject.full_name}</span>
                </th>
                {COMPONENTS.map((component) => {
                  const key = keyFor(subject.id, component.id);
                  const rating = draftRatings[key] ?? null;
                  return (
                    <td key={component.id} className="px-3 py-2.5">
                      <label className="sr-only" htmlFor={`competency-${facultyId}-${subject.id}-${component.id}`}>
                        {subject.code} {component.label} competency
                      </label>
                      <select
                        id={`competency-${facultyId}-${subject.id}-${component.id}`}
                        value={rating === null ? '' : String(rating)}
                        onChange={(event) => {
                          setSaveState('idle');
                          setSaveError(null);
                          setDraftRatings((current) => ({
                            ...current,
                            [key]: ratingFromSelect(event.target.value),
                          }));
                        }}
                        className="min-h-10 w-full rounded-lg border border-slate-300 bg-white px-2 text-xs text-slate-900 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-600 dark:border-slate-600 dark:bg-slate-950 dark:text-white"
                      >
                        {RATING_OPTIONS.map((option) => <option key={option.value || 'unknown'} value={option.value}>{option.label}</option>)}
                      </select>
                    </td>
                  );
                })}
              </tr>
            ))}
            {subjects.length === 0 && <tr><td colSpan={4} className="px-3 py-8 text-center text-sm text-slate-600 dark:text-slate-300">No subjects are configured yet.</td></tr>}
          </tbody>
        </table>
      </div>
      <p className="text-xs text-slate-500 dark:text-slate-400">“Not recorded” means the institution has no rating on file. It is not treated as a 0 rating.</p>
    </section>
  );
}
