'use client';

import React, { useState } from 'react';
import { CalendarDays, ChevronDown, ShieldCheck } from 'lucide-react';
import { ConfiguredTimeSlot, InstitutionalSlotLockMaster } from '@/lib/types';

const days = ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'];
const lockNames: Record<string, string> = { SELF_LEARNING: 'Self-learning', SL_EL: 'Self-learning', MINORS_HONORS: 'Minors / Honors', COUNSELLING: 'Counselling', LIBRARY: 'Library' };

export function InstitutionCalendarPreview({ slots, locks }: { slots: ConfiguredTimeSlot[]; locks: InstitutionalSlotLockMaster[] }) {
  const [year, setYear] = useState('');
  const [day, setDay] = useState('MON');
  const protections = (weekday: string, period: number) => locks.filter((lock) => lock.day === weekday && lock.period === period && lock.is_active && (!year || lock.target_year_level == null || String(lock.target_year_level) === year));
  const time = (weekday: string, period: number) => {
    const slot = slots.find((item) => item.day === weekday && item.period === period);
    return slot ? `${slot.start_time.slice(0, 5)}–${slot.end_time.slice(0, 5)}${slot.is_blocked ? ' · Blocked' : ''}` : 'Not configured';
  };
  const labels = (weekday: string, period: number) => protections(weekday, period).map((lock) => <div key={lock.id} className="it-calendar-lock">{lockNames[lock.lock_type] || lock.lock_type.replaceAll('_', ' ')}<br /><span>{lock.target_year_level ? `Year ${lock.target_year_level}` : 'All years'}</span></div>);
  const periods = Array.from({ length: 8 }, (_, index) => index + 1);
  return <details className="it-panel it-calendar">
    <summary><CalendarDays size={18} aria-hidden="true" /><span>Weekly calendar</span><span className="it-badge">{slots.filter((slot) => !slot.is_blocked && slot.period).length} teaching periods</span><ChevronDown className="it-chevron" aria-hidden="true" /></summary>
    <div className="it-calendar-body">
      <div className="it-calendar-controls"><p className="it-description">Review teaching times and protected periods before making changes.</p><label className="it-field">Preview year scope<select value={year} onChange={(event) => setYear(event.target.value)}><option value="">All years</option>{[1, 2, 3, 4].map((value) => <option key={value} value={value}>Year {value}</option>)}</select></label></div>
      <div className="it-calendar-desktop"><table className="it-calendar-table"><caption className="sr-only">Weekly teaching periods and protected time</caption><thead><tr><th scope="col">Period</th>{days.map((weekday) => <th scope="col" key={weekday}>{weekday}</th>)}</tr></thead><tbody>{periods.map((period) => <React.Fragment key={period}>{(period === 3 || period === 6) && <tr><td colSpan={7} className="it-calendar-break">{period === 3 ? 'Tea break · 09:55–10:10' : 'Lunch · 12:40–13:40'}</td></tr>}<tr><th scope="row">P{period}</th>{days.map((weekday) => <td key={weekday}><span className="it-calendar-time">{time(weekday, period)}</span>{labels(weekday, period)}</td>)}</tr></React.Fragment>)}</tbody></table></div>
      <div className="it-calendar-mobile"><div className="it-days" role="group" aria-label="Calendar day">{days.map((weekday) => <button type="button" aria-pressed={day === weekday} key={weekday} onClick={() => setDay(weekday)}>{weekday.slice(0, 1) + weekday.slice(1).toLowerCase()}</button>)}</div>{periods.map((period) => <React.Fragment key={period}>{(period === 3 || period === 6) && <p className="it-note">{period === 3 ? 'Tea break · 09:55–10:10' : 'Lunch · 12:40–13:40'}</p>}<div className="it-day-row"><strong>P{period}</strong><div>{time(day, period)}{labels(day, period)}</div></div></React.Fragment>)}</div>
      <p className="it-note"><ShieldCheck size={14} className="inline mr-1" aria-hidden="true" />Protected periods are scheduling rules. Their coordinates and scope cannot be changed in a record edit.</p>
    </div>
  </details>;
}
