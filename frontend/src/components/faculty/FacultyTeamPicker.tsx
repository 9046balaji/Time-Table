'use client';

import React, { useState } from 'react';
import { Faculty } from '@/lib/types';

export function FacultyTeamPicker({ faculty, value, onChange, label }: { faculty: Faculty[]; value: number[]; onChange: (ids: number[]) => void; label: string }) {
  const [query, setQuery] = useState('');
  const visible = faculty.filter((person) => `${person.name} ${person.employee_id || ''}`.toLowerCase().includes(query.toLowerCase()));
  return <fieldset className="rounded-lg border border-slate-200 p-3 dark:border-slate-700"><legend className="px-1 text-sm font-semibold text-slate-700 dark:text-slate-200">{label}</legend>
    <label className="block text-xs text-slate-600 dark:text-slate-300">Search instructors<input type="search" value={query} onChange={(event) => setQuery(event.target.value)} className="mt-1 min-h-10 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm dark:border-slate-700 dark:bg-slate-900" /></label>
    <p className="my-2 text-xs text-slate-600 dark:text-slate-300">{value.length} selected{value.length ? ` · ${faculty.filter((person) => value.includes(person.id)).map((person) => person.name).join(', ')}` : ''}</p>
    <div className="max-h-40 overflow-y-auto">{visible.map((person) => <label key={person.id} className="flex min-h-10 items-center gap-2 rounded px-1 text-sm text-slate-700 hover:bg-slate-50 dark:text-slate-200 dark:hover:bg-slate-800"><input type="checkbox" checked={value.includes(person.id)} onChange={(event) => onChange(event.target.checked ? [...value, person.id] : value.filter((id) => id !== person.id))} className="h-4 w-4" />{person.name}</label>)}{visible.length === 0 && <p className="py-2 text-sm text-slate-500">No matching instructors.</p>}</div>
  </fieldset>;
}
