import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const apiMocks = vi.hoisted(() => ({
  getSectionProfiles: vi.fn(), getCampuses: vi.fn(), getPrograms: vi.fn(), getRegulations: vi.fn(), upsertSectionProfile: vi.fn(),
}));
vi.mock('@/lib/api', () => ({ timetableApi: apiMocks }));

import { SectionHierarchyProfileEditor } from '../SectionHierarchyProfileEditor';

let sectionProfiles: Array<Record<string, unknown>>;
const sections = [
  { id: 1, name: 'CSE-A', academic_year_id: 20, strength: 60 },
  { id: 2, name: 'CSE-B', academic_year_id: 21, strength: 55 },
];

describe('SectionHierarchyProfileEditor', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    sectionProfiles = [{ section_id: 1, campus_id: 3, program_id: 4, regulation_id: 5, shift_code: 'EVENING' }];
    apiMocks.getSectionProfiles.mockImplementation(async () => ({ data: sectionProfiles }));
    apiMocks.getCampuses.mockResolvedValue({ data: [
      { id: 3, code: 'NORTH', name: 'North Campus', is_default: true, is_active: true },
      { id: 7, code: 'SOUTH', name: 'South Campus', is_default: false, is_active: true },
    ] });
    apiMocks.getPrograms.mockResolvedValue({ data: [
      { id: 4, dept_id: 9, code: 'BTECH', name: 'Bachelor of Technology', degree_level: 'UG', duration_years: 4, is_active: true },
      { id: 8, dept_id: 9, code: 'MTECH', name: 'Master of Technology', degree_level: 'PG', duration_years: 2, is_active: true },
    ] });
    apiMocks.getRegulations.mockResolvedValue({ data: [
      { id: 5, program_id: 4, code: 'R24', name: 'Regulation 2024', min_weekly_periods: 20, max_weekly_periods: 48, default_lab_block_size: 2, is_active: true },
      { id: 11, program_id: 8, code: 'R25P', name: 'Postgraduate Regulation', min_weekly_periods: 16, max_weekly_periods: 40, default_lab_block_size: 2, is_active: true },
    ] });
    apiMocks.upsertSectionProfile.mockImplementation(async (_id: number, payload: Record<string, unknown>) => {
      sectionProfiles = [payload];
      return { data: payload };
    });
  });

  it('loads valid choices, saves section hierarchy, preserves shift, and reads the saved profile back', async () => {
    render(<SectionHierarchyProfileEditor academicYearId={20} sectionList={sections} />);

    await waitFor(() => expect(screen.getByLabelText('Campus')).toHaveValue('3'));
    expect(screen.getByLabelText('Section')).toHaveValue('1');
    expect(screen.getByLabelText('Program')).toHaveValue('4');
    expect(screen.getByLabelText('Regulation')).toHaveValue('5');
    expect(screen.queryByRole('option', { name: /CSE-B/ })).not.toBeInTheDocument();

    fireEvent.change(screen.getByLabelText('Campus'), { target: { value: '7' } });
    fireEvent.change(screen.getByLabelText('Program'), { target: { value: '8' } });
    fireEvent.change(screen.getByLabelText('Regulation'), { target: { value: '11' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save section profile' }));

    await waitFor(() => expect(apiMocks.upsertSectionProfile).toHaveBeenCalledWith(1, {
      section_id: 1,
      campus_id: 7,
      program_id: 8,
      regulation_id: 11,
      shift_code: 'EVENING',
    }));
    await waitFor(() => expect(screen.getByLabelText('Campus')).toHaveValue('7'));
    expect(screen.getByLabelText('Program')).toHaveValue('8');
    expect(screen.getByLabelText('Regulation')).toHaveValue('11');
    expect(screen.getByRole('status')).toHaveTextContent('Saved hierarchy profile for CSE-A.');
    expect(apiMocks.getSectionProfiles).toHaveBeenCalledTimes(2);
  });

  it('can clear optional hierarchy assignments without changing the saved section shift', async () => {
    render(<SectionHierarchyProfileEditor academicYearId={20} sectionList={sections} />);
    await waitFor(() => expect(screen.getByLabelText('Program')).toHaveValue('4'));
    fireEvent.change(screen.getByLabelText('Campus'), { target: { value: '' } });
    fireEvent.change(screen.getByLabelText('Program'), { target: { value: '' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save section profile' }));
    await waitFor(() => expect(apiMocks.upsertSectionProfile).toHaveBeenCalledWith(1, {
      section_id: 1, campus_id: null, program_id: null, regulation_id: null, shift_code: 'EVENING',
    }));
  });
});
