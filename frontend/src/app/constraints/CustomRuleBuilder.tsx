'use client';

import React, { useId, useMemo, useState } from 'react';
import { Code2, SlidersHorizontal } from 'lucide-react';

export const DAYS = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN'] as const;
export const PERIODS = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16] as const;

export type RuleKind =
  | 'ban_slot'
  | 'prefer_slot'
  | 'avoid_slot'
  | 'pin_slot'
  | 'ban_day'
  | 'prefer_day'
  | 'time_window'
  | 'ban_faculty_slot'
  | 'faculty_allowed_sections'
  | 'require_room_type'
  | 'require_room_code'
  | 'prefer_room_code'
  | 'require_building'
  | 'minimum_room_capacity'
  | 'max_daily_periods';

interface ActionMeta {
  kind: RuleKind;
  group: string;
  label: string;
  summary: string;
  typeMode: 'HARD' | 'SOFT' | 'FLEX';
  defaults: Record<string, any>;
}

export const RULE_ACTION_CATALOG: ActionMeta[] = [
  {
    kind: 'pin_slot',
    group: 'Slot & Day Locks',
    label: 'Fix / Pin Target to Slot (pin_slot)',
    summary: 'Locks one section/course/faculty to an exact day + period (and optional room); solver schedules everything else automatically.',
    typeMode: 'HARD',
    defaults: { kind: 'pin_slot', section: 'II CSE-A', subject_code: 'CS301', day: 'MON', period: 3 },
  },
  {
    kind: 'ban_slot',
    group: 'Slot & Day Locks',
    label: 'Block Specific Slot (ban_slot)',
    summary: 'Prevents matching classes, faculty, sections, or rooms from being scheduled on a specific day + period.',
    typeMode: 'HARD',
    defaults: { kind: 'ban_slot', day: 'MON', period: 4 },
  },
  {
    kind: 'ban_day',
    group: 'Slot & Day Locks',
    label: 'Block Entire Day (ban_day)',
    summary: 'Blocks all 8 periods of a chosen weekday for a faculty member, section, course, building, or room.',
    typeMode: 'HARD',
    defaults: { kind: 'ban_day', day: 'SAT', faculty_name: 'Dr. Rao' },
  },
  {
    kind: 'time_window',
    group: 'Slot & Day Locks',
    label: 'Restrict Allowed Days & Periods (time_window)',
    summary: 'Allows a target to be scheduled ONLY inside the chosen weekdays and/or period slots.',
    typeMode: 'HARD',
    defaults: { kind: 'time_window', section: 'II CSE-A', allowed_periods: [1, 2, 3, 4, 5] },
  },
  {
    kind: 'ban_faculty_slot',
    group: 'Slot & Day Locks',
    label: 'Block Faculty Slot (ban_faculty_slot)',
    summary: 'Prevents a named faculty member from teaching during a specific day and period.',
    typeMode: 'HARD',
    defaults: { kind: 'ban_faculty_slot', faculty_name: 'Dr. Rao', day: 'FRI', period: 6 },
  },
  {
    kind: 'prefer_slot',
    group: 'Soft Preferences',
    label: 'Prefer Specific Slot (prefer_slot)',
    summary: 'Encourages the solver to place matching classes in the chosen day + period when possible.',
    typeMode: 'SOFT',
    defaults: { kind: 'prefer_slot', day: 'TUE', period: 3 },
  },
  {
    kind: 'avoid_slot',
    group: 'Soft Preferences',
    label: 'Softly Avoid Slot (avoid_slot)',
    summary: 'Penalizes placing matching classes at a specific day + period without blocking feasible solutions.',
    typeMode: 'SOFT',
    defaults: { kind: 'avoid_slot', day: 'SAT', period: 8 },
  },
  {
    kind: 'prefer_day',
    group: 'Soft Preferences',
    label: 'Prefer Weekdays (prefer_day)',
    summary: 'Encourages scheduling a target on selected days of the week.',
    typeMode: 'SOFT',
    defaults: { kind: 'prefer_day', subject_code: 'CS301', allowed_days: ['MON', 'WED', 'FRI'] },
  },
  {
    kind: 'prefer_room_code',
    group: 'Soft Preferences',
    label: 'Prefer Specific Rooms (prefer_room_code)',
    summary: 'Rewards placing a target inside preferred rooms while still permitting fallback rooms if needed.',
    typeMode: 'SOFT',
    defaults: { kind: 'prefer_room_code', section: 'II CSE-A', allowed_rooms: ['NB-601'] },
  },
  {
    kind: 'faculty_allowed_sections',
    group: 'Faculty & Daily Caps',
    label: 'Faculty Allowed Sections Only (faculty_allowed_sections)',
    summary: 'Restricts a faculty member exclusively to the specified section list.',
    typeMode: 'HARD',
    defaults: { kind: 'faculty_allowed_sections', faculty_name: 'Dr. Rao', allowed_sections: ['II CSE-A', 'II CSE-B'] },
  },
  {
    kind: 'max_daily_periods',
    group: 'Faculty & Daily Caps',
    label: 'Max Daily Periods Cap (max_daily_periods)',
    summary: 'Caps total periods per day (all days or one chosen weekday) for a faculty member, section, course, or room.',
    typeMode: 'FLEX',
    defaults: { kind: 'max_daily_periods', faculty_name: 'Dr. Rao', max_periods: 3 },
  },
  {
    kind: 'require_room_code',
    group: 'Venues & Buildings',
    label: 'Restrict to Listed Rooms (require_room_code)',
    summary: 'Requires matching classes to use only the listed room codes; remaining classes pick rooms automatically.',
    typeMode: 'HARD',
    defaults: { kind: 'require_room_code', section: 'II CSE-A', allowed_rooms: ['NB-601', 'NB-602'] },
  },
  {
    kind: 'require_room_type',
    group: 'Venues & Buildings',
    label: 'Require Room Type (require_room_type)',
    summary: 'Requires a specific venue type (classroom, computer_lab, gpu_lab) for the targeted classes.',
    typeMode: 'HARD',
    defaults: { kind: 'require_room_type', subject_code: 'CS301', room_type: 'computer_lab' },
  },
  {
    kind: 'require_building',
    group: 'Venues & Buildings',
    label: 'Restrict to Building Block (require_building)',
    summary: 'Keeps matching sections, courses, or faculty inside specified campus building(s) such as NB or AF.',
    typeMode: 'HARD',
    defaults: { kind: 'require_building', section: 'II CSE-A', allowed_buildings: ['NB'] },
  },
  {
    kind: 'minimum_room_capacity',
    group: 'Venues & Buildings',
    label: 'Minimum Room Capacity (minimum_room_capacity)',
    summary: 'Enforces a minimum room seating capacity for the matching section, year, or subject.',
    typeMode: 'HARD',
    defaults: { kind: 'minimum_room_capacity', minimum_capacity: 60 },
  },
];

function parseJsonSafe(raw: string): Record<string, any> | null {
  try {
    const val = JSON.parse(raw);
    return val && typeof val === 'object' && !Array.isArray(val) ? val : null;
  } catch {
    return null;
  }
}

function cleanScopePayload(kind: RuleKind, draft: Record<string, any>): Record<string, any> {
  const out: Record<string, any> = { kind };

  const copyNonEmpty = (key: string) => {
    const v = draft[key];
    if (typeof v === 'string' && v.trim()) out[key] = v.trim();
  };
  const copyYear = () => {
    const y = draft.year_level;
    if (typeof y === 'number' && y >= 1 && y <= 8) out.year_level = y;
  };
  const copyList = (key: string) => {
    const arr = Array.isArray(draft[key]) ? draft[key].map((x: any) => String(x).trim()).filter(Boolean) : [];
    if (arr.length > 0) out[key] = arr;
  };

  if (kind === 'ban_faculty_slot') {
    out.faculty_name = String(draft.faculty_name || '').trim();
    out.day = draft.day || 'MON';
    out.period = Number(draft.period) || 1;
    return out;
  }

  if (kind === 'faculty_allowed_sections') {
    out.faculty_name = String(draft.faculty_name || '').trim();
    out.allowed_sections = Array.isArray(draft.allowed_sections)
      ? draft.allowed_sections.map((s: any) => String(s).trim()).filter(Boolean)
      : [];
    copyNonEmpty('subject_code');
    return out;
  }

  if (kind === 'ban_slot' || kind === 'prefer_slot' || kind === 'avoid_slot' || kind === 'pin_slot') {
    out.day = draft.day || 'MON';
    out.period = Number(draft.period) || 1;
    copyNonEmpty('section');
    copyYear();
    copyNonEmpty('subject_code');
    copyNonEmpty('subject_type');
    copyNonEmpty('faculty_name');
    copyNonEmpty('room_code');
    copyNonEmpty('building');
    return out;
  }

  if (kind === 'ban_day') {
    out.day = draft.day || 'SAT';
    copyNonEmpty('section');
    copyYear();
    copyNonEmpty('subject_code');
    copyNonEmpty('subject_type');
    copyNonEmpty('faculty_name');
    copyNonEmpty('room_code');
    copyNonEmpty('building');
    return out;
  }

  if (kind === 'prefer_day') {
    out.allowed_days = Array.isArray(draft.allowed_days) && draft.allowed_days.length > 0 ? draft.allowed_days : ['MON'];
    copyNonEmpty('section');
    copyYear();
    copyNonEmpty('subject_code');
    copyNonEmpty('subject_type');
    copyNonEmpty('faculty_name');
    copyNonEmpty('room_code');
    copyNonEmpty('building');
    return out;
  }

  if (kind === 'time_window') {
    if (Array.isArray(draft.allowed_days) && draft.allowed_days.length > 0) {
      out.allowed_days = draft.allowed_days;
    }
    if (Array.isArray(draft.allowed_periods) && draft.allowed_periods.length > 0) {
      out.allowed_periods = draft.allowed_periods.map((n: any) => Number(n)).filter((n: number) => n >= 1 && n <= 16);
    }
    copyNonEmpty('section');
    copyYear();
    copyNonEmpty('subject_code');
    copyNonEmpty('subject_type');
    copyNonEmpty('faculty_name');
    copyNonEmpty('room_code');
    copyNonEmpty('building');
    return out;
  }

  if (kind === 'require_room_type') {
    out.room_type = String(draft.room_type || 'classroom').trim();
    copyNonEmpty('subject_code');
    copyNonEmpty('subject_type');
    copyNonEmpty('section');
    copyYear();
    copyNonEmpty('faculty_name');
    return out;
  }

  if (kind === 'require_room_code' || kind === 'prefer_room_code') {
    out.allowed_rooms = [];
    copyList('allowed_rooms');
    copyNonEmpty('section');
    copyYear();
    copyNonEmpty('subject_code');
    copyNonEmpty('subject_type');
    copyNonEmpty('faculty_name');
    return out;
  }

  if (kind === 'require_building') {
    out.allowed_buildings = [];
    copyList('allowed_buildings');
    copyNonEmpty('section');
    copyYear();
    copyNonEmpty('subject_code');
    copyNonEmpty('subject_type');
    copyNonEmpty('faculty_name');
    return out;
  }

  if (kind === 'minimum_room_capacity') {
    out.minimum_capacity = Math.max(1, Number(draft.minimum_capacity) || 60);
    copyNonEmpty('section');
    copyYear();
    copyNonEmpty('subject_code');
    copyNonEmpty('subject_type');
    copyNonEmpty('faculty_name');
    return out;
  }

  if (kind === 'max_daily_periods') {
    out.max_periods = Math.min(16, Math.max(0, Number(draft.max_periods ?? 3)));
    copyNonEmpty('day');
    copyNonEmpty('section');
    copyYear();
    copyNonEmpty('subject_code');
    copyNonEmpty('subject_type');
    copyNonEmpty('faculty_name');
    copyNonEmpty('room_code');
    return out;
  }

  return draft;
}

interface CustomRuleBuilderProps {
  parametersJson: string;
  ruleType: 'HARD' | 'SOFT';
  onChange: (nextJson: string, suggestedType?: 'HARD' | 'SOFT') => void;
  days?: readonly string[];
  periods?: readonly number[];
  facultyNames?: readonly string[];
}

export function CustomRuleBuilder({
  parametersJson,
  ruleType,
  onChange,
  days = DAYS,
  periods = PERIODS,
  facultyNames = [],
}: CustomRuleBuilderProps) {
  const parsed = useMemo(() => parseJsonSafe(parametersJson), [parametersJson]);
  const [editorMode, setEditorMode] = useState<'visual' | 'json'>(parsed?.kind ? 'visual' : 'visual');
  const facultyListId = `custom-rule-faculty-${useId().replaceAll(':', '')}`;

  const currentKind = ((parsed?.kind as RuleKind) || 'ban_slot');
  const actionMeta = RULE_ACTION_CATALOG.find((a) => a.kind === currentKind) || RULE_ACTION_CATALOG[0];

  const updateField = (patch: Record<string, any>, nextKind?: RuleKind) => {
    const targetKind = nextKind || currentKind;
    const base = nextKind
      ? { ...(RULE_ACTION_CATALOG.find((a) => a.kind === nextKind)?.defaults || { kind: nextKind }) }
      : { ...(parsed || { kind: targetKind }) };
    const cleaned = cleanScopePayload(targetKind, { ...base, ...patch });
    const meta = RULE_ACTION_CATALOG.find((a) => a.kind === targetKind);
    const suggestedType =
      meta?.typeMode === 'SOFT' ? 'SOFT' : meta?.typeMode === 'HARD' ? 'HARD' : ruleType;
    onChange(JSON.stringify(cleaned, null, 2), suggestedType);
  };

  const toggleDayInList = (field: 'allowed_days', day: string) => {
    const prevList: string[] = Array.isArray(parsed?.[field]) ? parsed[field] : [];
    const nextList = prevList.includes(day) ? prevList.filter((d) => d !== day) : [...prevList, day];
    updateField({ [field]: nextList });
  };

  const togglePeriodInList = (period: number) => {
    const prevList: number[] = Array.isArray(parsed?.allowed_periods) ? parsed.allowed_periods : [];
    const nextList = prevList.includes(period)
      ? prevList.filter((p) => p !== period)
      : [...prevList, period].sort((a, b) => a - b);
    updateField({ allowed_periods: nextList });
  };

  const groups = Array.from(new Set(RULE_ACTION_CATALOG.map((a) => a.group)));

  const supportsScopeFilters = currentKind !== 'ban_faculty_slot';
  const supportsSectionYearSubjFac = supportsScopeFilters;
  const supportsSubjectType = currentKind !== 'ban_faculty_slot' && currentKind !== 'faculty_allowed_sections';
  const supportsRoomFilter = ['ban_slot', 'prefer_slot', 'avoid_slot', 'pin_slot', 'ban_day', 'prefer_day', 'time_window', 'max_daily_periods'].includes(currentKind);
  const supportsBuildingFilter = ['ban_slot', 'prefer_slot', 'avoid_slot', 'pin_slot', 'ban_day', 'prefer_day', 'time_window'].includes(currentKind);

  return (
    <div className="space-y-2.5 rounded-xl border border-border bg-muted/30 p-3">
      <div className="flex items-center justify-between gap-2">
        <span className="text-[11px] font-black uppercase tracking-wide text-foreground">
          Rule Configuration
        </span>
        <div className="inline-flex rounded-lg bg-card border border-border p-0.5">
          <button
            type="button"
            onClick={() => setEditorMode('visual')}
            className={`px-2 py-0.5 rounded-md text-[10px] font-bold flex items-center gap-1 cursor-pointer ${
              editorMode === 'visual' ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground'
            }`}
          >
            <SlidersHorizontal className="w-3 h-3" /> Visual Builder
          </button>
          <button
            type="button"
            onClick={() => setEditorMode('json')}
            className={`px-2 py-0.5 rounded-md text-[10px] font-bold flex items-center gap-1 cursor-pointer ${
              editorMode === 'json' ? 'bg-primary text-primary-foreground' : 'text-muted-foreground hover:text-foreground'
            }`}
          >
            <Code2 className="w-3 h-3" /> Raw JSON
          </button>
        </div>
      </div>

      {editorMode === 'visual' ? (
        <div className="space-y-3 text-xs">
          {/* Action Picker */}
          <div>
            <label htmlFor="builder-rule-kind" className="block font-bold text-foreground mb-1">
              Rule Action
            </label>
            <select
              id="builder-rule-kind"
              value={currentKind}
              onChange={(e) => updateField({}, e.target.value as RuleKind)}
              className="w-full px-3 py-2 rounded-xl border border-border bg-background font-bold text-foreground cursor-pointer"
            >
              {groups.map((grp) => (
                <optgroup key={grp} label={grp}>
                  {RULE_ACTION_CATALOG.filter((a) => a.group === grp).map((a) => (
                    <option key={a.kind} value={a.kind}>
                      {a.label}
                    </option>
                  ))}
                </optgroup>
              ))}
            </select>
            <p className="mt-1 text-[10px] text-muted-foreground leading-snug">{actionMeta.summary}</p>
          </div>

          {/* Single Day + Single Period */}
          {(['ban_slot', 'prefer_slot', 'avoid_slot', 'pin_slot', 'ban_faculty_slot'].includes(currentKind)) && (
            <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
              <div>
                <span className="block font-bold text-foreground mb-1">Day</span>
                <div className="flex flex-wrap gap-1">
                  {days.map((d) => (
                    <button
                      type="button"
                      key={d}
                      onClick={() => updateField({ day: d })}
                      className={`px-2 py-1 rounded-lg text-[10px] font-bold border cursor-pointer ${
                        (parsed?.day || days[0] || 'MON') === d
                          ? 'bg-primary text-primary-foreground border-primary'
                          : 'bg-background text-muted-foreground border-border hover:text-foreground'
                      }`}
                    >
                      {d}
                    </button>
                  ))}
                </div>
              </div>
              <div>
                <span className="block font-bold text-foreground mb-1">Period</span>
                <div className="flex flex-wrap gap-1">
                  {periods.map((p) => (
                    <button
                      type="button"
                      key={p}
                      onClick={() => updateField({ period: p })}
                      className={`px-2 py-1 rounded-lg text-[10px] font-bold border cursor-pointer ${
                        Number(parsed?.period || periods[0] || 1) === p
                          ? 'bg-primary text-primary-foreground border-primary'
                          : 'bg-background text-muted-foreground border-border hover:text-foreground'
                      }`}
                    >
                      P{p}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}

          {/* Single Day only (ban_day, optional day on max_daily_periods) */}
          {(currentKind === 'ban_day' || currentKind === 'max_daily_periods') && (
            <div>
              <span className="block font-bold text-foreground mb-1">
                {currentKind === 'max_daily_periods' ? 'Specific Day (optional — leave blank for every day)' : 'Blocked Day'}
              </span>
              <div className="flex flex-wrap gap-1">
                {currentKind === 'max_daily_periods' && (
                  <button
                    type="button"
                    onClick={() => updateField({ day: '' })}
                    className={`px-2 py-1 rounded-lg text-[10px] font-bold border cursor-pointer ${
                      !parsed?.day
                        ? 'bg-primary text-primary-foreground border-primary'
                        : 'bg-background text-muted-foreground border-border hover:text-foreground'
                    }`}
                  >
                    Every Day
                  </button>
                )}
                {days.map((d) => (
                  <button
                    type="button"
                    key={d}
                    onClick={() => updateField({ day: d })}
                    className={`px-2 py-1 rounded-lg text-[10px] font-bold border cursor-pointer ${
                      parsed?.day === d
                        ? 'bg-primary text-primary-foreground border-primary'
                        : 'bg-background text-muted-foreground border-border hover:text-foreground'
                    }`}
                  >
                    {d}
                  </button>
                ))}
              </div>
            </div>
          )}

          {/* Multi Day / Multi Period for time_window & prefer_day */}
          {(currentKind === 'time_window' || currentKind === 'prefer_day') && (
            <div className="space-y-2">
              <div>
                <span className="block font-bold text-foreground mb-1">
                  {currentKind === 'prefer_day' ? 'Preferred Days' : 'Allowed Days (optional if Periods selected)'}
                </span>
                <div className="flex flex-wrap gap-1">
                  {days.map((d) => {
                    const active = Array.isArray(parsed?.allowed_days) && parsed.allowed_days.includes(d);
                    return (
                      <button
                        type="button"
                        key={d}
                        onClick={() => toggleDayInList('allowed_days', d)}
                        className={`px-2 py-1 rounded-lg text-[10px] font-bold border cursor-pointer ${
                          active
                            ? 'bg-primary text-primary-foreground border-primary'
                            : 'bg-background text-muted-foreground border-border hover:text-foreground'
                        }`}
                      >
                        {d}
                      </button>
                    );
                  })}
                </div>
              </div>
              {currentKind === 'time_window' && (
                <div>
                  <span className="block font-bold text-foreground mb-1">
                    Allowed Periods (optional if Days selected)
                  </span>
                  <div className="flex flex-wrap gap-1">
                    {periods.map((p) => {
                      const active = Array.isArray(parsed?.allowed_periods) && parsed.allowed_periods.includes(p);
                      return (
                        <button
                          type="button"
                          key={p}
                          onClick={() => togglePeriodInList(p)}
                          className={`px-2 py-1 rounded-lg text-[10px] font-bold border cursor-pointer ${
                            active
                              ? 'bg-primary text-primary-foreground border-primary'
                              : 'bg-background text-muted-foreground border-border hover:text-foreground'
                          }`}
                        >
                          P{p}
                        </button>
                      );
                    })}
                  </div>
                </div>
              )}
            </div>
          )}

          {/* Action Specific Inputs */}
          {currentKind === 'faculty_allowed_sections' && (
            <div>
              <label htmlFor="builder-allowed-sections" className="block font-bold text-foreground mb-1">
                Allowed Sections (comma-separated)
              </label>
              <input
                id="builder-allowed-sections"
                type="text"
                placeholder="II CSE-A, II CSE-B"
                value={Array.isArray(parsed?.allowed_sections) ? parsed.allowed_sections.join(', ') : ''}
                onChange={(e) =>
                  updateField({
                    allowed_sections: e.target.value.split(',').map((s) => s.trim()).filter(Boolean),
                  })
                }
                className="w-full px-3 py-1.5 rounded-xl border border-border bg-background font-bold text-foreground"
              />
            </div>
          )}

          {(currentKind === 'require_room_code' || currentKind === 'prefer_room_code') && (
            <div>
              <label htmlFor="builder-allowed-rooms" className="block font-bold text-foreground mb-1">
                {currentKind === 'prefer_room_code' ? 'Preferred Rooms (comma-separated)' : 'Allowed Rooms Only (comma-separated)'}
              </label>
              <input
                id="builder-allowed-rooms"
                type="text"
                placeholder="NB-601, NB-602"
                value={Array.isArray(parsed?.allowed_rooms) ? parsed.allowed_rooms.join(', ') : ''}
                onChange={(e) =>
                  updateField({
                    allowed_rooms: e.target.value.split(',').map((s) => s.trim()).filter(Boolean),
                  })
                }
                className="w-full px-3 py-1.5 rounded-xl border border-border bg-background font-mono font-bold text-foreground"
              />
            </div>
          )}

          {currentKind === 'require_building' && (
            <div>
              <label htmlFor="builder-allowed-buildings" className="block font-bold text-foreground mb-1">
                Allowed Buildings (comma-separated: NB, AF)
              </label>
              <input
                id="builder-allowed-buildings"
                type="text"
                placeholder="NB"
                value={Array.isArray(parsed?.allowed_buildings) ? parsed.allowed_buildings.join(', ') : ''}
                onChange={(e) =>
                  updateField({
                    allowed_buildings: e.target.value.split(',').map((s) => s.trim()).filter(Boolean),
                  })
                }
                className="w-full px-3 py-1.5 rounded-xl border border-border bg-background font-mono font-bold text-foreground"
              />
            </div>
          )}

          {currentKind === 'require_room_type' && (
            <div>
              <label htmlFor="builder-room-type" className="block font-bold text-foreground mb-1">
                Required Room Type
              </label>
              <input
                id="builder-room-type"
                type="text"
                list="builder-room-type-options"
                value={parsed?.room_type || 'computer_lab'}
                onChange={(e) => updateField({ room_type: e.target.value })}
                className="w-full px-3 py-1.5 rounded-xl border border-border bg-background font-bold text-foreground"
              />
              <datalist id="builder-room-type-options">
                <option value="classroom">Classroom</option>
                <option value="computer_lab">Computer Lab</option>
                <option value="gpu_lab">GPU Lab</option>
                <option value="project_lab">Project Lab</option>
              </datalist>
              <p className="mt-1 text-[10px] text-muted-foreground">Choose a common type or enter the institution’s room type.</p>
            </div>
          )}

          {currentKind === 'minimum_room_capacity' && (
            <div>
              <label htmlFor="builder-min-capacity" className="block font-bold text-foreground mb-1">
                Minimum Room Seating Capacity
              </label>
              <input
                id="builder-min-capacity"
                type="number"
                min={1}
                value={Number(parsed?.minimum_capacity || 60)}
                onChange={(e) => updateField({ minimum_capacity: Math.max(1, parseInt(e.target.value, 10) || 1) })}
                className="w-full px-3 py-1.5 rounded-xl border border-border bg-background font-bold text-foreground"
              />
            </div>
          )}

          {currentKind === 'max_daily_periods' && (
            <div>
              <label htmlFor="builder-max-periods" className="block font-bold text-foreground mb-1">
                Max Periods Per Day (0–16)
              </label>
              <input
                id="builder-max-periods"
                type="number"
                min={0}
                max={16}
                value={Number(parsed?.max_periods ?? 3)}
                onChange={(e) =>
                  updateField({ max_periods: Math.min(16, Math.max(0, parseInt(e.target.value, 10) || 0)) })
                }
                className="w-full px-3 py-1.5 rounded-xl border border-border bg-background font-bold text-foreground"
              />
            </div>
          )}

          {/* Target Filters */}
          <div className="pt-2 border-t border-border/70">
            <span className="block text-[10px] font-black uppercase tracking-wider text-muted-foreground mb-1.5">
              Target Filters {currentKind === 'ban_faculty_slot' ? '(Faculty Name Required)' : '(Leave blank to apply broadly)'}
            </span>
            <div className="grid grid-cols-2 sm:grid-cols-3 gap-2">
              <div>
                <label htmlFor="builder-target-faculty" className="block text-[10px] font-bold text-foreground mb-0.5">
                  Faculty Name {facultyNames.length > 0 ? '(choose or type)' : ''}
                </label>
                <input
                  id="builder-target-faculty"
                  type="text"
                  placeholder="Dr. Rao"
                  list={facultyNames.length > 0 ? facultyListId : undefined}
                  value={parsed?.faculty_name || ''}
                  onChange={(e) => updateField({ faculty_name: e.target.value })}
                  className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background text-foreground"
                />
                {facultyNames.length > 0 && (
                  <datalist id={facultyListId}>
                    {facultyNames.map((name) => <option key={name} value={name} />)}
                  </datalist>
                )}
              </div>

              {supportsSectionYearSubjFac && currentKind !== 'faculty_allowed_sections' && (
                <div>
                  <label htmlFor="builder-target-section" className="block text-[10px] font-bold text-foreground mb-0.5">
                    Section
                  </label>
                  <input
                    id="builder-target-section"
                    type="text"
                    placeholder="II CSE-A"
                    value={parsed?.section || ''}
                    onChange={(e) => updateField({ section: e.target.value })}
                    className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background text-foreground"
                  />
                </div>
              )}

              {supportsSectionYearSubjFac && (
                <div>
                  <label htmlFor="builder-target-subject" className="block text-[10px] font-bold text-foreground mb-0.5">
                    Subject Code
                  </label>
                  <input
                    id="builder-target-subject"
                    type="text"
                    placeholder="CS301"
                    value={parsed?.subject_code || ''}
                    onChange={(e) => updateField({ subject_code: e.target.value })}
                    className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background font-mono text-foreground"
                  />
                </div>
              )}

              {supportsSectionYearSubjFac && currentKind !== 'faculty_allowed_sections' && (
                <div>
                  <label htmlFor="builder-target-year" className="block text-[10px] font-bold text-foreground mb-0.5">
                    Year Level
                  </label>
                  <select
                    id="builder-target-year"
                    value={parsed?.year_level ? String(parsed.year_level) : ''}
                    onChange={(e) => updateField({ year_level: e.target.value ? Number(e.target.value) : undefined })}
                    className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background text-foreground cursor-pointer"
                  >
                    <option value="">All Years</option>
                    <option value="1">Year 1</option>
                    <option value="2">Year 2</option>
                    <option value="3">Year 3</option>
                    <option value="4">Year 4</option>
                    <option value="5">Year 5</option>
                    <option value="6">Year 6</option>
                    <option value="7">Year 7</option>
                    <option value="8">Year 8</option>
                  </select>
                </div>
              )}

              {supportsSubjectType && (
                <div>
                  <label htmlFor="builder-target-stype" className="block text-[10px] font-bold text-foreground mb-0.5">
                    Class Type
                  </label>
                  <select
                    id="builder-target-stype"
                    value={parsed?.subject_type || ''}
                    onChange={(e) => updateField({ subject_type: e.target.value })}
                    className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background text-foreground cursor-pointer"
                  >
                    <option value="">All Types</option>
                    <option value="L">L (Lecture)</option>
                    <option value="T">T (Tutorial)</option>
                    <option value="P">P (Lab / Practical)</option>
                    <option value="IDP">IDP</option>
                  </select>
                </div>
              )}

              {supportsRoomFilter && (
                <div>
                  <label htmlFor="builder-target-room" className="block text-[10px] font-bold text-foreground mb-0.5">
                    Room Code
                  </label>
                  <input
                    id="builder-target-room"
                    type="text"
                    placeholder="NB-601"
                    value={parsed?.room_code || ''}
                    onChange={(e) => updateField({ room_code: e.target.value })}
                    className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background font-mono text-foreground"
                  />
                </div>
              )}

              {supportsBuildingFilter && (
                <div>
                  <label htmlFor="builder-target-building" className="block text-[10px] font-bold text-foreground mb-0.5">
                    Building
                  </label>
                  <select
                    id="builder-target-building"
                    value={parsed?.building || ''}
                    onChange={(e) => updateField({ building: e.target.value })}
                    className="w-full px-2.5 py-1.5 rounded-lg border border-border bg-background text-foreground cursor-pointer"
                  >
                    <option value="">Any Building</option>
                    <option value="NB">New Block (NB)</option>
                    <option value="AF">Applied Facilities (AF)</option>
                  </select>
                </div>
              )}
            </div>
          </div>
        </div>
      ) : (
        <div className="space-y-1 text-xs">
          <textarea
            rows={5}
            aria-label="Parameters JSON"
            value={parametersJson}
            onChange={(e) => onChange(e.target.value)}
            className="w-full px-3 py-2 rounded-xl border border-border bg-background font-mono text-[11px] text-foreground"
          />
          {!parsed && (
            <p className="text-[10px] text-rose-500 font-bold">
              Invalid JSON dictionary syntax.
            </p>
          )}
        </div>
      )}
    </div>
  );
}
