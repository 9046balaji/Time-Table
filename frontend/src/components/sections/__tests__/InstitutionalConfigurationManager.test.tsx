import React from 'react';
import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const apiMocks = vi.hoisted(() => ({
  getDepartments: vi.fn(), getBranches: vi.fn(), getAcademicYears: vi.fn(),
  getCombinedCohorts: vi.fn(), getSlotLocks: vi.fn(), getConfiguredTimeSlots: vi.fn(),
  createDepartment: vi.fn(), updateDepartment: vi.fn(), deleteDepartment: vi.fn(),
  createBranch: vi.fn(), updateBranch: vi.fn(), deleteBranch: vi.fn(),
  createAcademicYear: vi.fn(), updateAcademicYear: vi.fn(), deleteAcademicYear: vi.fn(),
  createCombinedCohort: vi.fn(), updateCombinedCohort: vi.fn(), deleteCombinedCohort: vi.fn(),
  createSlotLock: vi.fn(), updateSlotLock: vi.fn(), deleteSlotLock: vi.fn(),
  createConfiguredTimeSlot: vi.fn(), updateConfiguredTimeSlot: vi.fn(), deleteConfiguredTimeSlot: vi.fn(),
}));

vi.mock('@/lib/api', () => ({ timetableApi: apiMocks }));

import { InstitutionalConfigurationManager } from '../InstitutionalConfigurationManager';

describe('InstitutionalConfigurationManager', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    apiMocks.getDepartments.mockResolvedValue({ data: [{ id: 1, code: 'ACSE', name: 'Advanced Computer Science and Engineering', program_type: 'UG' }] });
    apiMocks.getBranches.mockResolvedValue({ data: [{ id: 2, dept_id: 1, code: 'AIML', name: 'Artificial Intelligence and Machine Learning' }] });
    apiMocks.getAcademicYears.mockResolvedValue({ data: [] });
    apiMocks.getCombinedCohorts.mockResolvedValue({ data: [] });
    apiMocks.getSlotLocks.mockResolvedValue({ data: [] });
    apiMocks.getConfiguredTimeSlots.mockResolvedValue({ data: Array.from({ length: 54 }, (_, index) => ({
      id: index + 1,
      day: ['MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT'][Math.floor(index / 9)],
      period: index % 9 === 8 ? 0 : (index % 9) + 1,
      slot_label: index % 9 === 8 ? 'TEA BREAK' : null,
      start_time: index % 9 === 8 ? '09:55:00' : '08:15:00',
      end_time: index % 9 === 8 ? '10:10:00' : '09:05:00',
      is_blocked: index % 9 === 8,
    })) });
    apiMocks.createDepartment.mockResolvedValue({ data: { id: 3, code: 'NEW', name: 'New Department' } });
  });

  it('loads the existing institutional records and saves a department after commit', async () => {
    render(<InstitutionalConfigurationManager facultyList={[]} roomList={[]} sectionList={[]} />);

    expect(await screen.findByText(/ACSE · Advanced Computer Science and Engineering/)).toBeInTheDocument();
    expect(apiMocks.getConfiguredTimeSlots).toHaveBeenCalledOnce();
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Add department' }));

    fireEvent.change(screen.getByLabelText('Department code'), { target: { value: 'NEW' } });
    fireEvent.change(screen.getByLabelText('Department name'), { target: { value: 'New Department' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create record' }));

    await waitFor(() => expect(apiMocks.createDepartment).toHaveBeenCalledWith({
      code: 'NEW', name: 'New Department', head_faculty_id: null, program_type: 'UG',
    }));
    expect(apiMocks.getDepartments).toHaveBeenCalledTimes(2);
  });

  it('shows the 54-row calendar size from the stored data', async () => {
    render(<InstitutionalConfigurationManager facultyList={[]} roomList={[]} sectionList={[]} />);
    fireEvent.click(screen.getByRole('button', { name: /Time slots/ }));
    expect(await screen.findByText('54 records')).toBeInTheDocument();
    expect(screen.getByText('48 teaching periods')).toBeInTheDocument();
    expect(screen.getByText(/MON · TEA BREAK · 09:55:00–10:10:00/)).toBeInTheDocument();
  });

  it('keeps an edited draft open when saving fails', async () => {
    apiMocks.createDepartment.mockRejectedValue(new Error('Department could not be saved'));
    render(<InstitutionalConfigurationManager facultyList={[]} roomList={[]} sectionList={[]} />);
    await screen.findByText(/ACSE · Advanced/);
    fireEvent.click(screen.getByRole('button', { name: 'Add department' }));
    fireEvent.change(screen.getByLabelText('Department code'), { target: { value: 'DRAFT' } });
    fireEvent.change(screen.getByLabelText('Department name'), { target: { value: 'Draft department' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create record' }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Department could not be saved');
    expect(screen.getByRole('dialog')).toBeInTheDocument();
    expect(screen.getByLabelText('Department code')).toHaveValue('DRAFT');
  });

  it('keeps hard institutional locks visible but prevents editing their rule or deleting them', async () => {
    apiMocks.getSlotLocks.mockResolvedValue({ data: [{
      id: 5,
      lock_type: 'COUNSELLING',
      day: 'WED',
      period: 5,
      target_year_level: null,
      description: 'Universal counselling',
      is_active: true,
    }] });
    render(<InstitutionalConfigurationManager facultyList={[]} roomList={[]} sectionList={[]} />);

    fireEvent.click(screen.getByRole('button', { name: /Protected-time locks/ }));
    expect(await screen.findByText(/COUNSELLING · WED P5/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Delete COUNSELLING/ })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Edit' }));
    expect(screen.getByRole('status')).toHaveTextContent(/protected timetable rule/);
    expect(screen.queryByLabelText('Lock type')).not.toBeInTheDocument();
    expect(screen.queryByLabelText('Lock is active')).not.toBeInTheDocument();
    expect(apiMocks.deleteSlotLock).not.toHaveBeenCalled();
  });

  it('lets users remove unresolved cohort names and avoids primary/secondary duplication', async () => {
    apiMocks.getCombinedCohorts.mockResolvedValue({ data: [{ id: 4, code: 'COMB', primary_section_id: 1, primary_section_name: 'II A', secondary_section_names: ['OLD ALIAS', 'II B'], subject_code: 'TEST', room_capacity_needed: 60, is_active: true }] });
    render(<InstitutionalConfigurationManager facultyList={[]} roomList={[]} sectionList={[{ id: 1, name: 'II A', strength: 30 }, { id: 2, name: 'II B', strength: 30 }]} />);
    fireEvent.click(screen.getByRole('button', { name: /^Combined cohorts/ }));
    await screen.findByText(/COMB · TEST/);
    fireEvent.click(screen.getByRole('button', { name: 'Edit', exact: true }));
    fireEvent.click(screen.getByRole('button', { name: 'Remove OLD ALIAS from additional sections' }));
    expect(screen.queryByText(/Unresolved stored section names/)).not.toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Primary section'), { target: { value: '2' } });
    expect(screen.queryByRole('button', { name: 'Remove II B from additional sections' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('checkbox', { name: /II A/ }));
    expect(screen.getByRole('button', { name: 'Remove II A from additional sections' })).toBeInTheDocument();
  });
});
