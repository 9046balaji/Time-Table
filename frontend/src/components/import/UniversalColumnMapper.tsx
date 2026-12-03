'use client';

import React from 'react';

export interface CanonicalImportField {
  key: string;
  label: string;
  required: boolean;
}

export const DEFAULT_CANONICAL_FIELDS: CanonicalImportField[] = [
  { key: 'section_name', label: 'Section / Cohort', required: true },
  { key: 'subject_code', label: 'Course Code', required: true },
  { key: 'subject_name', label: 'Course Title', required: false },
  { key: 'faculty_name', label: 'Lead Faculty', required: false },
  { key: 'room_code', label: 'Preferred / Assigned Room', required: false },
  { key: 'lecture_hours', label: 'Lecture Hours', required: false },
  { key: 'lab_hours', label: 'Lab Hours', required: false },
];

interface UniversalColumnMapperProps {
  sourceHeaders: string[];
  mapping: Record<string, string>;
  fields?: CanonicalImportField[];
  onChange: (nextMapping: Record<string, string>) => void;
}

export const UniversalColumnMapper: React.FC<UniversalColumnMapperProps> = ({
  sourceHeaders,
  mapping,
  fields = DEFAULT_CANONICAL_FIELDS,
  onChange,
}) => {
  const missingRequired = fields.filter((f) => f.required && !mapping[f.key]);

  return (
    <div
      className="rounded-xl border border-[var(--border-subtle)] bg-[var(--bg-surface)] p-4 space-y-3"
      role="region"
      aria-label="Universal Spreadsheet Column Mapper"
    >
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold text-[var(--text-primary)]">Column Mapping</h3>
        <span className="text-xs text-[var(--text-secondary)]">
          {missingRequired.length === 0
            ? 'All required fields mapped'
            : `${missingRequired.length} required field(s) unmapped`}
        </span>
      </div>

      <div className="space-y-2">
        {fields.map((field) => (
          <div key={field.key} className="flex items-center justify-between gap-3 text-xs">
            <label htmlFor={`map-${field.key}`} className="font-medium text-[var(--text-primary)]">
              {field.label} {field.required ? '*' : ''}
            </label>
            <select
              id={`map-${field.key}`}
              value={mapping[field.key] ?? ''}
              onChange={(e) => onChange({ ...mapping, [field.key]: e.target.value })}
              className="w-64 rounded border border-[var(--border-subtle)] bg-[var(--bg-surface)] px-2 py-1 text-xs text-[var(--text-primary)]"
            >
              <option value="">-- Unmapped --</option>
              {sourceHeaders.map((header) => (
                <option key={header} value={header}>
                  {header}
                </option>
              ))}
            </select>
          </div>
        ))}
      </div>
    </div>
  );
};
