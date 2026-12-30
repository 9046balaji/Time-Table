import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

import { FacultyMasterProfile } from '../FacultyMasterProfile';
import { timetableApi } from '@/lib/api';
import { facultyCompetencyApi } from '@/lib/facultyCompetencyApi';

afterEach(() => vi.restoreAllMocks());
beforeEach(() => {
  vi.spyOn(timetableApi, 'getPeriodConfigs').mockResolvedValue({ data: [] } as never);
  vi.spyOn(timetableApi, 'getConfiguredTimeSlots').mockResolvedValue({ data: [] } as never);
  vi.spyOn(timetableApi, 'getAcademicYears').mockResolvedValue({ data: [] } as never);
  vi.spyOn(timetableApi, 'getCalendarShifts').mockResolvedValue({ data: [] } as never);
  vi.spyOn(timetableApi, 'getSubjects').mockResolvedValue({ data: [] } as never);
  vi.spyOn(facultyCompetencyApi, 'list').mockResolvedValue({ data: [] } as never);
});

async function renderFacultyProfile(element: React.ReactElement) {
  let view!: ReturnType<typeof render>;
  await act(async () => {
    view = render(element);
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
  return view;
}

describe('FacultyMasterProfile list density', () => {
  it('returns to the last available page when faculty records are removed', async () => {
    const facultyList = Array.from({ length: 13 }, (_, index) => ({
      id: index + 1,
      name: `Instructor ${String(index + 1).padStart(2, '0')}`,
      designation: 'Assistant Professor',
    }));
    const { rerender } = await renderFacultyProfile(<FacultyMasterProfile facultyList={facultyList} />);

    fireEvent.click(screen.getByRole('button', { name: 'Show faculty as a table' }));
    fireEvent.click(screen.getByRole('button', { name: 'Next' }));
    expect(screen.getByText('Instructor 13')).toBeInTheDocument();

    rerender(<FacultyMasterProfile facultyList={facultyList.slice(0, 12)} />);

    await waitFor(() => expect(screen.getByText('Instructor 01')).toBeInTheDocument());
    expect(screen.getByText('Instructor 12')).toBeInTheDocument();
    expect(screen.queryByText('Instructor 13')).not.toBeInTheDocument();
  });

  it('loads the configured grid and saves Sunday P9–P16 availability without restricting omitted weekdays', async () => {
    vi.spyOn(timetableApi, 'getPeriodConfigs').mockResolvedValue({
      data: [
        { id: 1, shift_id: 'MORNING', day: 'MON', period: 1, is_blocked: false },
        { id: 2, shift_id: 'MORNING', day: 'MON', period: 2, is_blocked: false },
        ...Array.from({ length: 8 }, (_, index) => ({
          id: index + 3,
          shift_id: 'EVENING',
          day: 'SUN',
          period: index + 9,
          is_blocked: false,
        })),
      ],
    } as never);
    vi.spyOn(timetableApi, 'getConfiguredTimeSlots').mockResolvedValue({ data: [] } as never);
    const onUpdateFaculty = vi.fn().mockResolvedValue(undefined);

    await renderFacultyProfile(<FacultyMasterProfile facultyList={[
      {
        id: 1,
        name: 'Dr. Asha Rao',
        designation: 'Assistant Professor',
        employee_id: 'VF-001',
        availability: { MON: [1, 2] },
      },
    ]} onUpdateFaculty={onUpdateFaculty} />);

    fireEvent.click(screen.getByRole('button', { name: 'Edit Dr. Asha Rao' }));
    expect(await screen.findByLabelText('SUN period 9: available')).toHaveAttribute('aria-pressed', 'false');
    expect(screen.queryByLabelText('SUN period 8: available')).not.toBeInTheDocument();
    fireEvent.click(screen.getByLabelText('SUN period 9: available'));
    fireEvent.click(screen.getByRole('button', { name: 'Save Faculty Dossier' }));

    await waitFor(() => expect(onUpdateFaculty).toHaveBeenCalledWith(1, expect.objectContaining({
      availability: {
        schema_version: 2,
        global: { MON: [1, 2], SUN: { '9': 'PREFERRED' } },
        scoped: {},
      },
    })));
  });

  it('saves year/shift availability as an independent override seeded from global policy', async () => {
    vi.spyOn(timetableApi, 'getAcademicYears').mockResolvedValue({
      data: [{ id: 2027, year: 2026, semester: 1, label: '2026–27 Sem 1', is_current: true }],
    } as never);
    vi.spyOn(timetableApi, 'getCalendarShifts').mockResolvedValue({
      data: [{ id: 1, academic_year_id: 2027, code: 'morning', name: 'Morning', start_time: '08:00', end_time: '13:00', is_default: true, is_active: true }],
    } as never);
    vi.spyOn(timetableApi, 'getPeriodConfigs').mockImplementation(async (shiftCode, academicYearId) => ({
      data: shiftCode === 'MORNING' && academicYearId === 2027
        ? [
          { id: 1, academic_year_id: 2027, shift_id: 'MORNING', day: 'MON', period: 1, start_time: '08:00', end_time: '08:50', duration_minutes: 50, is_blocked: false, interval_type: 'TEACHING_PERIOD' },
          { id: 2, academic_year_id: 2027, shift_id: 'MORNING', day: 'MON', period: 2, start_time: '08:50', end_time: '09:40', duration_minutes: 50, is_blocked: false, interval_type: 'TEACHING_PERIOD' },
        ]
        : [],
    } as never));
    const onUpdateFaculty = vi.fn().mockResolvedValue(undefined);

    await renderFacultyProfile(<FacultyMasterProfile facultyList={[
      { id: 21, name: 'Scoped Instructor', designation: 'Assistant Professor', availability: { TUE: [2] } },
    ]} onUpdateFaculty={onUpdateFaculty} />);
    fireEvent.click(screen.getByRole('button', { name: 'Edit Scoped Instructor' }));

    const scopeSelect = await screen.findByRole('combobox', { name: 'Availability calendar scope' });
    await waitFor(() => expect(screen.getByRole('option', { name: '2026–27 Sem 1 · Morning' })).toBeInTheDocument());
    fireEvent.change(scopeSelect, { target: { value: '2027:MORNING' } });
    fireEvent.click(await screen.findByLabelText('MON period 1: available'));
    fireEvent.click(screen.getByRole('button', { name: 'Save Faculty Dossier' }));

    await waitFor(() => expect(onUpdateFaculty).toHaveBeenCalledWith(21, expect.objectContaining({
      availability: {
        schema_version: 2,
        global: { TUE: [2] },
        scoped: { '2027:MORNING': { TUE: [2], MON: { '1': 'PREFERRED' } } },
      },
    })));
  });

  it('does not display an empty zero count while faculty records are loading', async () => {
    await renderFacultyProfile(<FacultyMasterProfile facultyList={[]} loading />);
    expect(screen.getByRole('button', { name: 'All (…)'})).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'All (0)' })).not.toBeInTheDocument();
  });

  it('starts in the compact table view and keeps cards available', async () => {
    await renderFacultyProfile(<FacultyMasterProfile facultyList={[
      { id: 1, name: 'Dr. Asha Rao', designation: 'Assistant Professor', employee_id: 'VF-001' },
    ]} />);

    expect(screen.getByRole('table')).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show faculty as a table' })).toHaveAttribute('aria-pressed', 'true');

    fireEvent.click(screen.getByRole('button', { name: 'Show faculty as cards' }));
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show faculty as cards' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByRole('button', { name: 'Inspect schedule dossier for Dr. Asha Rao' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Edit Dr. Asha Rao' })).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Inspect schedule dossier for Dr. Asha Rao' }).closest('[role="button"]')).toBeNull();
  });

  it('defaults to cards on compact screens and preserves an explicit table choice', async () => {
    const priorWidth = window.innerWidth;
    Object.defineProperty(window, 'innerWidth', { configurable: true, value: 640 });
    await renderFacultyProfile(<FacultyMasterProfile facultyList={[
      { id: 1, name: 'Dr. Asha Rao', designation: 'Assistant Professor', employee_id: 'VF-001' },
    ]} />);

    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Show faculty as cards' })).toHaveAttribute('aria-pressed', 'true');

    fireEvent.click(screen.getByRole('button', { name: 'Show faculty as a table' }));
    expect(screen.getByRole('table')).toBeInTheDocument();
    Object.defineProperty(window, 'innerWidth', { configurable: true, value: priorWidth });
  });

  it('shows academic rank separately from institutional cadre in the roster', async () => {
    await renderFacultyProfile(<FacultyMasterProfile facultyList={[
      { id: 14, name: 'Dr. Cadre Difference', designation: 'Assistant Professor', cadre: 'CADRE_SENIOR_ASST_PROF', employee_id: 'VF-014' },
      { id: 15, name: 'No Cadre Record', designation: 'Associate Professor', employee_id: 'VF-015' },
    ]} />);

    expect(screen.getByRole('columnheader', { name: 'Academic rank' })).toBeInTheDocument();
    expect(screen.getByRole('columnheader', { name: 'Institutional cadre' })).toBeInTheDocument();
    expect(screen.getByRole('row', { name: /Dr. Cadre Difference/ })).toHaveTextContent('Assistant Professor');
    expect(screen.getByRole('row', { name: /Dr. Cadre Difference/ })).toHaveTextContent('Senior Assistant Professor');
    expect(screen.getByRole('row', { name: /No Cadre Record/ })).toHaveTextContent('Not recorded');
  });

  it('does not invent a cadre when saving an instructor whose legacy cadre is unrecorded', async () => {
    const onUpdateFaculty = vi.fn().mockResolvedValue(undefined);
    await renderFacultyProfile(<FacultyMasterProfile facultyList={[
      { id: 16, name: 'Legacy Instructor', designation: 'Assistant Professor', cadre: null, employee_id: null },
    ]} onUpdateFaculty={onUpdateFaculty} />);

    fireEvent.click(screen.getByRole('button', { name: 'Edit Legacy Instructor' }));
    expect(await screen.findByLabelText(/^Institutional Cadre/)).toHaveValue('');
    fireEvent.click(screen.getByRole('button', { name: 'Save Faculty Dossier' }));

    await waitFor(() => expect(onUpdateFaculty).toHaveBeenCalledWith(16, expect.objectContaining({ cadre: undefined, employee_id: undefined })));
  });

  it('preserves unrestricted availability when an unrelated faculty edit is saved', async () => {
    const onUpdateFaculty = vi.fn().mockResolvedValue(undefined);
    await renderFacultyProfile(<FacultyMasterProfile facultyList={[
      { id: 17, name: 'Unrestricted Instructor', designation: 'Assistant Professor', availability: null },
    ]} onUpdateFaculty={onUpdateFaculty} />);

    fireEvent.click(screen.getByRole('button', { name: 'Edit Unrestricted Instructor' }));
    fireEvent.click(screen.getByRole('button', { name: 'Save Faculty Dossier' }));

    await waitFor(() => expect(onUpdateFaculty).toHaveBeenCalled());
    expect(onUpdateFaculty.mock.calls[0][1]).not.toHaveProperty('availability');
  });

  it('does not persist display defaults for missing legacy workload limits on unrelated edits', async () => {
    const onUpdateFaculty = vi.fn().mockResolvedValue(undefined);
    await renderFacultyProfile(<FacultyMasterProfile facultyList={[
      { id: 18, name: 'Legacy Limits Instructor', designation: 'Assistant Professor' },
    ]} onUpdateFaculty={onUpdateFaculty} />);

    fireEvent.click(screen.getByRole('button', { name: 'Edit Legacy Limits Instructor' }));
    fireEvent.change(screen.getByPlaceholderText('e.g. Dr. K. Venkata Reddy'), { target: { value: 'Legacy Limits Instructor Updated' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save Faculty Dossier' }));

    await waitFor(() => expect(onUpdateFaculty).toHaveBeenCalled());
    const payload = onUpdateFaculty.mock.calls[0][1];
    expect(payload).not.toHaveProperty('relief_hours');
    expect(payload).not.toHaveProperty('max_hours_per_week');
    expect(payload).not.toHaveProperty('max_daily_classes');
  });

  it('persists a workload limit when the user explicitly changes it', async () => {
    const onUpdateFaculty = vi.fn().mockResolvedValue(undefined);
    await renderFacultyProfile(<FacultyMasterProfile facultyList={[
      { id: 19, name: 'Legacy Limit Instructor', designation: 'Assistant Professor' },
    ]} onUpdateFaculty={onUpdateFaculty} />);

    fireEvent.click(screen.getByRole('button', { name: 'Edit Legacy Limit Instructor' }));
    fireEvent.change(screen.getByLabelText('Admin Relief Hours'), { target: { value: '3' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save Faculty Dossier' }));

    await waitFor(() => expect(onUpdateFaculty).toHaveBeenCalled());
    expect(onUpdateFaculty.mock.calls[0][1]).toHaveProperty('relief_hours', 3);
  });

  it('does not invent an availability policy when adding faculty without a loaded calendar', async () => {
    const onAddFaculty = vi.fn().mockResolvedValue(undefined);
    await renderFacultyProfile(<FacultyMasterProfile facultyList={[]} onAddFaculty={onAddFaculty} />);

    fireEvent.click(screen.getByRole('button', { name: /Add Instructor/ }));
    fireEvent.change(screen.getByPlaceholderText('e.g. Dr. K. Venkata Reddy'), { target: { value: 'New Instructor' } });
    expect(screen.getByLabelText(/Institution-defined Designation/)).toHaveValue('');
    expect(screen.getByLabelText(/Admin Relief Hours/)).toHaveValue(null);
    expect(screen.getByLabelText(/Approved weekly teaching limit/)).toHaveValue(null);
    expect(screen.getByLabelText(/Approved daily teaching limit/)).toHaveValue('');
    fireEvent.change(screen.getByLabelText(/Institution-defined Designation/), { target: { value: 'Lecturer' } });
    fireEvent.change(screen.getByLabelText(/Admin Relief Hours/), { target: { value: '0' } });
    fireEvent.change(screen.getByLabelText(/Approved weekly teaching limit/), { target: { value: '22' } });
    fireEvent.change(screen.getByLabelText(/Approved daily teaching limit/), { target: { value: '6' } });
    fireEvent.click(screen.getByRole('button', { name: 'Register Instructor' }));

    await waitFor(() => expect(onAddFaculty).toHaveBeenCalled());
    expect(onAddFaculty.mock.calls[0][0]).not.toHaveProperty('availability');
    expect(onAddFaculty.mock.calls[0][0]).toEqual(expect.objectContaining({
      designation: 'Lecturer',
      relief_hours: 0,
      max_hours_per_week: 22,
      max_daily_classes: 6,
    }));
  });

  it('keeps the tablet toolbar in a wrapping layout without removing filters or actions', async () => {
    await renderFacultyProfile(<FacultyMasterProfile facultyList={[]} />);

    expect(screen.getByTestId('faculty-toolbar').className).toContain('grid-cols-1');
    expect(screen.getByTestId('faculty-roster-filters').className).toContain('flex-wrap');
    expect(screen.getByTestId('faculty-toolbar-actions').className).toContain('flex-wrap');
    for (const label of ['All (0)', 'Professors', 'Associate Profs', 'Assistant Profs', 'Near Cap', 'Overloaded']) {
      expect(screen.getByRole('button', { name: label })).toBeInTheDocument();
    }
    expect(screen.getByRole('button', { name: /Add Instructor/ })).toBeInTheDocument();
  });

  it('scopes by selected schedule while keeping All records explicit and unknown data visible', async () => {
    await renderFacultyProfile(<FacultyMasterProfile facultyList={[
      { id: 1, name: 'Scheduled Instructor', designation: 'Assistant Professor', current_weekly_hours: 8, assigned_sections: ['II AIML-A'], subjects_taught: ['CS101'] },
      { id: 2, name: 'No Load Instructor', designation: 'Assistant Professor', current_weekly_hours: 0, assigned_sections: [], subjects_taught: [] },
      { id: 3, name: 'Unknown Instructor', designation: 'Assistant Professor', current_weekly_hours: null, assigned_sections: null },
    ]} activeVersionLabel="V89" />);

    const scope = screen.getByRole('combobox', { name: 'Filter faculty by selected schedule workload' });
    expect(scope).toHaveValue('ALL');
    expect(screen.getByRole('option', { name: 'Scheduled (1)' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'No schedule workload (1)' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'Unknown status (1)' })).toBeInTheDocument();
    expect(screen.getByText('Unknown Instructor')).toBeInTheDocument();

    fireEvent.change(scope, { target: { value: 'SCHEDULED' } });
    expect(screen.getByText('Scheduled Instructor')).toBeInTheDocument();
    expect(screen.queryByText('No Load Instructor')).not.toBeInTheDocument();
    expect(screen.getByRole('status')).toHaveTextContent('2 outside it');

    fireEvent.change(scope, { target: { value: 'UNKNOWN' } });
    expect(screen.getByRole('row', { name: /Unknown Instructor/ })).toHaveTextContent('Unknown');
    fireEvent.change(scope, { target: { value: 'ALL' } });
    expect(screen.getByText('No Load Instructor')).toBeInTheDocument();
  });

  it('classifies every row as unknown when the selected-version query has no evidence', async () => {
    await renderFacultyProfile(<FacultyMasterProfile facultyList={[
      { id: 1, name: 'Roster Instructor', designation: 'Assistant Professor', current_weekly_hours: 0, assigned_sections: [] },
      { id: 2, name: 'Second Instructor', designation: 'Assistant Professor', current_weekly_hours: 0, assigned_sections: [] },
    ]} />);
    expect(screen.getByRole('option', { name: 'No schedule workload (0)' })).toBeInTheDocument();
    expect(screen.getByRole('option', { name: 'Unknown status (2)' })).toBeInTheDocument();
    expect(screen.getByRole('row', { name: /Roster Instructor/ })).toHaveTextContent('Unknown');
    expect(screen.getByRole('row', { name: /Second Instructor/ })).toHaveTextContent('Unknown');
  });

  it('does not infer a workload cap when none is recorded', async () => {
    await renderFacultyProfile(<FacultyMasterProfile facultyList={[
      { id: 1, name: 'Uncapped Instructor', designation: 'Assistant Professor', current_weekly_hours: 35 },
      { id: 2, name: 'Capped Instructor', designation: 'Assistant Professor', current_weekly_hours: 35, max_hours_per_week: 16 },
    ]} />);

    expect(screen.getByRole('row', { name: /Uncapped Instructor/ })).toHaveTextContent('35h (no cap)');
    expect(screen.getByRole('row', { name: /Uncapped Instructor/ })).not.toHaveTextContent('/ 16h');
    expect(screen.getByRole('row', { name: /Capped Instructor/ })).toHaveTextContent('35 / 16h');
    expect(screen.getByRole('row', { name: /Capped Instructor/ })).toHaveTextContent('219%');

    fireEvent.click(screen.getByRole('button', { name: 'Overloaded' }));
    expect(screen.getByRole('row', { name: /Capped Instructor/ })).toBeInTheDocument();
    expect(screen.queryByRole('row', { name: /Uncapped Instructor/ })).not.toBeInTheDocument();
  });
});
