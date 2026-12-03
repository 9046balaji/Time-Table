import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { AUTH_STATE_EVENT } from '@/lib/auth';

const apiMocks = vi.hoisted(() => ({
  getDepartments: vi.fn(), getBranches: vi.fn(), getAcademicYears: vi.fn(),
  getCombinedCohorts: vi.fn(), getSlotLocks: vi.fn(), getConfiguredTimeSlots: vi.fn(),
  createDepartment: vi.fn(), updateDepartment: vi.fn(), deleteDepartment: vi.fn(),
  createBranch: vi.fn(), updateBranch: vi.fn(), deleteBranch: vi.fn(),
  createAcademicYear: vi.fn(), updateAcademicYear: vi.fn(), deleteAcademicYear: vi.fn(),
  createCombinedCohort: vi.fn(), updateCombinedCohort: vi.fn(), deleteCombinedCohort: vi.fn(),
  createSlotLock: vi.fn(), updateSlotLock: vi.fn(), deleteSlotLock: vi.fn(),
  createConfiguredTimeSlot: vi.fn(), updateConfiguredTimeSlot: vi.fn(), deleteConfiguredTimeSlot: vi.fn(),
  getCalendarShifts: vi.fn(), getPeriodConfigs: vi.fn(),
  generateTimeGridFromPreset: vi.fn(),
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
    apiMocks.getCalendarShifts.mockResolvedValue({ data: [{ id: 1, academic_year_id: null, code: 'REGULAR', name: 'Regular Shift', start_time: '08:15:00', end_time: '16:05:00', is_default: true, is_active: true }] });
    apiMocks.getPeriodConfigs.mockResolvedValue({ data: [] });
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

  it('moves keyboard focus to the save error when a master record write fails', async () => {
    apiMocks.createDepartment.mockRejectedValueOnce(new Error('The department code already exists.'));
    render(<InstitutionalConfigurationManager facultyList={[]} roomList={[]} sectionList={[]} />);
    await screen.findByText(/ACSE · Advanced Computer Science and Engineering/);
    fireEvent.click(screen.getByRole('button', { name: 'Add department' }));
    fireEvent.change(screen.getByLabelText('Department code'), { target: { value: 'NEW' } });
    fireEvent.change(screen.getByLabelText('Department name'), { target: { value: 'New Department' } });
    fireEvent.click(screen.getByRole('button', { name: 'Create record' }));

    const error = await screen.findByRole('alert');
    expect(error).toHaveTextContent('The department code already exists.');
    await waitFor(() => expect(error).toHaveFocus());
  });

  it('shows unknown category counts while loading or when a category request fails', async () => {
    let resolveDepartments!: (value: { data: Array<{ id: number; code: string; name: string; program_type: string }> }) => void;
    apiMocks.getDepartments.mockImplementationOnce(() => new Promise((resolve) => { resolveDepartments = resolve; }));
    apiMocks.getBranches.mockRejectedValueOnce(new Error('branches unavailable'));
    render(<InstitutionalConfigurationManager facultyList={[]} roomList={[]} sectionList={[]} />);

    const departments = screen.getByRole('button', { name: /^Departments/ });
    const branches = screen.getByRole('button', { name: /^Branches/ });
    expect(departments).toHaveTextContent('…');
    expect(branches).toHaveTextContent('…');
    expect(screen.getByRole('combobox', { name: 'Configuration category' })).toHaveDisplayValue(/Departments · …/);

    await act(async () => {
      resolveDepartments({ data: [{ id: 1, code: 'ACSE', name: 'Advanced Computer Science and Engineering', program_type: 'UG' }] });
    });

    expect(departments).toHaveTextContent('1');
    expect(branches).toHaveTextContent('—');
    expect(screen.getByRole('combobox', { name: 'Configuration category' })).toHaveDisplayValue(/Departments · 1/);

    fireEvent.click(branches);
    expect(await screen.findByRole('heading', { name: 'Branches' })).toBeInTheDocument();
    expect(screen.getByText('Count unavailable')).toBeInTheDocument();
    expect(screen.getByText('Branches could not be loaded')).toBeInTheDocument();
    expect(screen.queryByText('No branches yet')).not.toBeInTheDocument();
  });

  it('shows the 54-row calendar size from the stored data', async () => {
    render(<InstitutionalConfigurationManager facultyList={[]} roomList={[]} sectionList={[]} />);
    fireEvent.click(screen.getByRole('button', { name: /Time slots/ }));
    await waitFor(() => expect(apiMocks.getCalendarShifts).toHaveBeenCalledWith(undefined));
    await waitFor(() => expect(apiMocks.getPeriodConfigs).toHaveBeenCalledWith('REGULAR', undefined));
    expect(await screen.findByText('54 records')).toBeInTheDocument();
    expect(screen.getByText('48 teaching periods')).toBeInTheDocument();
    expect(screen.getByText(/MON · TEA BREAK · 09:55:00–10:10:00/)).toBeInTheDocument();
  });

  it('starts new protected-lock creation with an unselected unique key', async () => {
    apiMocks.getSlotLocks.mockResolvedValue({ data: [{
      id: 5, lock_type: 'MINORS_HONORS', day: 'WED', period: 7,
      target_year_level: null, description: 'Existing rule', is_active: true,
    }] });
    render(<InstitutionalConfigurationManager facultyList={[]} roomList={[]} sectionList={[]} />);
    await screen.findByText(/ACSE · Advanced/);
    fireEvent.click(screen.getByRole('button', { name: /Protected-time locks/ }));
    expect(await screen.findByText(/MINORS_HONORS · WED P7/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Add protected-time lock' }));

    expect(screen.getByLabelText('Lock type')).toHaveValue('');
    expect(screen.getByLabelText('Day')).toHaveValue('');
    expect(screen.getByLabelText('Period')).toHaveValue('');
    fireEvent.click(screen.getByRole('button', { name: 'Create record' }));
    expect(apiMocks.createSlotLock).not.toHaveBeenCalled();
  });

  it('does not preselect an academic period that may already exist', async () => {
    apiMocks.getAcademicYears.mockResolvedValue({ data: [{
      id: 3, year: 2026, semester: 1, label: '2026-27 Sem I', is_current: true,
      start_date: '2026-07-01', end_date: '2026-12-31',
    }] });
    render(<InstitutionalConfigurationManager facultyList={[]} roomList={[]} sectionList={[]} />);
    await screen.findByText(/ACSE · Advanced/);
    fireEvent.click(screen.getByRole('button', { name: /Academic periods/ }));
    expect(await screen.findByText('2026-27 Sem I')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Add academic period' }));

    expect(screen.getByLabelText('Starting calendar year')).toHaveValue(null);
    expect(screen.getByLabelText('Semester')).toHaveValue('');
    fireEvent.click(screen.getByRole('button', { name: 'Create record' }));
    expect(apiMocks.createAcademicYear).not.toHaveBeenCalled();
  });

  it('starts legacy time-slot creation without a conflicting day or period', async () => {
    render(<InstitutionalConfigurationManager facultyList={[]} roomList={[]} sectionList={[]} />);
    await screen.findByText(/ACSE · Advanced/);
    fireEvent.click(screen.getByRole('button', { name: /Time slots/ }));
    expect(await screen.findByText('54 records')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Add legacy slot' }));

    expect(screen.getByLabelText('Day')).toHaveValue('');
    expect(screen.getByLabelText('Time-slot period')).toHaveValue('');
    expect(screen.getByLabelText('Slot label')).toHaveValue('');
    expect(screen.getByLabelText('Starts at')).toHaveValue('');
    expect(screen.getByLabelText('Ends at')).toHaveValue('');
    fireEvent.click(screen.getByRole('button', { name: 'Create record' }));
    expect(apiMocks.createConfiguredTimeSlot).not.toHaveBeenCalled();
  });

  it('blocks time-grid writes when required stored calendar sources could not be read', async () => {
    apiMocks.getConfiguredTimeSlots.mockRejectedValue(new Error('legacy slots unavailable'));
    apiMocks.getPeriodConfigs.mockRejectedValue(new Error('period configuration unavailable'));
    render(<InstitutionalConfigurationManager facultyList={[]} roomList={[]} sectionList={[]} />);
    fireEvent.click(await screen.findByRole('button', { name: /Time slots/ }));

    expect(await screen.findByText(/Time slots: legacy slots unavailable/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Add legacy slot' })).toBeDisabled();
    expect(await screen.findByText(/Calendar data could not be loaded: period configuration unavailable/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: /Save year and shift calendar/ })).toBeDisabled();
    expect(apiMocks.generateTimeGridFromPreset).not.toHaveBeenCalled();
  });

  it('surfaces and retries the manager period-config read instead of treating failure as an empty calendar', async () => {
    apiMocks.getPeriodConfigs.mockImplementation((shiftCode?: string) => {
      if (shiftCode !== undefined) return Promise.resolve({ data: [] });
      if (apiMocks.getPeriodConfigs.mock.calls.filter(([shift]) => shift === undefined).length === 1) {
        return Promise.reject(new Error('period index unavailable'));
      }
      return Promise.resolve({ data: [{ id: 11, day: 'MON', period: 1, start_time: '08:00:00', end_time: '08:50:00', is_blocked: false }] });
    });
    render(<InstitutionalConfigurationManager facultyList={[]} roomList={[]} sectionList={[]} />);
    fireEvent.click(await screen.findByRole('button', { name: /Time slots/ }));

    expect(await screen.findByText(/Period configurations could not be loaded: period index unavailable/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Retry period configuration' }));

    await waitFor(() => expect(screen.queryByText(/Period configurations could not be loaded/)).not.toBeInTheDocument());
    expect(apiMocks.getPeriodConfigs.mock.calls.filter(([shift]) => shift === undefined)).toHaveLength(2);
  });

  it('reloads institutional data and remounts the calendar editors after an auth session change', async () => {
    render(<InstitutionalConfigurationManager facultyList={[]} roomList={[]} sectionList={[]} />);
    await screen.findByText(/ACSE · Advanced/);
    fireEvent.click(screen.getByRole('button', { name: /Time slots/ }));
    await waitFor(() => expect(apiMocks.getCalendarShifts).toHaveBeenCalledTimes(1));

    await act(async () => {
      window.dispatchEvent(new Event(AUTH_STATE_EVENT));
    });
    await waitFor(() => expect(apiMocks.getDepartments).toHaveBeenCalledTimes(2));
    expect(screen.queryByTestId('timegrid-preset-bar')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: /Time slots/ }));
    await waitFor(() => expect(apiMocks.getCalendarShifts).toHaveBeenCalledTimes(2));
    await waitFor(() => expect(apiMocks.getConfiguredTimeSlots).toHaveBeenCalledTimes(2));
  });

  it('ignores a pre-switch manager response that resolves after the new tenant refresh', async () => {
    let resolveOldTenant!: (value: { data: Array<{ id: number; code: string; name: string; program_type: string }> }) => void;
    apiMocks.getDepartments.mockImplementationOnce(() => new Promise((resolve) => { resolveOldTenant = resolve; }));
    apiMocks.getDepartments.mockResolvedValueOnce({ data: [{ id: 9, code: 'TENANTB', name: 'Tenant B Department', program_type: 'UG' }] });

    render(<InstitutionalConfigurationManager facultyList={[]} roomList={[]} sectionList={[]} />);
    await act(async () => {
      window.dispatchEvent(new Event(AUTH_STATE_EVENT));
    });

    expect(await screen.findByText(/TENANTB · Tenant B Department/)).toBeInTheDocument();
    await act(async () => {
      resolveOldTenant({ data: [{ id: 1, code: 'OLD', name: 'Old Tenant Department', program_type: 'UG' }] });
    });
    expect(screen.queryByText(/OLD · Old Tenant Department/)).not.toBeInTheDocument();
    expect(screen.getByText(/TENANTB · Tenant B Department/)).toBeInTheDocument();
  });

  it('requires explicit confirmation before saving a calendar preset', async () => {
    apiMocks.generateTimeGridFromPreset.mockResolvedValue({ data: { created_period_configs: 48 } });
    render(<InstitutionalConfigurationManager facultyList={[]} roomList={[]} sectionList={[]} />);
    await screen.findByText(/ACSE · Advanced/);
    fireEvent.click(screen.getByRole('button', { name: /Time slots/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Add legacy slot' }));
    fireEvent.click(screen.getByRole('button', { name: 'India 6×8 (MON–SAT)' }));

    expect(await screen.findByRole('group', { name: 'Review calendar preset' })).toHaveTextContent('54 legacy time slots');
    expect(apiMocks.generateTimeGridFromPreset).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Keep current grid' }));
    expect(screen.queryByRole('group', { name: 'Review calendar preset' })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'India 6×8 (MON–SAT)' }));
    expect(screen.getByRole('group', { name: 'Review calendar preset' })).toHaveTextContent('Monday–Saturday, 8 teaching periods per day, REGULAR shift');
    expect(screen.getByRole('group', { name: 'Review calendar preset' })).toHaveTextContent('If this grid omits a saved day or period, the API rejects the save and preserves the current rows');
    expect(screen.getByRole('group', { name: 'Review calendar preset' })).toHaveTextContent('Legacy time slots are added only when none exist; existing legacy slots are left as-is.');
    fireEvent.click(screen.getByRole('button', { name: 'Save preset' }));
    await waitFor(() => expect(apiMocks.generateTimeGridFromPreset).toHaveBeenCalledWith({
      academic_year_id: null, preset_key: 'INDIAN_AICTE_6X8', replace_existing_shift: true, sync_legacy_time_slots: true,
    }));
  });

  it('filters large reference selectors while retaining the selected option', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    const facultyList = Array.from({ length: 163 }, (_, index) => ({ id: index + 1, name: `Faculty ${index + 1}`, designation: 'Professor' }));
    const roomList = Array.from({ length: 45 }, (_, index) => ({ id: index + 1, code: `ROOM-${index + 1}`, capacity: 60 }));
    const sectionList = Array.from({ length: 44 }, (_, index) => ({ id: index + 1, name: `Section ${index + 1}`, strength: 60 }));
    const subjectList = Array.from({ length: 108 }, (_, index) => ({ id: index + 1, code: `COURSE-${index + 1}`, full_name: `Course ${index + 1}`, lecture_hours: 3, tutorial_hours: 0, lab_hours: 0, is_lab: false, gpu_required: false, slot_type: 'L' }));
    render(<InstitutionalConfigurationManager facultyList={facultyList} roomList={roomList} sectionList={sectionList} subjectList={subjectList} />);
    await screen.findByText(/ACSE · Advanced/);

    fireEvent.click(screen.getByRole('button', { name: 'Add department' }));
    const facultySearch = screen.getByRole('searchbox', { name: 'Search Department head' });
    fireEvent.change(facultySearch, { target: { value: 'Faculty 163' } });
    const facultySelect = screen.getByRole('combobox', { name: 'Department head' });
    fireEvent.change(facultySelect, { target: { value: '163' } });
    fireEvent.change(facultySearch, { target: { value: 'no match' } });
    expect(facultySelect).toHaveValue('163');
    expect(screen.getByRole('option', { name: 'Faculty 163' })).toBeInTheDocument();
    expect(screen.queryByRole('option', { name: 'Faculty 162' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }));

    fireEvent.click(screen.getByRole('button', { name: /Combined cohorts/ }));
    fireEvent.click(screen.getByRole('button', { name: 'Add combined cohort' }));
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search Primary section' }), { target: { value: 'Section 44' } });
    const sectionSelect = screen.getByRole('combobox', { name: 'Primary section' });
    fireEvent.change(sectionSelect, { target: { value: '44' } });
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search Primary section' }), { target: { value: 'Section 1' } });
    expect(sectionSelect).toHaveValue('44');
    expect(screen.getByRole('option', { name: 'Section 44' })).toBeInTheDocument();
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search Shared course' }), { target: { value: 'COURSE-108' } });
    expect(screen.getByRole('option', { name: 'COURSE-108 · Course 108' })).toBeInTheDocument();
    expect(screen.queryByRole('option', { name: 'COURSE-107 · Course 107' })).not.toBeInTheDocument();
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search Designated venue' }), { target: { value: 'ROOM-45' } });
    expect(screen.getByRole('option', { name: 'ROOM-45 · 60 seats' })).toBeInTheDocument();
    expect(screen.queryByRole('option', { name: 'ROOM-44 · 60 seats' })).not.toBeInTheDocument();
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

  it('explains cohort enrollment and venue capacity mismatches while keeping legacy records repairable', async () => {
    apiMocks.getCombinedCohorts.mockResolvedValue({ data: [{
      id: 8, code: 'COMB-LEGACY', primary_section_id: 1, primary_section_name: 'II A',
      secondary_section_names: ['II B'], subject_code: 'TEST', room_capacity_needed: 50,
      designated_room_id: 1, designated_room_code: 'SMALL', is_active: true,
    }] });
    render(<InstitutionalConfigurationManager
      facultyList={[]}
      roomList={[{ id: 1, code: 'SMALL', capacity: 55 }, { id: 2, code: 'LARGE', capacity: 80 }]}
      sectionList={[{ id: 1, name: 'II A', strength: 30 }, { id: 2, name: 'II B', strength: 30 }]}
    />);

    fireEvent.click(screen.getByRole('button', { name: /^Combined cohorts/ }));
    await screen.findByText(/COMB-LEGACY/);
    fireEvent.click(screen.getByRole('button', { name: 'Edit', exact: true }));
    expect(await screen.findByRole('alert')).toHaveTextContent(/below selected enrollment \(60\)/);
    expect(screen.getByRole('button', { name: 'Save changes' })).toBeEnabled();

    fireEvent.change(screen.getByLabelText('Required cohort capacity'), { target: { value: '65' } });
    expect(screen.getByRole('alert')).toHaveTextContent(/below the required cohort capacity \(65\)/);
    fireEvent.change(screen.getByLabelText('Designated venue'), { target: { value: '2' } });
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
    expect(screen.getByText(/LARGE fits the required capacity \(80 seats\)/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Save changes' })).toBeEnabled();
  });

  it('opens the combined-cohort category and filters to a readiness-linked record ID', async () => {
    apiMocks.getCombinedCohorts.mockResolvedValue({ data: [{
      id: 26, code: 'COMB_26', primary_section_id: 1, primary_section_name: 'II A',
      secondary_section_names: [], subject_code: 'TEST', room_capacity_needed: 30, is_active: true,
    }] });
    render(<InstitutionalConfigurationManager facultyList={[]} roomList={[]} sectionList={[]} initialCohortId={26} />);

    const category = await screen.findByRole('button', { name: /^Combined cohorts/ });
    await waitFor(() => expect(category).toHaveAttribute('aria-pressed', 'true'));
    expect(screen.getByRole('searchbox', { name: 'Search records' })).toHaveValue('26');
    expect(await screen.findByText(/COMB_26/)).toBeInTheDocument();
  });
});
