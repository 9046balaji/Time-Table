'use client';

import React, { useState } from 'react';
import { X } from 'lucide-react';
import { Faculty } from '@/lib/types';

export function FacultyTeamPicker({ faculty, value, onChange, label }: { faculty: Faculty[]; value: number[]; onChange: (ids: number[]) => void; label: string }) {
  const [query, setQuery] = useState('');
  const visible = faculty.filter((person) => `${person.name} ${person.employee_id || ''}`.toLowerCase().includes(query.toLowerCase()));
  return <fieldset className="ca-team-picker"><legend>{label}</legend>
    <label className="it-field">Search instructors<input aria-label={`${label}: search instructors`} type="search" placeholder="Name or employee ID…" value={query} onChange={(event) => setQuery(event.target.value)} /></label>
    {value.length > 0 && <div className="ca-team-selected">{value.map((id) => <button type="button" key={id} className="it-button" aria-label={`Remove ${faculty.find((person) => person.id === id)?.name || `instructor ${id}`} from lab team`} onClick={() => onChange(value.filter((personId) => personId !== id))}>{faculty.find((person) => person.id === id)?.name || `Instructor #${id}`}<X size={14} aria-hidden="true" /></button>)}</div>}
    <p className="it-note">{value.length} co-instructors selected</p>
    <div className="ca-team-list">{visible.map((person) => <label key={person.id} className="it-checkbox"><input type="checkbox" checked={value.includes(person.id)} onChange={(event) => onChange(event.target.checked ? [...value, person.id] : value.filter((id) => id !== person.id))} />{person.name}</label>)}{visible.length === 0 && <p className="it-note">No matching instructors.</p>}</div>
  </fieldset>;
}
