'use client';

import React, { useState } from 'react';
import { Search, X } from 'lucide-react';
import { Faculty } from '@/lib/types';

export function FacultyTeamPicker({ faculty, value, onChange, label }: { faculty: Faculty[]; value: number[]; onChange: (ids: number[]) => void; label: string }) {
  const [query, setQuery] = useState('');
  const visible = faculty.filter((person) => `${person.name} ${person.employee_id || ''}`.toLowerCase().includes(query.toLowerCase()));
  return (
    <fieldset className="min-w-0 rounded-lg border border-[#e3e8ee] dark:border-[#23252a] bg-white dark:bg-[#0f1011] p-2.5 space-y-2">
      <legend className="sr-only">{label}</legend>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="w-3.5 h-3.5 pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-[#475569] dark:text-[#8a8f98]" aria-hidden="true" />
          <input
            aria-label={`${label}: search instructors`}
            type="search"
            placeholder="Filter co-instructors by name or ID…"
            value={query}
            onChange={(event) => setQuery(event.target.value)}
            className="!w-full !h-8 !min-h-0 !pl-8 !pr-2.5 !bg-[#f6f9fc] dark:!bg-[#141516] border border-[#e3e8ee] dark:border-[#23252a] rounded-md text-xs font-medium text-[#0d253d] dark:text-[#f7f8f8] placeholder:text-[#475569] dark:placeholder:text-[#8a8f98] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
          />
        </div>
        <span className="text-[11px] font-semibold text-[#475569] dark:text-[#8a8f98] tabular-nums whitespace-nowrap">
          {value.length} co-instructor{value.length === 1 ? '' : 's'} selected
        </span>
      </div>
      {value.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {value.map((id) => {
            const name = faculty.find((person) => person.id === id)?.name || `Instructor #${id}`;
            return (
              <button
                type="button"
                key={id}
                aria-label={`Remove ${name} from lab team`}
                onClick={() => onChange(value.filter((personId) => personId !== id))}
                className="inline-flex items-center gap-1 rounded-full border border-indigo-200 dark:border-indigo-800 bg-indigo-50/70 dark:bg-indigo-950/60 px-2 py-0.5 text-[11px] font-semibold text-[#0d253d] dark:text-indigo-200 hover:bg-indigo-100 dark:hover:bg-indigo-900/60 cursor-pointer focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[#533afd]"
              >
                <span className="truncate max-w-[180px]">{name}</span>
                <X size={12} aria-hidden="true" />
              </button>
            );
          })}
        </div>
      )}
      <div className="grid grid-cols-1 sm:grid-cols-2 md:grid-cols-3 gap-x-3 gap-y-1 max-h-[140px] overflow-y-auto pr-1 border-t border-[#e3e8ee] dark:border-[#23252a] pt-2">
        {visible.map((person) => {
          const checked = value.includes(person.id);
          return (
            <label
              key={person.id}
              className={`flex items-center gap-2 rounded-md px-1.5 py-1 text-xs cursor-pointer hover:bg-[#f6f9fc] dark:hover:bg-[#141516] min-w-0 ${checked ? 'font-semibold text-[#0d253d] dark:text-[#f7f8f8]' : 'text-[#475569] dark:text-[#a1a7b3]'}`}
            >
              <input
                type="checkbox"
                checked={checked}
                onChange={(event) => onChange(event.target.checked ? [...value, person.id] : value.filter((id) => id !== person.id))}
                className="!w-3.5 !h-3.5 shrink-0"
              />
              <span className="truncate" title={person.name}>{person.name}</span>
            </label>
          );
        })}
        {visible.length === 0 && <p className="text-xs text-[#475569] dark:text-[#8a8f98] col-span-full py-1">No matching instructors.</p>}
      </div>
    </fieldset>
  );
}
