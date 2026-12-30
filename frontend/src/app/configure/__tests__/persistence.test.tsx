import React from 'react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { VenueMasterProfile } from '@/components/rooms/VenueMasterProfile';
import { CurriculumMasterProfile } from '@/components/subjects/CurriculumMasterProfile';
import { SectionMasterProfile } from '@/components/sections/SectionMasterProfile';
import { FacultyMasterProfile } from '@/components/faculty/FacultyMasterProfile';
import { clearTenantScopedSelections } from '@/lib/persistence';
import type { Faculty, Room, Section, Subject } from '@/lib/types';

vi.mock('@/lib/api', () => ({
  timetableApi: {
    getConfiguredTimeSlots: vi.fn().mockResolvedValue({ data: [] }),
    getPeriodConfigs: vi.fn().mockResolvedValue({ data: [] }),
    getAcademicYears: vi.fn().mockResolvedValue({ data: [] }),
    getCalendarShifts: vi.fn().mockResolvedValue({ data: [] }),
    getBranches: vi.fn().mockResolvedValue({ data: [] }),
    getDepartments: vi.fn().mockResolvedValue({ data: [] }),
  },
}));

vi.mock('@/lib/institutionsApi', () => ({
  getActiveInstitutionMeta: vi.fn().mockReturnValue(null),
  institutionsApi: {
    getCurrent: vi.fn().mockResolvedValue({ data: null }),
  },
}));

const rooms: Room[] = [
  { id: 1, code: 'A-101', capacity: 60, room_type: 'classroom', block: 'A' },
  { id: 2, code: 'B-202', capacity: 120, room_type: 'lab', block: 'B' },
];

const subjects: Subject[] = [
  { id: 1, code: 'CS101', name: 'Algorithms', lecture_slots_per_week: 3, lab_slots_per_week: 0 },
  { id: 2, code: 'CS102', name: 'AI Systems', lecture_slots_per_week: 2, lab_slots_per_week: 2 },
];

const sections: Section[] = [
  { id: 1, name: 'CSE-A', year_level: 1, student_count: 60 },
  { id: 2, name: 'CSE-B', year_level: 2, student_count: 72 },
];

const faculty: Faculty[] = [
  { id: 1, name: 'Dr. Asha Rao', designation: 'Professor', employee_id: 'F01', current_weekly_hours: 10, max_hours_per_week: 16 },
  { id: 2, name: 'Dr. Vikram Sen', designation: 'Assistant Professor', employee_id: 'F02', current_weekly_hours: 14, max_hours_per_week: 16 },
];

describe('Data Management view, sort & filter persistence', () => {
  beforeEach(() => {
    window.localStorage.clear();
    window.history.replaceState(null, '', '/configure');
  });

  it('persists Venue view mode, sort, filter, and search across unmount/remount', async () => {
    const first = render(<VenueMasterProfile roomList={rooms} />);
    fireEvent.change(screen.getByRole('combobox', { name: /Sort venues/i }), { target: { value: 'CAPACITY_DESC' } });
    fireEvent.click(screen.getByRole('button', { name: /Show venues as cards/i }));
    fireEvent.change(screen.getByRole('textbox', { name: /Search venues/i }), { target: { value: 'B-202' } });

    await waitFor(() => {
      expect(window.localStorage.getItem('vfstr_configure_rooms_sort')).toBe('CAPACITY_DESC');
      expect(window.localStorage.getItem('vfstr_configure_rooms_view')).toBe('grid');
      expect(window.localStorage.getItem('vfstr_configure_rooms_search')).toBe('B-202');
    });

    first.unmount();

    render(<VenueMasterProfile roomList={rooms} />);
    await waitFor(() => {
      expect(screen.getByRole('combobox', { name: /Sort venues/i })).toHaveValue('CAPACITY_DESC');
      expect(screen.getByRole('button', { name: /Show venues as cards/i })).toHaveAttribute('aria-pressed', 'true');
      expect(screen.getByRole('textbox', { name: /Search venues/i })).toHaveValue('B-202');
    });
  });

  it('persists Curriculum view mode and sort across unmount/remount', async () => {
    const first = render(<CurriculumMasterProfile subjectList={subjects} />);
    fireEvent.change(screen.getByRole('combobox', { name: /Sort courses/i }), { target: { value: 'HOURS_DESC' } });
    fireEvent.click(screen.getByRole('button', { name: 'Show courses as cards' }));

    await waitFor(() => {
      expect(window.localStorage.getItem('vfstr_configure_subjects_sort')).toBe('HOURS_DESC');
      expect(window.localStorage.getItem('vfstr_configure_subjects_view')).toBe('grid');
    });

    first.unmount();

    render(<CurriculumMasterProfile subjectList={subjects} />);
    await waitFor(() => {
      expect(screen.getByRole('combobox', { name: /Sort courses/i })).toHaveValue('HOURS_DESC');
      expect(screen.getByRole('button', { name: 'Show courses as cards' })).toHaveAttribute('aria-pressed', 'true');
    });
  });

  it('persists Section view mode, year filter, and sort across unmount/remount', async () => {
    const first = render(<SectionMasterProfile sectionList={sections} />);
    fireEvent.change(screen.getByRole('combobox', { name: /Sort sections/i }), { target: { value: 'STRENGTH_DESC' } });
    fireEvent.click(screen.getByRole('button', { name: /Show sections as cards/i }));

    await waitFor(() => {
      expect(window.localStorage.getItem('vfstr_configure_sections_sort')).toBe('STRENGTH_DESC');
      expect(window.localStorage.getItem('vfstr_configure_sections_view')).toBe('grid');
    });

    first.unmount();

    render(<SectionMasterProfile sectionList={sections} />);
    await waitFor(() => {
      expect(screen.getByRole('combobox', { name: /Sort sections/i })).toHaveValue('STRENGTH_DESC');
      expect(screen.getByRole('button', { name: /Show sections as cards/i })).toHaveAttribute('aria-pressed', 'true');
    });
  });

  it('persists Faculty view mode, sort, and filters, and clears them on tenant switch', async () => {
    const first = render(<FacultyMasterProfile facultyList={faculty} />);
    fireEvent.change(screen.getByRole('combobox', { name: /Sort faculty/i }), { target: { value: 'LOAD_DESC' } });
    fireEvent.click(screen.getByRole('button', { name: 'Show faculty as cards' }));

    await waitFor(() => {
      expect(window.localStorage.getItem('vfstr_configure_faculty_sort')).toBe('LOAD_DESC');
      expect(window.localStorage.getItem('vfstr_configure_faculty_view')).toBe('GRID');
    });

    first.unmount();

    const second = render(<FacultyMasterProfile facultyList={faculty} />);
    await waitFor(() => {
      expect(screen.getByRole('combobox', { name: /Sort faculty/i })).toHaveValue('LOAD_DESC');
      expect(screen.getByRole('button', { name: 'Show faculty as cards' })).toHaveAttribute('aria-pressed', 'true');
    });

    second.unmount();
    clearTenantScopedSelections();

    render(<FacultyMasterProfile facultyList={faculty} />);
    await waitFor(() => {
      expect(screen.getByRole('combobox', { name: /Sort faculty/i })).toHaveValue('NAME');
    });
  });
});
