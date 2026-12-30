import React from 'react';
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';

const api = vi.hoisted(() => ({
  getCampuses: vi.fn(), getBuildings: vi.fn(), getPrograms: vi.fn(), getRegulations: vi.fn(), getCalendarShifts: vi.fn(), getElectiveBaskets: vi.fn(), getSectionBatches: vi.fn(),
  updateCampus: vi.fn(), updateBuilding: vi.fn(), updateProgram: vi.fn(), updateRegulation: vi.fn(), updateElectiveBasket: vi.fn(), updateSectionBatch: vi.fn(),
  createCampus: vi.fn(), createBuilding: vi.fn(), createProgram: vi.fn(), createRegulation: vi.fn(), createCalendarShift: vi.fn(), createElectiveBasket: vi.fn(), createSectionBatch: vi.fn(),
  deleteCampus: vi.fn(), deleteBuilding: vi.fn(), deleteProgram: vi.fn(), deleteRegulation: vi.fn(), deleteCalendarShift: vi.fn(), deleteElectiveBasket: vi.fn(), deleteSectionBatch: vi.fn(),
  getSubjectProfiles: vi.fn(), upsertSubjectProfile: vi.fn(),
}));
vi.mock('@/lib/api', () => ({ timetableApi: api }));

import { MultiCampusHierarchyDrawer } from '../MultiCampusHierarchyDrawer';

const rows = {
  campus: { id: 1, code: 'NORTH', name: 'North Campus', timezone: 'Asia/Kolkata', address: 'Old address', is_default: false, is_active: true },
  building: { id: 2, campus_id: 1, code: 'B1', name: 'Block One', floors_count: 3, is_active: true },
  program: { id: 3, dept_id: 9, code: 'BTECH', name: 'Bachelor of Technology', degree_level: 'UG', duration_years: 4, is_active: true },
  regulation: { id: 4, program_id: 3, code: 'R24', name: 'Regulation 2024', min_weekly_periods: 20, max_weekly_periods: 48, default_lab_block_size: 2, is_active: true },
  basket: { id: 5, academic_year_id: 6, code: 'PE', name: 'Professional Electives', year_level: 3, slots_per_week: 3, subject_ids: [11], is_active: true },
  batch: { id: 8, section_id: 10, batch_name: 'B1', student_count: 30 },
};
const subjects = [{ id: 11, code: 'PE301', full_name: 'Cloud Economics', lecture_hours: 2, tutorial_hours: 0, lab_hours: 0, is_lab: false, gpu_required: false, slot_type: 'L' }, { id: 12, code: 'PE302', full_name: 'Edge Robotics', lecture_hours: 2, tutorial_hours: 0, lab_hours: 0, is_lab: false, gpu_required: false, slot_type: 'L' }];

describe('MultiCampusHierarchyDrawer edit flows', () => {
  beforeEach(() => {
    vi.restoreAllMocks();
    vi.clearAllMocks();
    api.getCampuses.mockResolvedValue({ data: [rows.campus] });
    api.getBuildings.mockResolvedValue({ data: [rows.building] });
    api.getPrograms.mockResolvedValue({ data: [rows.program] });
    api.getRegulations.mockResolvedValue({ data: [rows.regulation] });
    api.getCalendarShifts.mockResolvedValue({ data: [] });
    api.getElectiveBaskets.mockResolvedValue({ data: [rows.basket] });
    api.getSectionBatches.mockResolvedValue({ data: [rows.batch] });
    api.getSubjectProfiles.mockResolvedValue({ data: [] });
    api.upsertSubjectProfile.mockResolvedValue({ data: {} });
    api.updateCampus.mockResolvedValue({ data: {} }); api.updateBuilding.mockResolvedValue({ data: {} });
    api.updateProgram.mockResolvedValue({ data: {} }); api.updateRegulation.mockResolvedValue({ data: {} });
    api.updateElectiveBasket.mockResolvedValue({ data: {} }); api.updateSectionBatch.mockResolvedValue({ data: {} });
  });

  const openTab = async (tab: string) => {
    render(<MultiCampusHierarchyDrawer departments={[{ id: 9, code: 'ACSE', name: 'ACSE' }]} academicYears={[{ id: 6, year: 2026, semester: 1, is_current: true }]} sectionList={[{ id: 10, name: 'II A', strength: 30 }]} subjectList={subjects} />);
    fireEvent.click(screen.getByText('Advanced: Multi-campus hierarchy, shifts & baskets'));
    fireEvent.click(await screen.findByRole('button', { name: tab }));
  };

  it('loads and updates campus fields, then reloads the record list', async () => {
    await openTab('Campuses');
    fireEvent.click(await screen.findByRole('button', { name: /Edit NORTH/ }));
    expect(screen.getByLabelText('Timezone')).toHaveValue('Asia/Kolkata');
    fireEvent.change(screen.getByLabelText('Address'), { target: { value: 'New address' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));
    await waitFor(() => expect(api.updateCampus).toHaveBeenCalledWith(1, expect.objectContaining({ code: 'NORTH', address: 'New address' })));
    await waitFor(() => expect(api.getCampuses).toHaveBeenCalledTimes(2));
  });

  it('protects unsaved hierarchy drafts and resets shared numeric values after confirmed tab changes', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    await openTab('Elective Baskets');
    fireEvent.change(screen.getByLabelText('Slots / week'), { target: { value: '5' } });

    fireEvent.click(screen.getByRole('button', { name: 'Regulations' }));
    expect(confirm).toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Elective Baskets' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByLabelText('Slots / week')).toHaveValue(5);

    confirm.mockReturnValue(true);
    fireEvent.click(screen.getByRole('button', { name: 'Regulations' }));
    expect(screen.getByRole('button', { name: 'Regulations' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByLabelText('Default lab block')).toHaveValue(3);
    expect(screen.getByLabelText('Code')).toHaveValue('');
  });

  it('keeps a dirty subject profile mounted when tab navigation is canceled', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    let resolveProfiles!: (response: { data: [] }) => void;
    api.getSubjectProfiles.mockReturnValueOnce(new Promise((resolve) => { resolveProfiles = resolve; }));
    await openTab('Subject Profiles');
    await act(async () => { resolveProfiles({ data: [] }); });
    const modality = await screen.findByLabelText('Delivery modality');
    await waitFor(() => expect(modality).toHaveValue('THEORY'));
    fireEvent.change(modality, { target: { value: 'SEMINAR' } });

    fireEvent.click(screen.getByRole('button', { name: 'Campuses' }));

    expect(confirm).toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Subject Profiles' })).toHaveAttribute('aria-pressed', 'true');
    expect(screen.getByLabelText('Delivery modality')).toHaveValue('SEMINAR');
  });

  it('names the selected record and cancels deletion without calling the API', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    await openTab('Campuses');

    fireEvent.click(await screen.findByRole('button', { name: 'Delete NORTH · North Campus' }));

    expect(confirm).toHaveBeenCalledWith(expect.stringContaining('Delete NORTH · North Campus?'));
    expect(api.deleteCampus).not.toHaveBeenCalled();
  });

  it('loads and updates building parent and floor count', async () => {
    await openTab('Buildings');
    fireEvent.click(await screen.findByRole('button', { name: /Edit B1/ }));
    expect(screen.getByLabelText('Floors')).toHaveValue(3);
    fireEvent.change(screen.getByLabelText('Floors'), { target: { value: '5' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));
    await waitFor(() => expect(api.updateBuilding).toHaveBeenCalledWith(2, expect.objectContaining({ campus_id: 1, floors_count: 5 })));
  });

  it('loads and updates program degree and duration', async () => {
    await openTab('Programs');
    fireEvent.click(await screen.findByRole('button', { name: /Edit BTECH/ }));
    expect(screen.getByLabelText('Years')).toHaveValue(4);
    fireEvent.change(screen.getByLabelText('Degree level'), { target: { value: 'PG' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));
    await waitFor(() => expect(api.updateProgram).toHaveBeenCalledWith(3, expect.objectContaining({ dept_id: 9, degree_level: 'PG', duration_years: 4 })));
  });

  it('loads and updates regulation period bounds and lab block size', async () => {
    await openTab('Regulations');
    fireEvent.click(await screen.findByRole('button', { name: /Edit R24/ }));
    fireEvent.change(screen.getByLabelText('Minimum periods / week'), { target: { value: '22' } });
    fireEvent.change(screen.getByLabelText('Maximum periods / week'), { target: { value: '46' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));
    await waitFor(() => expect(api.updateRegulation).toHaveBeenCalledWith(4, expect.objectContaining({ program_id: 3, min_weekly_periods: 22, max_weekly_periods: 46, default_lab_block_size: 2 })));
  });

  it('loads and updates elective basket settings and assigned subjects', async () => {
    await openTab('Elective Baskets');
    fireEvent.click(await screen.findByRole('button', { name: /Edit PE/ }));
    expect(screen.getByLabelText('Year level')).toHaveValue(3);
    expect(screen.getByLabelText(/PE301 · Cloud Economics/)).toBeChecked();
    fireEvent.change(screen.getByLabelText('Slots / week'), { target: { value: '4' } });
    fireEvent.click(screen.getByLabelText(/PE302 · Edge Robotics/));
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));
    await waitFor(() => expect(api.updateElectiveBasket).toHaveBeenCalledWith(5, expect.objectContaining({ academic_year_id: 6, year_level: 3, slots_per_week: 4, subject_ids: [11, 12], is_active: true })));
    await waitFor(() => expect(api.getElectiveBaskets).toHaveBeenCalledTimes(2));
  });

  it('creates elective baskets only with explicitly selected subjects', async () => {
    api.getElectiveBaskets.mockResolvedValue({ data: [] });
    api.createElectiveBasket.mockResolvedValue({ data: { id: 6 } });
    await openTab('Elective Baskets');
    fireEvent.change(screen.getByLabelText('Academic period'), { target: { value: '6' } });
    fireEvent.change(screen.getByLabelText('Code'), { target: { value: 'PE-A' } });
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Professional Elective A' } });
    fireEvent.change(screen.getByLabelText('Year level'), { target: { value: '4' } });
    fireEvent.click(screen.getByLabelText(/PE302 · Edge Robotics/));
    const createButton = screen.getByRole('button', { name: 'Add elective basket' });
    await waitFor(() => expect(createButton).toBeEnabled());
    fireEvent.click(createButton);

    await waitFor(() => expect(api.createElectiveBasket).toHaveBeenCalledWith({
      academic_year_id: 6,
      code: 'PE-A',
      name: 'Professional Elective A',
      year_level: 4,
      slots_per_week: 3,
      subject_ids: [12],
      is_active: true,
    }));
  });

  it('loads and updates section batch name, section, and student count', async () => {
    await openTab('Lab Sub-Batches');
    fireEvent.click(await screen.findByRole('button', { name: /Edit II A · B1/ }));
    expect(screen.getByLabelText('Student count')).toHaveValue(30);
    fireEvent.change(screen.getByLabelText('Student count'), { target: { value: '24' } });
    fireEvent.change(screen.getByLabelText('Batch name'), { target: { value: 'B2' } });
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }));
    await waitFor(() => expect(api.updateSectionBatch).toHaveBeenCalledWith(8, { section_id: 10, batch_name: 'B2', student_count: 24 }));
    await waitFor(() => expect(api.getSectionBatches).toHaveBeenCalledTimes(2));
  });

  it('shows loading instead of zero counts, then preserves confirmed empty counts', async () => {
    let resolveCampuses!: (response: { data: [] }) => void;
    api.getCampuses.mockReturnValue(new Promise((resolve) => { resolveCampuses = resolve; }));
    render(<MultiCampusHierarchyDrawer departments={[]} academicYears={[]} sectionList={[]} subjectList={subjects} />);

    fireEvent.click(screen.getByText('Advanced: Multi-campus hierarchy, shifts & baskets'));
    expect(await screen.findByText('Loading configuration…')).toBeInTheDocument();
    expect(screen.queryByText('0 campuses · 0 shifts')).not.toBeInTheDocument();

    resolveCampuses({ data: [] });
    expect(await screen.findByText('0 campuses · 0 shifts')).toBeInTheDocument();
    expect(await screen.findByText('No records configured in campuses yet.')).toBeInTheDocument();
  });

  it('shows configuration load failures and retries without presenting empty counts', async () => {
    api.getCampuses.mockRejectedValueOnce(new Error('Network unavailable')).mockResolvedValue({ data: [] });
    render(<MultiCampusHierarchyDrawer departments={[]} academicYears={[]} sectionList={[]} subjectList={subjects} />);

    fireEvent.click(screen.getByText('Advanced: Multi-campus hierarchy, shifts & baskets'));
    expect(await screen.findByRole('alert')).toHaveTextContent(/Could not load all multi-campus configuration/);
    expect(screen.getByText('Configuration unavailable')).toBeInTheDocument();
    expect(screen.queryByText('0 campuses · 0 shifts')).not.toBeInTheDocument();
    expect(screen.queryByText('No records configured in campuses yet.')).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Retry loading configuration' }));
    expect(await screen.findByText('0 campuses · 0 shifts')).toBeInTheDocument();
  });
});
